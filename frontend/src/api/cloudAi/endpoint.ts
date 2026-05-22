import request from "@/utils/request";

const API_PATH = "/cloud-ai/endpoints";

const EndpointAPI = {
  list(params: {
    page_no: number;
    page_size: number;
    name?: string;
    capability?: string;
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
  test(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}/test`,
      method: "post",
    });
  },
};

export default EndpointAPI;
