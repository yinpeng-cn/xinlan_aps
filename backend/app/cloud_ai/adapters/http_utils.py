"""
HTTP 工具函数 - 认证、请求组装、响应解析

供 LocalHttpAdapter 和 CloudHttpAdapter 共用。
"""

import json
import re
from typing import Any

from app.cloud_ai.schemas import InvokeResult


def apply_auth(headers: dict, provider: Any) -> None:
    """根据 provider 的认证配置设置请求头"""
    auth_type = provider.auth_type or "none"
    auth_config = provider.auth_config or {}

    if auth_type == "bearer":
        token = auth_config.get("token", "")
        if token:
            headers["Authorization"] = f"Bearer {token}"
    elif auth_type == "api_key":
        api_key = auth_config.get("apiKey", "")
        key_header = auth_config.get("headerName", "X-API-Key")
        if api_key:
            headers[key_header] = api_key
    elif auth_type == "basic":
        import base64
        username = auth_config.get("username", "")
        password = auth_config.get("password", "")
        if username and password:
            encoded = base64.b64encode(f"{username}:{password}".encode()).decode()
            headers["Authorization"] = f"Basic {encoded}"


def build_request_body(endpoint: Any, payload: dict) -> dict:
    """
    按 endpoint.request_template 组装请求体
    支持 {{placeholder}} 占位符替换
    payload: {"input": {...}, "options": {...}}
    """
    template = endpoint.request_template or {}
    if template:
        body = json.loads(json.dumps(template))
        # 步骤1: 替换 {{placeholder}} 占位符
        body = _apply_placeholders(body, payload.get("input", {}))
        # 步骤2: 已被占位符消费的 key 不再合并到顶层（防止多余字段被 API 拒绝）
        consumed_keys = _find_placeholder_keys(template)
        remaining_input = {
            k: v for k, v in payload.get("input", {}).items()
            if k not in consumed_keys
        }
        _deep_merge(body, remaining_input)
        _deep_merge(body, payload.get("options", {}))
    else:
        body = {
            **payload.get("input", {}),
            **payload.get("options", {}),
        }
    return body


def _find_placeholder_keys(obj: Any) -> set:
    """递归扫描模板，找出所有 {{key}} 占位符中的 key 名称"""
    import re
    keys = set()
    if isinstance(obj, dict):
        for v in obj.values():
            keys.update(_find_placeholder_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            keys.update(_find_placeholder_keys(item))
    elif isinstance(obj, str):
        for match in re.finditer(r'\{\{(\w+)\}\}', obj):
            keys.add(match.group(1))
    return keys


def _apply_placeholders(obj: Any, data: dict) -> Any:
    """递归替换字符串中的 {{key}} 占位符为 data 中的值"""
    if isinstance(obj, dict):
        return {k: _apply_placeholders(v, data) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_apply_placeholders(item, data) for item in obj]
    elif isinstance(obj, str):
        for key, value in data.items():
            placeholder = "{{" + key + "}}"
            if placeholder in obj:
                obj = obj.replace(placeholder, _ensure_data_uri(str(value)))
        return obj
    return obj


def _ensure_data_uri(value: str) -> str:
    """如果值是纯 base64 图片数据，自动补全 data:image/...;base64, 前缀"""
    if value.startswith("data:image/") or value.startswith("http"):
        return value
    image_prefix_map = {
        "/9j": "data:image/jpeg;base64,",
        "iVBOR": "data:image/png;base64,",
        "R0lG": "data:image/gif;base64,",
        "UklGR": "data:image/webp;base64,",
        "Qk0": "data:image/bmp;base64,",
    }
    for prefix, data_uri in image_prefix_map.items():
        if value.startswith(prefix):
            return data_uri + value
    return value


def parse_response(endpoint: Any, raw_data: dict) -> InvokeResult:
    """
    按 endpoint.response_mapping 解析响应为统一格式
    无 mapping 时直接返回 json 类型
    """
    mapping = endpoint.response_mapping or {}

    if mapping:
        result_type = mapping.get("result_type", "json")
        content = _deep_get(raw_data, mapping.get("content_path", ""))
        result_url = _deep_get(raw_data, mapping.get("url_path", ""))
        result_json = _deep_get(raw_data, mapping.get("json_path", "")) if mapping.get("json_path") else raw_data

        return InvokeResult(
            result_type=result_type,
            content=str(content) if content else None,
            result_url=str(result_url) if result_url else None,
            result_json=result_json if isinstance(result_json, dict) else raw_data,
            raw=raw_data,
        )

    return InvokeResult(
        result_type="json",
        result_json=raw_data,
        raw=raw_data,
    )


def _deep_merge(target: dict, source: dict) -> None:
    """深层合并字典"""
    for key, value in source.items():
        if key in target and isinstance(target[key], dict) and isinstance(value, dict):
            _deep_merge(target[key], value)
        else:
            target[key] = value


def _deep_get(obj: dict, path: str) -> Any:
    """按点号路径取值，如 data.choices[0].text"""
    if not path:
        return None
    current = obj
    for part in path.replace("[", ".").replace("]", "").split("."):
        if not part:
            continue
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, (list, tuple)):
            try:
                idx = int(part)
                current = current[idx] if idx < len(current) else None
            except (ValueError, IndexError):
                return None
        else:
            return None
        if current is None:
            return None
    return current
