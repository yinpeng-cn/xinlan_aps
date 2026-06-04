"""低代码平台 - Node-RED 动态代理（从 sys_param 读取服务地址）"""

import json
import re
import time
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from redis.asyncio.client import Redis

from app.common.enums import RedisInitKeyConfig
from app.core.dependencies import redis_getter
from app.core.logger import log
from app.core.redis_crud import RedisCURD

router = APIRouter(prefix="/lowcode", tags=["低代码平台"])

# 后端代理路径前缀（用于 HTML 路径重写）
# 注意：由于 root_path="/api/v1"，App 内部路径不含 /api/v1，
# 但浏览器页面 URL 包含 /api/v1，所以 PROXY_PREFIX 需要带上前缀
PROXY_PREFIX = "/api/v1/lowcode/nodered-proxy"

# ─── 全局 httpx 连接池复用 ─────────────────────────────
_client: httpx.AsyncClient | None = None


async def _get_client() -> httpx.AsyncClient:
    """获取全局 httpx 客户端（保持长连接，复用 TCP 连接池）"""
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=5.0),
            follow_redirects=True,
            limits=httpx.Limits(
                max_keepalive_connections=20,
                max_connections=100,
                keepalive_expiry=30.0,
            ),
        )
    return _client


# ─── nodered_url 内存缓存（30 秒过期，减少 Redis 查询） ──
_url_cache: dict = {"url": "", "expires_at": 0.0}
_CACHE_TTL = 30.0


async def _get_nodered_url(redis: Redis | None) -> str:
    now = time.time()
    if now < _url_cache["expires_at"]:
        return _url_cache["url"]
    if not redis:
        _url_cache["url"] = ""
        _url_cache["expires_at"] = now + _CACHE_TTL
        return ""
    config_key_prefix = RedisInitKeyConfig.SYSTEM_CONFIG.key
    raw = await RedisCURD(redis).get(f"{config_key_prefix}:nodered_url")
    if raw is None:
        _url_cache["url"] = ""
        _url_cache["expires_at"] = now + _CACHE_TTL
        return ""
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        data = json.loads(raw)
        url = data.get("config_value", "").rstrip("/")
    except (json.JSONDecodeError, AttributeError, TypeError):
        url = ""
    _url_cache["url"] = url
    _url_cache["expires_at"] = now + _CACHE_TTL
    return url


# ─── 预编译正则表达式 ──────────────────────────────────
_RE_HEAD = re.compile(r'(<head[^>]*>)', re.IGNORECASE)
_RE_ATTR = re.compile(r"""((?:src|href|action)\s*=\s*["'])/(?!\/)([^"']*["'])""")
_RE_URL = re.compile(r"""url\(["']?/(?!\/)([^"')\/][^"')]*)["']?\)""")


def _rewrite_html(html: str) -> str:
    """重写 HTML 中资源路径，适配后端代理前缀（使用预编译正则）"""
    # 1. 注入 <base> 标签（兜底处理相对路径）
    html = _RE_HEAD.sub(f'\\1<base href="{PROXY_PREFIX}/">', html, count=1)

    # 2. 重写 src/href/action 属性中的绝对路径
    def _rewrite_attr(match: re.Match) -> str:
        prefix = match.group(1)
        path = match.group(2)
        value = match.group(0)
        p = path.rstrip('"\'')
        if p.startswith(PROXY_PREFIX.lstrip("/")) or p.startswith("api/v1"):
            return value
        return f'{prefix}{PROXY_PREFIX}/{path}'

    html = _RE_ATTR.sub(_rewrite_attr, html)

    # 3. 重写 CSS url() 引用中的绝对路径
    def _rewrite_url(match: re.Match) -> str:
        path = match.group(1)
        value = match.group(0)
        if path.startswith(PROXY_PREFIX.lstrip("/")) or path.startswith("api/v1"):
            return value
        return f'url({PROXY_PREFIX}/{path})'

    html = _RE_URL.sub(_rewrite_url, html)
    return html


@router.api_route(
    "/nodered-proxy/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"],
)
async def nodered_proxy(
    path: str,
    request: Request,
    redis: Annotated[Redis | None, Depends(redis_getter)],
):
    """
    Node-RED 动态代理接口

    从 sys_param 动态读取 nodered_url，代理所有请求到实际的 Node-RED 服务。
    支持所有 HTTP 方法，自动重写 HTML 中的资源路径。
    使用场景：iframe 嵌入低代码平台，地址由参数管理动态配置。
    """
    nodered_url = await _get_nodered_url(redis)
    if not nodered_url:
        log.warning("Node-RED 服务地址未配置")
        return Response(
            content="Node-RED 服务地址未配置，请检查系统参数（nodered_url）",
            status_code=502,
            media_type="text/plain; charset=utf-8",
        )

    # 构建目标 URL
    target_url = f"{nodered_url}/{path.lstrip('/')}" if path else nodered_url

    log.info("Node-RED 代理: {} {} -> {}", request.method, request.url.path, target_url)

    # 转发请求头（跳过逐跳头）
    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower()
        not in ("host", "content-length", "content-encoding", "transfer-encoding")
    }

    body = await request.body()

    try:
        client = await _get_client()
        proxy_res = await client.request(
            method=request.method,
            url=target_url,
            headers=headers,
            content=body or None,
            params=request.query_params,
        )

        # 构建响应头（跳过逐跳头和 CSP）
        response_headers = {}
        skip_headers = {
            "transfer-encoding",
            "content-encoding",
            "content-security-policy",
        }
        for key, value in proxy_res.headers.items():
            if key.lower() not in skip_headers:
                response_headers[key] = value

        # 允许 iframe 嵌入
        response_headers["x-frame-options"] = "ALLOWALL"

        # HTML 响应需要重写资源路径
        content = proxy_res.content
        content_type = (proxy_res.headers.get("content-type") or "").lower()

        if "text/html" in content_type and content:
            rewritten = _rewrite_html(content.decode("utf-8"))
            content = rewritten.encode("utf-8")
            response_headers["content-length"] = str(len(content))

        return Response(
            content=content,
            status_code=proxy_res.status_code,
            headers=response_headers,
            media_type=proxy_res.headers.get("content-type"),
        )

    except httpx.ConnectError:
        log.error("Node-RED 服务不可达: {}", nodered_url)
        return Response(
            content="Node-RED 服务不可达，请检查服务是否正常运行",
            status_code=502,
            media_type="text/plain; charset=utf-8",
        )
    except httpx.TimeoutException:
        log.error("Node-RED 请求超时: {}", nodered_url)
        return Response(
            content="Node-RED 请求超时",
            status_code=504,
            media_type="text/plain; charset=utf-8",
        )
    except Exception as e:
        log.error("Node-RED 代理异常: {}", e)
        return Response(
            content=f"Node-RED 代理异常: {e!s}",
            status_code=500,
            media_type="text/plain; charset=utf-8",
        )


@router.get("/nodered-url", summary="获取 Node-RED 服务地址")
async def get_nodered_url(
    redis: Annotated[Redis | None, Depends(redis_getter)],
):
    """返回当前 sys_param 中配置的 Node-RED 服务地址（强制刷新缓存，读取最新值）"""
    _url_cache["expires_at"] = 0.0  # 强制过期，下次读取 Redis
    url = await _get_nodered_url(redis)
    return {"data": {"nodered_url": url}}
