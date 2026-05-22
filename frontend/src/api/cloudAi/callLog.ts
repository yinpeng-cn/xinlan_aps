import request from "@/utils/request";

const LOG_PATH = "/cloud-ai/call-logs";
const STAT_PATH = "/cloud-ai/stat";

const CallLogAPI = {
  list(params: {
    page_no: number;
    page_size: number;
    tenant_id?: string;
    function_code?: string;
    call_status?: string;
  }) {
    return request<ApiResponse>({
      url: LOG_PATH,
      method: "get",
      params,
    });
  },
  get(requestId: string) {
    return request<ApiResponse>({
      url: `${LOG_PATH}/${requestId}`,
      method: "get",
    });
  },
  statDaily(params: {
    page_no: number;
    page_size: number;
    tenant_id?: string;
  }) {
    return request<ApiResponse>({
      url: `${STAT_PATH}/daily`,
      method: "get",
      params,
    });
  },
  tenantSummary() {
    return request<ApiResponse>({
      url: `${STAT_PATH}/tenant-summary`,
      method: "get",
    });
  },
};

export default CallLogAPI;
