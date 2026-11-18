import json
from typing import Any


def redact_fields(value: Any) -> Any:
    if isinstance(value, dict):
        safe = {}
        for key, item in value.items():
            normalized = key.lower().replace("_", "").replace("-", "")
            secret = any(field in normalized for field in ("password", "token", "secret", "captcha"))
            secret = secret or normalized in {"authorization", "apikey", "signature", "credential", "credentials", "cookie"}
            safe[key] = "[已脱敏]" if secret else redact_fields(item)
        return safe
    if isinstance(value, list):
        return [redact_fields(item) for item in value]
    return value


def read_structured_payload(raw: str | bytes | None) -> dict | list | None:
    try:
        value = json.loads(raw) if raw else None
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        return None
    if isinstance(value, dict) and isinstance(value.get("body"), str):
        value.pop("body")
    return value if isinstance(value, (dict, list)) else None
