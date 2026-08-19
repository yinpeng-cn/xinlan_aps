from fastapi.routing import APIRoute

from app.plugin.module_xinlan.customer.controller import CustomerRouter
from app.plugin.module_xinlan.process_route.controller import ProcessRouteRouter
from main import create_app


def test_xinlan_routes_require_business_permissions() -> None:
    """每个 Xinlan 接口都必须声明具体权限，不能退回仅验证登录。"""

    expected_permissions = {
        ("GET", "/customers"): "module_xinlan:customer:query",
        ("POST", "/customers"): "module_xinlan:customer:create",
        ("GET", "/customers/{customer_id}"): "module_xinlan:customer:query",
        ("PUT", "/customers/{customer_id}"): "module_xinlan:customer:update",
        ("DELETE", "/customers/{customer_id}"): "module_xinlan:customer:delete",
        (
            "GET",
            "/process-routes/{route_id}/operations",
        ): "module_xinlan:process_operation:query",
        (
            "GET",
            "/process-routes/{route_id}/operations/{process_operation_id}",
        ): "module_xinlan:process_operation:query",
        (
            "POST",
            "/process-routes/{route_id}/operations",
        ): "module_xinlan:process_operation:create",
        (
            "PUT",
            "/process-routes/{route_id}/operations/{process_operation_id}",
        ): "module_xinlan:process_operation:update",
        (
            "DELETE",
            "/process-routes/{route_id}/operations/{process_operation_id}",
        ): "module_xinlan:process_operation:delete",
        ("GET", "/process-routes"): "module_xinlan:process_route:query",
        ("GET", "/process-routes/{route_id}"): "module_xinlan:process_route:query",
        ("POST", "/process-routes"): "module_xinlan:process_route:create",
        ("PUT", "/process-routes/{route_id}"): "module_xinlan:process_route:update",
        ("DELETE", "/process-routes/{route_id}"): "module_xinlan:process_route:delete",
        ("POST", "/process-routes/import"): "module_xinlan:process_route:create",
        ("POST", "/process-routes/sync"): "module_xinlan:process_route:query",
    }

    actual_permissions: dict[tuple[str, str], str] = {}
    for router in (CustomerRouter, ProcessRouteRouter):
        for route in router.routes:
            if not isinstance(route, APIRoute):
                continue

            auth_dependencies = [
                dependency.call
                for dependency in route.dependant.dependencies
                if type(dependency.call).__name__ == "AuthPermission"
            ]
            assert len(auth_dependencies) == 1
            assert len(auth_dependencies[0].permissions) == 1

            method = next(iter(route.methods))
            actual_permissions[(method, route.path)] = auth_dependencies[0].permissions[0]

    assert actual_permissions == expected_permissions


def test_xinlan_openapi_uses_unified_response_schema() -> None:
    """Swagger 的成功响应必须描述真实的统一响应外层。"""

    openapi = create_app().openapi()
    expected_fields = {"code", "msg", "data", "status_code", "success"}

    xinlan_operations = [
        operation
        for path, path_item in openapi["paths"].items()
        if path.startswith("/xinlan/")
        for method, operation in path_item.items()
        if method in {"get", "post", "put", "delete"}
    ]

    assert len(xinlan_operations) >= 15
    for operation in xinlan_operations:
        response_schema = operation["responses"]["200"]["content"][
            "application/json"
        ]["schema"]
        schema_name = response_schema["$ref"].rsplit("/", maxsplit=1)[-1]
        schema_properties = openapi["components"]["schemas"][schema_name]["properties"]
        assert set(schema_properties) == expected_fields
