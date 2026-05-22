import request from "@/utils/request";

export const SchedulingAPI = {
  overview() {
    return request<ApiResponse<any>>({ url: "/product/scheduling/overview", method: "get" });
  },
  workOrders(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/product/scheduling/work-orders",
      method: "get",
      params,
    });
  },
  resources(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/product/scheduling/resources",
      method: "get",
      params,
    });
  },
  planBatches(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/product/scheduling/plan-batches",
      method: "get",
      params,
    });
  },
  run() {
    return request<ApiResponse<{ task_id: string; status: string; trace_id: string }>>({
      url: "/product/scheduling/run",
      method: "post",
    });
  },
  gantt(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: "/product/scheduling/gantt",
      method: "get",
      params,
    });
  },
  analysis() {
    return request<ApiResponse<any[]>>({ url: "/product/scheduling/analysis", method: "get" });
  },
};

export default SchedulingAPI;
