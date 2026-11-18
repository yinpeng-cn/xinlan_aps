import json
import time
from collections.abc import Callable, Coroutine
from ipaddress import ip_address
from typing import Any

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic_validation_decorator import FieldValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from user_agents import parse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.api.v1.module_system.log.schema import OperationLogCreateSchema
from app.api.v1.module_system.log.service import OperationLogService
from app.config.setting import settings
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import log
from app.utils.audit_payload import read_structured_payload, redact_fields
from app.utils.ip_local_util import IpLocalUtil


class OperationLogRoute(APIRoute):
    """观察路由执行结果，使用独立事务写入操作日志。"""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            if (
                not settings.OPERATION_LOG_RECORD
                or request.method not in settings.OPERATION_RECORD_METHOD
                or self.name in settings.IGNORE_OPERATION_FUNCTION
            ):
                return await original_route_handler(request)

            start_time = time.monotonic()
            try:
                response = await original_route_handler(request)
            except Exception as exc:
                if isinstance(exc, (CustomException, HTTPException)):
                    status_code = exc.status_code
                elif isinstance(exc, (RequestValidationError, FieldValidationError)):
                    status_code = 422
                elif isinstance(exc, (SQLAlchemyError, ValueError)):
                    status_code = 400
                else:
                    status_code = 500
                await self._write_operation_log(
                    request, start_time, status_code, failed=isinstance(exc, SQLAlchemyError)
                )
                raise

            await self._write_operation_log(request, start_time, response.status_code, response)
            return response

        return custom_route_handler

    async def _write_operation_log(
        self, request: Request, start_time: float, status_code: int,
        response: Response | None = None, *, failed: bool = False,
    ) -> None:
        try:
            user_agent = parse(request.headers.get("user-agent", ""))
            payload = {"path_params": dict(request.path_params)} if request.path_params else {}
            response_json = None
            auth_endpoint = "/auth/" in self.path
            if response is not None and not auth_endpoint:
                content_type = request.headers.get("content-type", "")
                if content_type.startswith("application/json"):
                    raw_request = await request.body()
                    payload["body"] = read_structured_payload(raw_request) if len(raw_request) <= 8000 else "请求参数过长"
                if "application/json" in response.headers.get("content-type", ""):
                    raw_response = getattr(response, "body", b"")
                    if len(raw_response) <= 20_000:
                        response_payload = read_structured_payload(raw_response)
                        failed = isinstance(response_payload, dict) and response_payload.get("success") is False
                        response_json = json.dumps(redact_fields(response_payload), ensure_ascii=False)
            safe_payload = json.dumps(redact_fields(payload), ensure_ascii=False)

            user_id = request.scope.get("user_id")
            actor_name = request.scope.get("audit_actor_name")
            try:
                request_ip = str(ip_address(request.client.host)) if request.client else None
            except ValueError:
                request_ip = None
            login_location = await IpLocalUtil.get_ip_location(request_ip) if request_ip else None

            async with async_db_session() as session, session.begin():
                await OperationLogService.create_log_service(
                    data=OperationLogCreateSchema(
                        type=2 if user_id is not None else 1,
                        request_path=request.url.path[:255],
                        request_method=request.method,
                        request_payload=safe_payload if len(safe_payload) <= 2000 else "请求参数过长",
                        request_ip=request_ip,
                        login_location=login_location,
                        request_os=user_agent.os.family,
                        request_browser=user_agent.browser.family,
                        response_code=status_code,
                        status="1" if failed or status_code >= 500 else "0",
                        response_json=response_json,
                        process_time=f"{(time.monotonic() - start_time):.2f}s",
                        description=self.summary,
                        created_id=user_id,
                        updated_id=user_id,
                        actor_name=actor_name,
                    ),
                    auth=AuthSchema(db=session, tenant_id=request.scope.get("tenant_id", "1")),
                )
        except Exception as exc:
            log.error(f"操作日志写入失败 {request.method} {self.path} ({type(exc).__name__})")
