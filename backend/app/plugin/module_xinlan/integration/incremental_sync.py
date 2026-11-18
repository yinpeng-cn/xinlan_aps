"""Authenticated, asynchronous Node-RED incremental sync gateway.

Only the server-configured hook is called; browser input cannot select a URL,
database, SQL statement or extraction mode. Never retry a trigger on timeout.
"""
from uuid import UUID, uuid4

import httpx

from app.config.setting import settings
from app.core.exceptions import CustomException


class IncrementalSyncService:
    @staticmethod
    async def _request(method: str, path: str = "", payload: dict | None = None) -> dict:
        url = settings.XINLAN_SYNC_HOOK_URL.strip().rstrip("/")
        token = settings.XINLAN_SYNC_HOOK_TOKEN.strip()
        if not url or not token:
            raise CustomException(msg="尚未配置增量同步服务，请配置Node-RED连接地址及令牌", status_code=503)
        try:
            async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as client:
                response = await client.request(
                    method, url + path, json=payload,
                    headers={"X-APS-Migrate-Key": token, "Accept": "application/json"},
                )
        except httpx.TimeoutException:
            raise CustomException(
                msg="同步服务响应超时，触发结果未知；请查询任务状态，勿反复触发", status_code=504,
                data={"run_id": (payload or {}).get("run_id")},
            ) from None
        except httpx.HTTPError:
            raise CustomException(
                msg="无法连接增量同步服务，请检查服务网络及配置；请先查询任务再重试",
                status_code=502, data={"run_id": (payload or {}).get("run_id")},
            ) from None
        if response.status_code in (401, 403):
            raise CustomException(msg="增量同步服务认证失败，请检查服务端令牌配置", status_code=502)
        if response.status_code == 404:
            raise CustomException(msg="未找到同步任务，可能已过期或Node-RED已重启", status_code=404)
        if response.status_code == 503:
            raise CustomException(msg="同步服务未就绪或已因上次失败锁定，请检查Node-RED任务及令牌配置", status_code=503)
        try:
            body = response.json()
        except ValueError:
            raise CustomException(msg="同步服务响应格式异常，请检查Node-RED流程版本", status_code=502) from None
        if not isinstance(body, dict):
            raise CustomException(msg="同步服务响应格式异常", status_code=502)
        # A previous hook's debounce/accepted response is not a tracked job.
        run = body.get("run")
        if response.status_code not in (200, 202, 409) or body.get("ok") is not True:
            raise CustomException(msg="同步服务未接受请求，请检查Node-RED运行日志", status_code=502)
        if not isinstance(run, dict) or run.get("status") not in {"QUEUED", "RUNNING", "SUCCESS", "FAILED"}:
            raise CustomException(msg="同步服务不支持任务结果查询，请部署配套Node-RED流程", status_code=502)
        try:
            UUID(str(run["run_id"]))
        except (ValueError, KeyError, TypeError):
            raise CustomException(msg="同步服务返回的任务编号异常", status_code=502) from None
        if method == "GET" and run["run_id"] != path.lstrip("/"):
            raise CustomException(msg="同步服务返回了不匹配的任务", status_code=502)
        return {k: run[k] for k in (
            "run_id", "status", "stage", "tables_done", "tables_expected", "rows_written",
            "started_at", "finished_at", "message",
        ) if k in run}

    @classmethod
    async def start(cls, operator_id: int | None) -> dict:
        return await cls._request("POST", payload={"run_id": str(uuid4()), "operator_id": operator_id})

    @classmethod
    async def status(cls, run_id: UUID) -> dict:
        return await cls._request("GET", "/" + str(run_id))
