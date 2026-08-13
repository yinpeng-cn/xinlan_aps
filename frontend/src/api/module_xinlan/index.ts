import request from "@/utils/request";

const API_PATH = "/xinlan";

export interface XinlanPlanAuditQuery {
  page_no?: number;
  page_size?: number;
  change_type?: string;
  task_no?: string;
  operator_name?: string;
  occurred_from?: string;
  occurred_to?: string;
}

export function getXinlanOverview() {
  return request({
    url: `${API_PATH}/dashboard/overview`,
    method: "get",
  });
}

export function getXinlanDiagnostics() {
  return request({
    url: `${API_PATH}/schedule-input/diagnostics`,
    method: "get",
  });
}

export function getXinlanActiveAlgorithmConfig() {
  return request({ url: `${API_PATH}/algorithm-config/active`, method: "get" });
}

export function saveXinlanAlgorithmConfig(data: Record<string, any>) {
  return request({ url: `${API_PATH}/algorithm-config/versions`, method: "post", data });
}

export function getXinlanScheduleInputPreview(sampleSize = 8) {
  return request({
    url: `${API_PATH}/schedule-input/preview`,
    method: "get",
    params: { sample_size: sampleSize },
  });
}

export function updateXinlanSourceData(
  domain: "production_batches" | "machines" | "resource_calendars",
  recordId: number,
  data: Record<string, any>,
  tenantId = "mock_tenant"
) {
  return request({
    url: `${API_PATH}/source-data/${domain}/${recordId}`,
    method: "patch",
    params: { tenant_id: tenantId },
    data,
  });
}

export function getXinlanSuggestionPreview(tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-suggestions/preview`,
    method: "get",
    params: { tenant_id: tenantId },
  });
}

export function generateXinlanSchedulePlan(tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans/generate`,
    method: "post",
    params: { tenant_id: tenantId },
  });
}

export function getXinlanSchedulePlans(tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans`,
    method: "get",
    params: { tenant_id: tenantId },
  });
}

export function getXinlanSchedulePlan(planId: number, tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}`,
    method: "get",
    params: { tenant_id: tenantId },
  });
}

export function exportXinlanSchedulePlan(planId: number, tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/export`,
    method: "get",
    params: { tenant_id: tenantId },
    responseType: "blob",
  });
}

export function getXinlanSchedulePlanComparison(planId: number, tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/comparison`,
    method: "get",
    params: { tenant_id: tenantId },
  });
}

export function getXinlanSchedulePlanAudit(
  planId: number,
  query: XinlanPlanAuditQuery = {},
  tenantId = "mock_tenant"
) {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/audit`,
    method: "get",
    params: { tenant_id: tenantId, ...query },
  });
}

export function exportXinlanSchedulePlanAudit(
  planId: number,
  query: XinlanPlanAuditQuery = {},
  tenantId = "mock_tenant"
) {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/audit/export`,
    method: "get",
    params: { tenant_id: tenantId, ...query },
    responseType: "blob",
  });
}

export function confirmXinlanSchedulePlan(planId: number, tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/confirm`,
    method: "post",
    params: { tenant_id: tenantId },
  });
}

export function cancelXinlanSchedulePlan(planId: number, reason: string, tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/cancel`,
    method: "post",
    params: { tenant_id: tenantId },
    data: { reason },
  });
}

export function activateXinlanSchedulePlan(planId: number, reason: string, tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/activate`,
    method: "post",
    params: { tenant_id: tenantId },
    data: { reason },
  });
}

export function setXinlanScheduleTaskLock(
  planId: number,
  taskId: number,
  locked: boolean,
  tenantId = "mock_tenant"
) {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/tasks/${taskId}/${locked ? "lock" : "unlock"}`,
    method: "post",
    params: { tenant_id: tenantId },
  });
}

export function getXinlanScheduleTaskAdjustmentOptions(
  planId: number,
  taskId: number,
  tenantId = "mock_tenant"
) {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/tasks/${taskId}/adjustment-options`,
    method: "get",
    params: { tenant_id: tenantId },
  });
}

export function adjustXinlanScheduleTask(
  planId: number,
  taskId: number,
  payload: { resource_id: number; planned_start: string; reason: string },
  tenantId = "mock_tenant"
) {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/tasks/${taskId}/adjust`,
    method: "post",
    params: { tenant_id: tenantId },
    data: payload,
  });
}

export function recordXinlanScheduleTaskExecution(
  planId: number,
  taskId: number,
  action: "start" | "pause" | "complete",
  goodQty?: number,
  tenantId = "mock_tenant"
) {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/tasks/${taskId}/execution/${action}`,
    method: "post",
    params: { tenant_id: tenantId },
    data: { good_qty: goodQty },
  });
}

export function getXinlanSchedulePlanImpactAnalysis(planId: number, tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/impact-analysis`,
    method: "get",
    params: { tenant_id: tenantId },
  });
}

export function replanXinlanSchedulePlan(planId: number, tenantId = "mock_tenant") {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/replan`,
    method: "post",
    params: { tenant_id: tenantId },
  });
}

export function registerXinlanScheduleException(
  planId: number,
  taskId: number,
  payload: {
    exception_type: "equipment_fault" | "material_shortage" | "delivery_risk";
    reason: string;
    occurred_at?: string;
    expected_recover_at?: string;
    severity?: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
    shortage_qty?: number;
    due_at?: string;
  },
  tenantId = "mock_tenant"
) {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/tasks/${taskId}/exceptions`,
    method: "post",
    params: { tenant_id: tenantId },
    data: payload,
  });
}

export function resolveXinlanScheduleException(
  planId: number,
  taskId: number,
  payload: {
    exception_type: "equipment_fault" | "material_shortage" | "delivery_risk";
    exception_id?: number;
    due_at?: string;
  },
  tenantId = "mock_tenant"
) {
  return request({
    url: `${API_PATH}/schedule-plans/${planId}/tasks/${taskId}/exceptions/resolve`,
    method: "post",
    params: { tenant_id: tenantId },
    data: payload,
  });
}
