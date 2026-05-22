import request from "@/utils/request";

const InvokeAPI = {
  invoke(data: {
    function_code: string;
    tenant_id?: string;
    input: any;
    options?: any;
  }) {
    return request<ApiResponse>({
      url: "/cloud-ai/invoke",
      method: "post",
      data,
    });
  },
};

export default InvokeAPI;
