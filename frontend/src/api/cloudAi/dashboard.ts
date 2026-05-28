import request from "@/utils/request";

const API_PATH = "/cloud-ai/dashboard";

const DashboardAPI = {
  /** AI调用统计概览 */
  getSummary(params: {
    tenant_id?: string;
    start_date?: string;
    end_date?: string;
  }) {
    return request<ApiResponse<DashboardSummary>>({
      url: `${API_PATH}/summary`,
      method: "get",
      params,
    });
  },

  /** 调用趋势（年/月/日） */
  getTrend(params: {
    tenant_id?: string;
    granularity?: "day" | "month" | "year";
    start_date?: string;
    end_date?: string;
  }) {
    return request<ApiResponse<DashboardTrendItem[]>>({
      url: `${API_PATH}/trend`,
      method: "get",
      params,
    });
  },

  /** 端点调用分布饼图 */
  getEndpointPie(params: {
    tenant_id?: string;
    start_date?: string;
    end_date?: string;
  }) {
    return request<ApiResponse<EndpointPieItem[]>>({
      url: `${API_PATH}/endpoint-pie`,
      method: "get",
      params,
    });
  },

  /** 租户配额余量 */
  getRemaining(params: { tenant_id?: string }) {
    return request<ApiResponse<RemainingItem[]>>({
      url: `${API_PATH}/remaining`,
      method: "get",
      params,
    });
  },

  /** 同比/环比对比 */
  getComparison(params: {
    tenant_id?: string;
    granularity?: string;
    current_start?: string;
    current_end?: string;
    prev_start?: string;
    prev_end?: string;
  }) {
    return request<ApiResponse<ComparisonData>>({
      url: `${API_PATH}/comparison`,
      method: "get",
      params,
    });
  },

  /** 配额不足预警 */
  checkAndAlert(tenant_id?: string) {
    return request<ApiResponse<{ alerted_count: number; alerted_items: any[] }>>({
      url: `${API_PATH}/check-and-alert`,
      method: "post",
      data: { tenant_id: tenant_id || "" },
    });
  },
};

export default DashboardAPI;

// ========== 类型定义 ==========

export interface DashboardSummary {
  total_calls: number;
  success_calls: number;
  failed_calls: number;
  blocked_calls: number;
  timeout_calls: number;
  avg_duration_ms: number;
  total_tokens: number;
  success_rate: number;
}

export interface DashboardTrendItem {
  date: string;
  total_count: number;
  success_count: number;
  failed_count: number;
  blocked_count: number;
}

export interface EndpointPieItem {
  endpoint_id: number;
  endpoint_name: string;
  total_count: number;
}

export interface RemainingItem {
  tenant_id: string;
  tenant_name: string;
  endpoint_id: number;
  endpoint_name: string;
  total_limit: number;
  used_total: number;
  remaining: number;
  is_low: boolean;
}

export interface ComparisonData {
  current: { total_calls: number; success_calls: number; failed_calls: number };
  previous: { total_calls: number; success_calls: number; failed_calls: number };
  change_rate: { total_calls: number; success_calls: number; failed_calls: number };
}
