import request from "@/utils/request";

const API_PATH = "/xinlan/customers";

export interface XinlanCustomer {
  id: number;
  tenant_id?: string | null;
  tenant_name?: string | null;
  customer_code: string;
  customer_name: string;
  customer_level?: string | null;
  region_code?: string | null;
  priority_score?: number | null;
  allow_cross_order_combine?: boolean | null;
  allow_cross_customer_combine?: boolean | null;
  status?: string | null;
  source_system?: string | null;
  source_version?: string | null;
  created_time?: string | null;
  updated_time?: string | null;
}

export interface CustomerQuery {
  customer_name?: string;
  customer_level?: string;
}

export interface CustomerCreateForm {
  customer_code: string;
  customer_name: string;
  customer_level?: string;
  region_code?: string;
  priority_score?: number;
  allow_cross_order_combine?: boolean;
  allow_cross_customer_combine?: boolean;
  source_system?: string;
  source_version?: string;
}

export interface CustomerUpdateForm {
  customer_name?: string;
  customer_level?: string;
  region_code?: string;
  priority_score?: number;
  allow_cross_order_combine?: boolean;
  allow_cross_customer_combine?: boolean;
  source_system?: string;
  source_version?: string;
}

/**
 * Xinlan 客户主数据接口。
 * request.ts 会自动携带当前登录用户的 Token 和租户 ID。
 */
export const XinlanCustomerAPI = {
  list(query: CustomerQuery) {
    return request<ApiResponse<XinlanCustomer[]>>({
      url: API_PATH,
      method: "get",
      params: query,
    });
  },

  create(data: CustomerCreateForm) {
    return request<ApiResponse<XinlanCustomer>>({
      url: API_PATH,
      method: "post",
      data,
    });
  },

  update(id: number, data: CustomerUpdateForm) {
    return request<ApiResponse<XinlanCustomer>>({
      url: `${API_PATH}/${id}`,
      method: "put",
      data,
    });
  },

  remove(id: number) {
    return request<ApiResponse<{ customer_id: number }>>({
      url: `${API_PATH}/${id}`,
      method: "delete",
    });
  },
};

