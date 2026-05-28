import request from "@/utils/request";

const API_PATH = "/cloud-ai/recharge-orders";

const RechargeAPI = {
  list(params: {
    page_no: number;
    page_size: number;
    tenant_id?: string;
    status?: string;
  }) {
    return request<ApiResponse>({
      url: API_PATH,
      method: "get",
      params,
    });
  },
  create(data: {
    tenant_id: string;
    endpoint_id: number;
    purchase_count: number;
    remark?: string;
  }) {
    return request<ApiResponse>({
      url: API_PATH,
      method: "post",
      data,
    });
  },
  approve(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}/approve`,
      method: "put",
    });
  },
  reject(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}/reject`,
      method: "put",
    });
  },
};

export default RechargeAPI;
