import request from "@/utils/request";

const API_PATH = "/application/job";

const AICUSTOMERAPI = {
  listCustomer(query: JobPageQuery) {
    return request<ApiResponse<PageResult<JobTable[]>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },
};

export default AICUSTOMERAPI;

export interface JobPageQuery extends PageQuery {
  name?: string;
  status?: string;
  country?: string;
  continent?: string;
  region?: string;
}
export interface JobTable extends BaseType {
  name: string;
  func?: string;
  trigger?: string;
  args?: string;
  kwargs?: string;
  coalesce?: boolean;
  max_instances?: number;
  jobstore?: string;
  executor?: string;
  trigger_args?: string;
  start_date?: string;
  end_date?: string;
  created_by?: CommonType;
  updated_by?: CommonType;
}
