import request from "@/utils/request";

const API_PATH = "/xinlan/production-batches";
// 拆合缸确认和生产链路生成会执行 CP-SAT、资源预占及候选刷新，
// 不应受普通查询接口 10 秒超时限制；后端仍保持同订单事务锁，避免重复生成。
const CHAIN_GENERATION_TIMEOUT_MS = 120_000;

export interface XinlanProductionBatch {
  id: number;
  tenant_id: string;
  tenant_name?: string | null;
  batch_no: string;
  production_order_id: number;
  production_order_no?: string | null;
  sales_order_no?: string | null;
  customer_name?: string | null;
  product_name?: string | null;
  route_id: number;
  quantity: number;
  quantity_unit?: string | null;
  status: string;
  material_shortage_qty: number;
  material_ready_at?: string | null;
  actual_started_at?: string | null;
  actual_finished_at?: string | null;
  updated_time?: string | null;
  version?: number | null;
}

export interface ProductionBatchQuery {
  status?: string;
  production_order_no?: string;
}

export interface ProductionBatchContext {
  production_stage?: string;
  production_order_no: string;
  production_order_id: number;
  production_order?: Record<string, unknown> | null;
  sales_order?: Record<string, unknown> | null;
  customer?: Record<string, unknown> | null;
  product?: Record<string, unknown> | null;
  order_detail?: Record<string, unknown> | null;
  process_card?: Record<string, unknown> | null;
  batches: XinlanProductionBatch[];
  split_proposals: Record<string, unknown>[];
  merge_proposals: Record<string, unknown>[];
  tail_batches: XinlanProductionBatch[];
  scheme_history?: Record<string, unknown>[];
  quantity_summary: Record<string, unknown>;
  history: Record<string, unknown>[];
}

export const XinlanProductionBatchAPI = {
  summaries(page = 1, page_size = 200) {
    return request<ApiResponse<{
      items: Record<string, unknown>[]; total: number; has_more: boolean;
    }>>({
      url: `${API_PATH}/order-summaries`,
      method: "get",
      params: { page, page_size },
    });
  },

  list(query: ProductionBatchQuery = {}) {
    return request<ApiResponse<XinlanProductionBatch[]>>({
      url: API_PATH,
      method: "get",
      params: query,
    });
  },

  detail(id: number) {
    return request<ApiResponse<XinlanProductionBatch>>({
      url: `${API_PATH}/${id}`,
      method: "get",
    });
  },

  confirm(id: number, reason?: string) {
    return request<ApiResponse<{ batch: XinlanProductionBatch; next_step: string }>>({
      url: `${API_PATH}/${id}/confirm`,
      method: "post",
      data: { reason },
    });
  },

  confirmForOrder(productionOrderNo: string, reason?: string) {
    return request<ApiResponse<Record<string, unknown>>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/confirm`,
      method: "post",
      data: { reason },
    });
  },

  context(productionOrderNo: string) {
    return request<ApiResponse<ProductionBatchContext>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/context`,
      method: "get",
    });
  },

  sync(source_system = "LOCAL_DATABASE") {
    return request<ApiResponse<Record<string, unknown>>>({
      url: `${API_PATH}/sync`,
      method: "post",
      data: { source_system },
    });
  },

  confirmSplitMerge(productionOrderNo: string, reason?: string) {
    return request<ApiResponse<ProductionBatchContext>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/confirm-split-merge`,
      method: "post",
      data: { reason },
    });
  },

  confirmAndGenerateScheduleChain(
    productionOrderNo: string,
    plan_name?: string,
    reason?: string,
    tail_option?: string,
    batch_capacity?: number,
    schedule_qty?: number,
    dye_workshop_code?: string,
    merge_proposal_id?: number,
  ) {
    return request<ApiResponse<Record<string, unknown>>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/confirm-and-generate-schedule-chain`,
      method: "post",
      timeout: CHAIN_GENERATION_TIMEOUT_MS,
      data: { plan_name, reason, tail_option, batch_capacity, schedule_qty, dye_workshop_code, merge_proposal_id },
    });
  },

  saveWeavingSpeed(workshop: string, beam_type: string, speed: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/weaving-speeds`,
      method: "put",
      data: { workshop, beam_type, speed },
    });
  },

  withdrawChain(productionOrderNo: string, planId: number, reason: string, batchIds: number[]) {
    return request<ApiResponse<ProductionBatchContext>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/withdraw-chain`,
      method: "post",
      data: { plan_id: planId, reason, batch_ids: batchIds },
    });
  },

  recalculateSplitMerge(productionOrderNo: string, reason?: string) {
    return request<ApiResponse<ProductionBatchContext>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/recalculate-split-merge`,
      method: "post",
      data: { reason },
    });
  },

  generateSplitMergeProposals(productionOrderNo: string, batchCapacity?: number) {
    return request<ApiResponse<ProductionBatchContext>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/generate-split-merge-proposals`,
      method: "post",
      // 页面设定的单批容量是合缸判定的权威口径；不传时后端回退到产品资源映射的参考值。
      data: batchCapacity ? { batch_capacity: batchCapacity } : {},
    });
  },

  generateScheduleChain(productionOrderNo: string, plan_name?: string, reason?: string) {
    return request<ApiResponse<Record<string, unknown>>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/generate-schedule-chain`,
      method: "post",
      timeout: CHAIN_GENERATION_TIMEOUT_MS,
      data: { plan_name, reason },
    });
  },
};
