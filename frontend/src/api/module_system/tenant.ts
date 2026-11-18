import request from "@/utils/request";

const API_PATH = "/system/tenant";

const TenantAPI = {
  listTenant(query: TenantPageQuery) {
    return request<ApiResponse<PageResult<TenantTable[]>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  listTenantAvailable() {
    return request<ApiResponse<TenantTable[]>>({
      url: `${API_PATH}/available`,
      method: "get",
    });
  },

  detailTenant(query: number) {
    return request<ApiResponse<TenantTable>>({
      url: `${API_PATH}/detail/${query}`,
      method: "get",
    });
  },

  createTenant(body: TenantForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updateTenant(id: number, body: TenantForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  deleteTenant(body: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/delete`,
      method: "delete",
      data: body,
    });
  },

  batchTenant(body: BatchType) {
    return request<ApiResponse>({
      url: `${API_PATH}/available/setting`,
      method: "patch",
      data: body,
    });
  },

  exportTenant(body: TenantPageQuery) {
    return request<Blob>({
      url: `${API_PATH}/export`,
      method: "post",
      data: body,
      responseType: "blob",
    });
  },
};

export default TenantAPI;

export interface TenantPageQuery extends PageQuery {
  name?: string;
  code?: string;
  status?: string;
  created_time?: string[];
  updated_time?: string[];
  created_id?: number;
  updated_id?: number;
}

export interface TenantTable extends BaseType {
  name?: string;
  code?: string;
  order?: number;
  contact_name?: string;
  contact_phone?: string;
  email?: string;
  sales_email?: string;
  address?: string;
  tenant_id?: string;
  created_by?: CommonType;
  updated_by?: CommonType;
}

export interface TenantForm extends BaseFormType {
  name?: string;
  code?: string;
  order?: number;
  contact_name?: string;
  contact_phone?: string;
  email?: string;
  sales_email?: string;
  address?: string;
}
