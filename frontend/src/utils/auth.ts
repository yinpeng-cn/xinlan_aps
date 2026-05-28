import { Storage } from "@/utils/storage";
import { AUTH_KEYS } from "@/constants";

/**
 * 身份验证工具类
 * 集中管理所有与认证相关的功能，包括：
 * - 登录状态判断
 * - Token 的存取
 * - 记住我功能的状态管理
 * - iframe 嵌入 Token 注入（postMessage + URL 参数）
 */
export class Auth {
  /**
   * 判断用户是否已登录
   */
  static isLoggedIn(): boolean {
    return !!Auth.getAccessToken();
  }

  /**
   * 获取当前有效的访问令牌
   */
  static getAccessToken(): string {
    const isRememberMe = Storage.get<boolean>(AUTH_KEYS.REMEMBER_ME, false);
    return isRememberMe
      ? Storage.get(AUTH_KEYS.ACCESS_TOKEN, "")
      : Storage.sessionGet(AUTH_KEYS.ACCESS_TOKEN, "");
  }

  /**
   * 获取刷新令牌
   */
  static getRefreshToken(): string {
    const isRememberMe = Storage.get<boolean>(AUTH_KEYS.REMEMBER_ME, false);
    return isRememberMe
      ? Storage.get(AUTH_KEYS.REFRESH_TOKEN, "")
      : Storage.sessionGet(AUTH_KEYS.REFRESH_TOKEN, "");
  }

  /**
   * 设置访问令牌和刷新令牌
   */
  static setTokens(accessToken: string, refreshToken: string, rememberMe: boolean): void {
    Storage.set(AUTH_KEYS.REMEMBER_ME, rememberMe);
    if (rememberMe) {
      Storage.set(AUTH_KEYS.ACCESS_TOKEN, accessToken);
      Storage.set(AUTH_KEYS.REFRESH_TOKEN, refreshToken);
    } else {
      Storage.sessionSet(AUTH_KEYS.ACCESS_TOKEN, accessToken);
      Storage.sessionSet(AUTH_KEYS.REFRESH_TOKEN, refreshToken);
      Storage.remove(AUTH_KEYS.ACCESS_TOKEN);
      Storage.remove(AUTH_KEYS.REFRESH_TOKEN);
    }
  }

  /**
   * 从 URL 参数中提取 token（iframe 嵌入场景）
   * 例如: https://domain/#/page?token=xxx
   */
  static injectTokenFromUrl(): boolean {
    const hashQuery = window.location.hash.split("?")[1] || "";
    const urlQuery = window.location.search || "";
    const params = new URLSearchParams(hashQuery || urlQuery);
    const token = params.get("token");
    const refreshToken = params.get("refresh_token") || token;
    if (token) {
      Auth.setTokens(token, refreshToken || token, true);
      // 清除 URL 中的 token，避免泄露
      const cleanUrl = window.location.href.replace(/[?&](token|refresh_token)=[^&]+/g, "");
      window.history.replaceState({}, "", cleanUrl);
      return true;
    }
    return false;
  }

  /**
   * 初始化 postMessage 监听（iframe 嵌入场景）
   * 父页面通过 postMessage 发送 token
   */
  static initPostMessageListener(): void {
    window.addEventListener("message", (event: MessageEvent) => {
      // 验证来源（生产环境改为具体域名）
      // if (event.origin !== "https://外部系统域名") return;
      if (event.data?.type === "SET_TOKEN") {
        Auth.setTokens(event.data.token, event.data.refreshToken || event.data.token, true);
      }
      if (event.data?.type === "LOGOUT") {
        Auth.clearAuth();
      }
    });
  }

  /**
   * 清除所有身份验证相关的数据
   */
  static clearAuth(): void {
    Storage.remove(AUTH_KEYS.ACCESS_TOKEN);
    Storage.remove(AUTH_KEYS.REFRESH_TOKEN);
    Storage.sessionRemove(AUTH_KEYS.ACCESS_TOKEN);
    Storage.sessionRemove(AUTH_KEYS.REFRESH_TOKEN);
  }

  static getRememberMe(): boolean {
    return Storage.get<boolean>(AUTH_KEYS.REMEMBER_ME, false);
  }
}
