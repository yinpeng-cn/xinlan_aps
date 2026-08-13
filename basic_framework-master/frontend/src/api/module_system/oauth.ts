import request from "@/utils/request";

const API_PATH = "/system/oauth";

const OAuthAPI = {
  /** OAuth2 授权确认 */
  authorize(params: {
    client_id: string;
    redirect_uri: string;
    response_type?: string;
    scope?: string;
    state?: string;
    code_challenge?: string;
    code_challenge_method?: string;
  }) {
    return request<ApiResponse>({
      url: `${API_PATH}/authorize`,
      method: "get",
      params,
    });
  },

  /** 获取OAuth客户端列表 */
  list(query?: OAuthClientPageQuery) {
    return request<ApiResponse<PageResult<OAuthClientTable[]>>>({
      url: `${API_PATH}/client/list`,
      method: "get",
      params: query,
    });
  },

  /** 获取OAuth客户端详情 */
  detail(id: number) {
    return request<ApiResponse<OAuthClientTable>>({
      url: `${API_PATH}/client/${id}`,
      method: "get",
    });
  },

  /** 创建OAuth客户端 */
  create(body: OAuthClientForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/client/create`,
      method: "post",
      data: body,
    });
  },

  /** 更新OAuth客户端 */
  update(id: number, body: OAuthClientForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/client/update/${id}`,
      method: "put",
      data: body,
    });
  },

  /** 重置客户端密钥 */
  resetSecret(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/client/reset-secret/${id}`,
      method: "put",
    });
  },

  /** 删除OAuth客户端 */
  delete(body: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/client/delete`,
      method: "delete",
      data: body,
    });
  },

  /** 批量修改状态 */
  batchSetAvailable(body: BatchType) {
    return request<ApiResponse>({
      url: `${API_PATH}/client/available/setting`,
      method: "patch",
      data: body,
    });
  },
  /** 获取OAuth客户端基本信息（公开） */
  clientInfo(clientId: string) {
    return request<ApiResponse>({
      url: `${API_PATH}/client/info`,
      method: "get",
      params: { client_id: clientId },
    });
  },
};

export default OAuthAPI;

export interface OAuthClientPageQuery extends PageQuery {
  name?: string;
  status?: string;
  tenant_id?: string;
}

export interface OAuthClientTable extends BaseType {
  client_id?: string;
  client_secret?: string;
  name?: string;
  redirect_uris?: string;
  redirect_uris_parsed?: string[];
  granted_scopes?: string;
  tenant_id?: string;
  expires_time?: string;
}

export interface OAuthClientForm extends BaseFormType {
  name?: string;
  redirect_uris: string[];
  granted_scopes?: string;
  tenant_id?: string;
  expires_time?: string;
}
