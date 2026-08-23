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
};
