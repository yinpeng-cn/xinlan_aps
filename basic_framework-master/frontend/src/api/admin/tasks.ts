import request from "@/utils/request";

const API_PATH = "/admin/tasks";

export interface AsyncTaskItem extends BaseType {
  task_id: string;
  module_code: string;
  project_id?: number;
  task_type: string;
  task_name: string;
  task_status: string;
  progress: number;
  trace_id?: string;
  request_payload?: Record<string, any>;
  result_payload?: Record<string, any>;
  failure_reason?: string;
}

const TaskAPI = {
  list(params?: Partial<PageQuery>) {
    return request<ApiResponse<PageResult<AsyncTaskItem[]>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params,
    });
  },
};

export default TaskAPI;
