import request from "@/utils/request";

export const ImageDesignAPI = {
  overview() {
    return request<ApiResponse<any>>({ url: "/product/image-design/overview", method: "get" });
  },
  elements(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/product/image-design/elements",
      method: "get",
      params,
    });
  },
  generate() {
    return request<ApiResponse<{ task_id: string; status: string; trace_id: string }>>({
      url: "/product/image-design/generate",
      method: "post",
    });
  },
  jobs(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/product/image-design/jobs",
      method: "get",
      params,
    });
  },
  schemes(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/product/image-design/schemes",
      method: "get",
      params,
    });
  },
  processOutput(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/product/image-design/process-output",
      method: "get",
      params,
    });
  },
};

export default ImageDesignAPI;
