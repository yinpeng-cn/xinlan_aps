import request from "@/utils/request";

const API_PATH = "/cloud-ai/providers";

const ProviderAPI = {
  list(params: {
    page_no: number;
    page_size: number;
    name?: string;
    provider_type?: string;
  }) {
    return request<ApiResponse>({
      url: API_PATH,
      method: "get",
      params,
    });
  },
  get(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}`,
      method: "get",
    });
  },
  create(data: any) {
    return request<ApiResponse>({
      url: API_PATH,
      method: "post",
      data,
    });
  },
  update(id: number, data: any) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}`,
      method: "put",
      data,
    });
  },
  delete(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}`,
      method: "delete",
    });
  },
  enable(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}/enable`,
      method: "put",
    });
  },
  disable(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}/disable`,
      method: "put",
    });
  },
};

export default ProviderAPI;
