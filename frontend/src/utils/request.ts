import axios, {
  type InternalAxiosRequestConfig,
  type AxiosResponse,
  type AxiosInstance,
  type AxiosError,
} from "axios";
import qs from "qs";
import { useUserStoreHook } from "@/store/modules/user.store";
import { ResultEnum } from "@/enums/api/result.enum";
import { Auth } from "@/utils/auth";
import router from "@/router";

/** 判断是否在 iframe 中 */
function isInIframe(): boolean {
  try {
    return window.self !== window.top;
  } catch {
    return true;
  }
}

// ==================== 请求去重与响应缓存 ====================
/** GET 请求响应缓存（短 TTL，减少短时间内重复请求） */
const responseCache = new Map<string, { data: any; timestamp: number }>();
const RESPONSE_CACHE_TTL = 3000; // 3 秒

/** 不缓存的 URL 模式（验证码、认证等需要每次获取最新数据） */
const CACHE_EXCLUDE_PATTERNS = ["/captcha/", "/login", "/logout", "/auth/"];

/** 判断请求是否应该跳过缓存 */
function shouldSkipCache(url: string): boolean {
  return CACHE_EXCLUDE_PATTERNS.some((pattern) => url.includes(pattern));
}

/** 生成请求缓存键 */
function getCacheKey(config: InternalAxiosRequestConfig): string {
  const url = config.url || "";
  const method = (config.method || "GET").toUpperCase();
  let key = `${method}:${url}`;
  if (config.params) {
    key += `:${JSON.stringify(config.params)}`;
  }
  if (config.data && method === "GET") {
    key += `:${JSON.stringify(config.data)}`;
  }
  return key;
}

/** 清除所有响应缓存（在 POST/PUT/DELETE 后调用） */
function clearResponseCache() {
  responseCache.clear();
}

/**
 * 创建 HTTP 请求实例
 */
const httpRequest: AxiosInstance = axios.create({
  baseURL: "/api/v1",
  timeout: import.meta.env.VITE_TIMEOUT,
  headers: { "Content-Type": "application/json;charset=utf-8" },
  paramsSerializer: (params) => qs.stringify(params, { indices: false }),
});

/**
 * 请求拦截器 - 添加 Authorization 头
 */
httpRequest.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const accessToken = Auth.getAccessToken();

    // 如果未手动设置 Authorization 且用户已登录，则自动携带 Token
    if (!config.headers.Authorization && accessToken) {
      config.headers.Authorization = `Bearer ${accessToken}`;
    }

    const userStore = useUserStoreHook();
    const tenantId = userStore.basicInfo?.tenant_id;
    if (tenantId) {
      config.headers["X-Tenant-Id"] = tenantId;
    }

    // GET 请求响应缓存：相同请求在 TTL 内直接复用缓存，跳过 HTTP 请求
    // 验证码、认证等端点每次都需要最新数据，跳过缓存
    const method = (config.method || "GET").toUpperCase();
    if (method === "GET" && !shouldSkipCache(config.url || "")) {
      const cacheKey = getCacheKey(config);
      const cached = responseCache.get(cacheKey);
      if (cached && Date.now() - cached.timestamp < RESPONSE_CACHE_TTL) {
        config.adapter = (cfg: any) =>
          Promise.resolve({
            data: cached.data,
            status: 200,
            statusText: "OK (cached)",
            headers: {},
            config: cfg,
            request: {},
          });
      }
    }

    return config;
  },
  (error) => {
    ElMessage.error(error);
    return Promise.reject(error);
  }
);

/**
 * 响应拦截器 - 统一处理响应和错误
 */
httpRequest.interceptors.response.use(
  (response: AxiosResponse<ApiResponse>) => {
    // 如果响应是二进制流，则直接返回（用于文件下载、Excel 导出等）
    if (response.config.responseType === "blob") {
      return response;
    }

    const data = response.data;

    // 检查请求是否失败
    if (data?.code !== ResultEnum.SUCCESS) {
      ElMessage.error(data?.msg || "接口响应异常，请检查后端服务和代理配置");
      return Promise.reject(response);
    }

    // GET 请求成功响应缓存（后续相同请求在TTL内直接复用）
    const respMethod = (response.config.method || "GET").toUpperCase();
    if (respMethod === "GET" && !shouldSkipCache(response.config.url || "")) {
      const respCacheKey = getCacheKey(response.config);
      responseCache.set(respCacheKey, { data: response.data, timestamp: Date.now() });
    }

    // 非 GET 请求成功后清除缓存（数据已变更，缓存可能过时）
    if ((response.config.method || "GET").toUpperCase() !== "GET") {
      clearResponseCache();
    }

    return response;
  },
  async (error: AxiosError<ApiResponse>) => {
    if (
      error.config?.url?.endsWith("/confirm-and-generate-schedule-chain") &&
      (error.response?.status === 504 || (!error.response && (
        error.code === "ECONNABORTED" || error.code === "ETIMEDOUT" || error.message?.includes("timeout")
      )))
    ) {
      const pendingResult = new Error("后端仍可能在排产，请先刷新总览核对结果。");
      pendingResult.name = "ScheduleResponseTimeout";
      return Promise.reject(pendingResult);
    }
    // 处理网络错误（连接拒绝、超时等）
    if (!error.response) {
      let errorMessage = "网络连接异常";

      // 根据错误类型提供更友好的提示
      if (error.message?.includes("ECONNREFUSED")) {
        errorMessage = "服务器连接失败，请检查后端服务是否正常运行";
      } else if (error.message?.includes("timeout")) {
        errorMessage = "请求超时，请稍后重试";
      } else if (error.message?.includes("Network Error")) {
        errorMessage = "网络连接错误，请检查您的网络设置";
      }

      console.error("网络请求失败:", error);
      ElMessage.error(errorMessage);
      return Promise.reject(new Error(errorMessage));
    }

    const data = error.response?.data;
    // 排产确认的结构化诊断需要交给页面展示和定位配置入口。
    if (
      error.config?.url?.endsWith("/confirm-and-generate-schedule-chain") &&
      data?.data?.reason_code === "SCHEDULING_RESOURCE_FAILURE" &&
      Array.isArray(data.data.diagnostics)
    ) {
      const failure = new Error(data.msg || "排产资源条件未满足");
      return Promise.reject(Object.assign(failure, { diagnostics: data.data.diagnostics }));
    }

    // 处理blob类型的错误响应
    if (error.response?.config.responseType === "blob" && error.response.data instanceof Blob) {
      try {
        // 将blob转换为JSON
        const text = await new Response(error.response.data).text();
        const jsonData: ApiResponse = JSON.parse(text);

        if (jsonData.code === ResultEnum.ERROR) {
          ElMessage.error(jsonData.msg || "请求错误");
          return Promise.reject(new Error(jsonData.msg || "请求错误"));
        } else if (jsonData.code === ResultEnum.EXCEPTION) {
          ElMessage.error(jsonData.msg || "服务异常");
          return Promise.reject(new Error(jsonData.msg || "服务异常"));
        }
      } catch (e) {
        console.error("请求异常:", e);
        // 如果无法解析为JSON，则使用默认错误处理
        ElMessage.error("数据解析失败");
        return Promise.reject(new Error("数据解析失败"));
      }
    }

    if (data?.code === ResultEnum.TOKEN_EXPIRED) {
      await redirectToLogin("登录已过期，请重新登录");
      return Promise.reject(new Error(data.msg));
    } else if (data?.code === ResultEnum.ERROR) {
      ElMessage.error(data.msg || "请求错误");
      return Promise.reject(new Error(data.msg || "请求错误"));
    } else if (data?.code === ResultEnum.UNAUTHORIZED) {
      ElMessage.error(data.msg || "暂无权限");
      return Promise.reject(new Error(data.msg || "请求错误"));
    } else if (data?.code === ResultEnum.EXCEPTION) {
      ElMessage.error(data.msg || "服务异常");
      return Promise.reject(new Error(data.msg || "服务异常"));
    } else {
      const errMsg = data?.msg || data?.message || "请求处理失败";
      ElMessage.error(errMsg);
      return Promise.reject(error);
    }
  }
);

/**
 * 重定向到登录页面
 */
async function redirectToLogin(message: string = "请重新登录"): Promise<void> {
  try {
    ElNotification({
      title: "提示",
      message,
      type: "warning",
      duration: 3000,
    });

    await useUserStoreHook().resetAllState();

    // 跳转到登录页，保留当前路由用于登录后跳转
    const currentPath = router.currentRoute.value.fullPath;
    await router.push(`/login?redirect=${encodeURIComponent(currentPath)}`);
  } catch (error: any) {
    ElMessage.error(error.message);
  }
}

export default httpRequest;

