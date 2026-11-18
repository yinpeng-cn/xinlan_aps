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
  let pendingWrites = 0;

  function clear(){
    cache.clear();
    inflight.clear();
  }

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

  function abortReason(signal){
    return signal?.reason || new DOMException("请求已取消", "AbortError");
  }

  function withAbort(promise, signal){
    if(!signal) return promise;
    if(signal.aborted) return Promise.reject(abortReason(signal));
    return new Promise((resolve, reject)=>{
      const onAbort=()=>{cleanup();reject(abortReason(signal))};
      const cleanup=()=>signal.removeEventListener("abort",onAbort);
      signal.addEventListener("abort",onAbort,{once:true});
      promise.then(value=>{cleanup();resolve(value)},error=>{cleanup();reject(error)});
    });
  }

  function withoutSignal(input, init){
    const nextInit={...(init||{})};
    delete nextInit.signal;
    // Request 对象自身可能带 signal；复制成不带调用方取消信号的请求，
    // 让首个调用被取消时，仍不会把共享请求连带取消。
    if(typeof Request !== "undefined" && input instanceof Request){
      return [new Request(input,{...nextInit,signal:null}),undefined];
    }
    return [input,nextInit];
  }

  async function shared(key, input, init){
    const signal=init?.signal || input?.signal;
    const hit = cache.get(key);
    if (hit && hit.expires > Date.now()) return withAbort(Promise.resolve(replay(hit)),signal);
    let pending = inflight.get(key);
    if(!pending){
      const [sharedInput,sharedInit]=withoutSignal(input,init);
      pending = (async () => {
        const response = await original(sharedInput, sharedInit);
        const buffer = response.body === null ? null : await response.arrayBuffer();
        // 非 2xx 只共享这一次并发，不落缓存，避免 401/500 被后续请求复用。
        return { status: response.status, statusText: response.statusText, headers: response.headers, buffer,
          expires: response.ok && buffer !== null ? Date.now() + TTL : 0 };
      })();
      inflight.set(key,pending);
      pending.then(entry=>{
        if (inflight.get(key) === pending && entry.expires > Date.now()) cache.set(key, entry);
      },()=>{}).finally(()=>{
        if(inflight.get(key) === pending) inflight.delete(key);
      });
    }
    const entry=await withAbort(pending,signal);
    return replay(entry);
  }

  window.fetch = function(input, init){
    const path = isXinlanApi(input);
    if (!path) return original(input, init);
    const method = String(init?.method || input?.method || "GET").toUpperCase();
    if (method !== "GET") {
      clear();
      pendingWrites++;
      return original(input, init).finally(()=>{pendingWrites--;});
    }
    if(pendingWrites || ["no-store", "reload", "no-cache"].includes(init?.cache ?? input?.cache)){
      return original(input, init);
    }
    const authorization = new Headers(init?.headers ?? input?.headers).get("authorization");
    const key = JSON.stringify([path, authorization, init?.credentials ?? input?.credentials ?? "same-origin"]);
    return shared(key, input, init);
  };
  window.XinlanFetchCache = { clear, size(){ return cache.size; } };
})();
