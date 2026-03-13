import request from "@/utils/request";

const API_PATH = "/schedule";

// ==================== 仪表盘接口 ====================

export function getDashboardStats() {
  return request({
    url: `${API_PATH}/dashboard/stats`,
    method: "get",
  });
}

export function getDashboardAlerts() {
  return request({
    url: `${API_PATH}/dashboard/alerts`,
    method: "get",
  });
}

export function getEquipmentLoad() {
  return request({
    url: `${API_PATH}/dashboard/equipment-load`,
    method: "get",
  });
}

// ==================== 甘特图接口 ====================

export function getWorkshopTree() {
  return request({
    url: `${API_PATH}/gantt/workshop-tree`,
    method: "get",
  });
}

export function getGanttTasks(scenarioId?: number | null) {
  const params: Record<string, any> = {};
  if (scenarioId != null) {
    params.scenario_id = scenarioId;
  }
  return request({
    url: `${API_PATH}/gantt/tasks`,
    method: "get",
    params,
  });
}

export function checkTaskConflicts(scenarioId: number | null) {
  return request({
    url: `${API_PATH}/gantt/check-conflicts`,
    method: "post",
    data: { scenario_id: scenarioId },
  });
}

// ==================== 订单接口 ====================

export function getPendingOrders() {
  return request({
    url: `${API_PATH}/orders/pending`,
    method: "get",
  });
}

// ==================== 任务接口 ====================

export function adjustTask(data: {
  task_id: number;
  new_start: string;
  new_end: string;
  reason: string;
}) {
  return request({
    url: `${API_PATH}/tasks/adjust`,
    method: "post",
    data,
  });
}

export function moveTask(data: {
  task_id: number;
  new_equipment_code: string;
  reason: string;
}) {
  return request({
    url: `${API_PATH}/tasks/move`,
    method: "post",
    data,
  });
}

// ==================== 方案接口 ====================

export function getScenarios() {
  return request({
    url: `${API_PATH}/scenarios`,
    method: "get",
  });
}

export function createScenario(data: {
  name: string;
  description?: string;
  params?: any;
}) {
  return request({
    url: `${API_PATH}/scenarios`,
    method: "post",
    data,
  });
}

export function updateScenario(
  scenarioId: number,
  data: {
    name?: string;
    description?: string;
    is_current?: boolean;
    params?: any;
  }
) {
  return request({
    url: `${API_PATH}/scenarios/${scenarioId}`,
    method: "put",
    data,
  });
}

export function deleteScenario(scenarioId: number) {
  return request({
    url: `${API_PATH}/scenarios/${scenarioId}`,
    method: "delete",
  });
}

export function compareScenarios(scenarioIds: number[]) {
  return request({
    url: `${API_PATH}/scenarios/compare`,
    method: "post",
    data: scenarioIds,
  });
}

// ==================== 排程执行接口 ====================

export function executeAutoSchedule(orderIds: number[], params: any) {
  return request({
    url: `${API_PATH}/execute`,
    method: "post",
    data: {
      order_ids: orderIds,
      params,
    },
  });
}

// ==================== 紧急插单接口 ====================

export function analyzeRushOrderImpact(rushOrder: any) {
  return request({
    url: `${API_PATH}/rush/analyze`,
    method: "post",
    data: rushOrder,
  });
}

export function confirmRushOrder(rushOrder: any) {
  return request({
    url: `${API_PATH}/rush/confirm`,
    method: "post",
    data: rushOrder,
  });
}

// ==================== 物料接口 ====================

export function getMaterialAlerts() {
  return request({
    url: `${API_PATH}/material/alerts`,
    method: "get",
  });
}

export function getMaterialForecast() {
  return request({
    url: `${API_PATH}/material/forecast`,
    method: "get",
  });
}

// ==================== 历史接口 ====================

export function searchHistoryRecords(data: {
  product?: string;
  scale?: string;
  type?: string;
}) {
  return request({
    url: `${API_PATH}/history/search`,
    method: "post",
    data,
  });
}

// ==================== 审计日志接口 ====================

export function getAuditLogs(params?: { task_id?: number; limit?: number }) {
  return request({
    url: `${API_PATH}/audit/logs`,
    method: "get",
    params,
  });
}

// ==================== 故障接口 ====================

export function getActiveFaults() {
  return request({
    url: `${API_PATH}/faults/active`,
    method: "get",
  });
}

export function reportFault(data: {
  equipment_code: string;
  start_time: string;
  end_time?: string;
  reason?: string;
}) {
  return request({
    url: `${API_PATH}/faults/report`,
    method: "post",
    data,
  });
}

// ==================== 主数据接口 ====================

export function getMasterOrders() {
  return request({
    url: `${API_PATH}/master/orders`,
    method: "get",
  });
}

export function getMasterEquipments() {
  return request({
    url: `${API_PATH}/master/equipments`,
    method: "get",
  });
}

export function getMasterMaterials() {
  return request({
    url: `${API_PATH}/master/materials`,
    method: "get",
  });
}

// ==================== 配置接口 ====================

export function getConfigs() {
  return request({
    url: `${API_PATH}/configs`,
    method: "get",
  });
}

export function updateConfig(data: { key: string; value: string }) {
  return request({
    url: `${API_PATH}/configs/update`,
    method: "post",
    data,
  });
}
