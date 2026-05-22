import request from "@/utils/request";

const ADMIN_PATH = "/admin";

export interface ProductModuleItem extends BaseType {
  module_code: string;
  module_name: string;
  category?: string;
  api_prefix?: string;
  frontend_module?: string;
  entry_route?: string;
  icon?: string;
  version?: string;
  module_status?: string;
  owner_team?: string;
  config?: Record<string, any>;
}

export interface AsyncTaskItem extends BaseType {
  task_id: string;
  module_code: string;
  task_type: string;
  task_name: string;
  task_status: string;
  progress: number;
  trace_id?: string;
  failure_reason?: string;
}

export interface AlertItem extends BaseType {
  module_code: string;
  alert_level: string;
  alert_type: string;
  title: string;
  content?: string;
  handle_status: string;
}

export const ProductizationAdminAPI = {
  listProductModules(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<ProductModuleItem[]>>>({
      url: `${ADMIN_PATH}/product-modules/list`,
      method: "get",
      params,
    });
  },
  listTenantAuth(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: `${ADMIN_PATH}/product-modules/tenant-auth`,
      method: "get",
      params,
    });
  },
  listProjects(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: `${ADMIN_PATH}/product-modules/projects`,
      method: "get",
      params,
    });
  },
  listTasks(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<AsyncTaskItem[]>>>({
      url: `${ADMIN_PATH}/tasks/list`,
      method: "get",
      params,
    });
  },
  listAudit(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<any[]>>>({
      url: `${ADMIN_PATH}/audit/list`,
      method: "get",
      params,
    });
  },
  listAlerts(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<AlertItem[]>>>({
      url: `${ADMIN_PATH}/alert/list`,
      method: "get",
      params,
    });
  },
};

export default ProductizationAdminAPI;
