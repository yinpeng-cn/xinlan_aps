/* 启动阶段同一只读接口会被多个模块各拉一次（/xinlan/beams 两处、/xinlan/workshop-calendars 四处），
   每次都打一遍全表慢查询，PG 连接池只有 10 个，互相排队。这里在 fetch 层合并并发请求并缓存几秒；
   任何写请求立刻清空缓存，避免改完数据又读到旧值。 */
(function(){
  "use strict";

  const TTL = 4000;
  const PREFIX = "/api/v1/xinlan/";
  const NULL_BODY_STATUS = new Set([101, 103, 204, 205, 304]);
  const inflight = new Map();
  const cache = new Map();
  const original = window.fetch.bind(window);

  function pathname(input){
    const url = typeof input === "string" || input instanceof URL ? String(input) : input?.url || "";
    if (!url) return "";
    try{
      const parsed = new URL(url, location.origin);
      return parsed.origin === location.origin ? parsed.pathname + parsed.search : "";
    }catch(_){
      return "";
    }
  }

  function isXinlanApi(input){
    const path = pathname(input);
    return path.startsWith(PREFIX) ? path : null;
  }

  function replay(entry){
    return new Response(NULL_BODY_STATUS.has(entry.status) ? null : entry.buffer, {
      status: entry.status, statusText: entry.statusText, headers: entry.headers,
    });
  }

  async function shared(key, input, init){
    const hit = cache.get(key);
    if (hit && hit.expires > Date.now()) return replay(hit);
    const pending = inflight.get(key);
    if (pending) return replay(await pending);
    const task = (async () => {
      const response = await original(input, init);
      const buffer = response.body === null ? null : await response.arrayBuffer();
      // 非 2xx 只共享这一次并发，不落缓存，避免 401/500 被后续请求复用。
      return { status: response.status, statusText: response.statusText, headers: response.headers, buffer,
        expires: response.ok && buffer !== null ? Date.now() + TTL : 0 };
    })();
    inflight.set(key, task);
    try{
      const entry = await task;
      if (entry.expires > Date.now()) cache.set(key, entry);
      return replay(entry);
    }finally{
      inflight.delete(key);
    }
  }

  window.fetch = function(input, init){
    const key = isXinlanApi(input);
    if (!key) return original(input, init);
    const method = String(init?.method || input?.method || "GET").toUpperCase();
    if (method !== "GET") { cache.clear(); return original(input, init); }
    // 带 signal 的请求可能是调用方自己取消的，不参与共享。
    if (init?.signal || input?.signal) return original(input, init);
    return shared(key, input, init);
  };
  window.XinlanFetchCache = { clear(){ cache.clear(); }, size(){ return cache.size; } };
})();
