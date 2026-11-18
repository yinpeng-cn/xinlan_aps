import request from "@/utils/request";

const API_PATH = "/xinlan/schedules";

export interface ScheduleGenerateResult {
  id: number;
  plan_no: string;
  status: string;
  solver_status?: string | null;
  generated_at?: string | null;
  summary?: Record<string, unknown>;
  tasks?: Array<{
    id: number;
    task_no?: string | null;
    machine_code?: string | null;
    beam_id?: number | null;
    beam_ids?: number[];
    beam_codes?: string[];
    beam_count?: number;
    beam_workshops?: Array<{
      beam_code?: string | null;
      workshop_id?: number | null;
      workshop_code?: string | null;
      workshop_name?: string | null;
      is_universal?: boolean;
    }>;
    beam_demand_qty?: number | null;
    [key: string]: unknown;
  }>;
}

export const XinlanScheduleAPI = {
  generate(production_order_no: string, plan_name = "正式排产 CP-SAT 计算") {
    return request<ApiResponse<ScheduleGenerateResult>>({ url: `${API_PATH}/generate`, method: "post", data: { production_order_no, plan_name } });
  },
  confirm(planId: number, reason = "前端结果确认") {
    return request<ApiResponse<ScheduleGenerateResult>>({ url: `${API_PATH}/plans/${planId}/confirm`, method: "post", data: { reason } });
  },
};
