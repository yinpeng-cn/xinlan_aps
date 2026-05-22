import request from "@/utils/request";

const API_PATH = "/cloud-ai/caller-apps";

const CallerAppAPI = {
  list(params: {
    page_no: number;
    page_size: number;
    name?: string;
  }) {
    return request<ApiResponse>({
      url: API_PATH,
      method: "get",
      params,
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
  resetToken(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}/reset-token`,
      method: "post",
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
  remove(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/${id}`,
      method: "delete",
    });
  },
};

export default CallerAppAPI;
