import request from "@/utils/request";

const API_PATH = "/xinlan/production-batches";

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
  quantity_summary: Record<string, unknown>;
  history: Record<string, unknown>[];
}

export interface ProductionBatchDraftPayload {
  quantities: number[];
  capacity?: number;
  selected_option?: "split" | "merge" | "independent" | "pool" | "unplanned";
  selected_candidate_code?: string | null;
  reason?: string;
}

export const XinlanProductionBatchAPI = {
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

  saveSplitMergeDraft(productionOrderNo: string, data: ProductionBatchDraftPayload) {
    return request<ApiResponse<ProductionBatchContext>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/save-split-merge-draft`,
      method: "post",
      data,
    });
  },

  generateSplitMergeProposals(productionOrderNo: string) {
    return request<ApiResponse<ProductionBatchContext>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/generate-split-merge-proposals`,
      method: "post",
    });
  },

  generateScheduleChain(productionOrderNo: string, plan_name?: string, reason?: string) {
    return request<ApiResponse<Record<string, unknown>>>({
      url: `${API_PATH}/by-order/${encodeURIComponent(productionOrderNo)}/generate-schedule-chain`,
      method: "post",
      data: { plan_name, reason },
    });
  },
};
