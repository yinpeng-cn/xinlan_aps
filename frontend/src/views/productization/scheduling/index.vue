<template>
  <div class="scheduling-page">
    <el-card shadow="never">
      <template #header>
        <el-tabs v-model="activeTab">
          <el-tab-pane label="工单池" name="orders" />
          <el-tab-pane label="排产计划" name="plan" />
          <el-tab-pane label="甘特图" name="gantt" />
          <el-tab-pane label="动态重排" name="reschedule" />
          <el-tab-pane label="规则" name="settings" />
        </el-tabs>
      </template>

      <!-- 工单池 -->
      <div v-if="activeTab === 'orders'">
        <el-table :data="workOrders" border stripe>
          <el-table-column prop="id" label="工单号" width="130">
            <template #default="{ row }"><el-tag size="small" effect="plain">{{ row.id }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="product" label="产品" width="140" />
          <el-table-column prop="qty" label="数量(kg)" width="110" />
          <el-table-column prop="deadline" label="交期" width="120" />
          <el-table-column prop="priority" label="优先级" width="100">
            <template #default="{ row }">
              <el-tag :type="row.priority === '紧急' ? 'danger' : row.priority === '高' ? 'warning' : 'info'" size="small">{{ row.priority }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <el-button size="small" type="primary" @click="startSchedule(row.id)">开始排产</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-button type="success" style="margin-top:12px" @click="batchScheduling">批量排产求解</el-button>
      </div>

      <!-- 排产计划 -->
      <div v-if="activeTab === 'plan'">
        <el-alert title="暂无已确认计划，请先从工单池生成排产方案。" type="info" show-icon style="margin-bottom:12px" />
        <el-button type="primary" @click="batchScheduling">生成排产计划</el-button>
      </div>

      <!-- 甘特图 -->
      <div v-if="activeTab === 'gantt'">
        <div class="gantt-placeholder">
          <el-icon :size="40" color="#ccc"><TrendCharts /></el-icon>
          <p>甘特图预览区域</p>
          <div class="gantt-bar"><div class="gantt-fill" style="width:45%">定型机A · 45%负荷</div></div>
          <div class="gantt-bar"><div class="gantt-fill info" style="width:62%">染色机B · 62%负荷</div></div>
          <el-button size="small" @click="ElMessage.info('甘特图详细视图待接入')">查看详细甘特图</el-button>
        </div>
      </div>

      <!-- 动态重排 -->
      <div v-if="activeTab === 'reschedule'">
        <el-card shadow="never">
          <template #header>⚙️ 动态重排策略</template>
          <el-checkbox v-model="rescheduleConfig.emergencyInsert" label="紧急插单自动重排" border />
          <el-checkbox v-model="rescheduleConfig.deviceFault" label="设备故障触发重排" border style="margin-left:12px" />
          <el-checkbox v-model="rescheduleConfig.materialShort" label="物料缺料重排" border style="margin-left:12px" />
          <div style="margin-top:16px">
            <el-button type="primary" @click="saveRescheduleConfig">保存重排策略</el-button>
          </div>
        </el-card>
      </div>

      <!-- 规则 -->
      <div v-if="activeTab === 'settings'" style="max-width:400px">
        <el-form label-width="100px">
          <el-form-item label="排产算法权重">
            <el-slider v-model="schedWeight" :min="0" :max="100" show-input />
          </el-form-item>
          <div class="weight-labels">
            <span>能效优先</span><span>均衡</span><span>交期优先</span>
          </div>
          <el-form-item style="margin-top:16px">
            <el-button type="primary" @click="ElMessage.success('排产规则定制包保存成功')">保存排产定制配置</el-button>
          </el-form-item>
        </el-form>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { TrendCharts } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";

defineOptions({ name: "SchedulingProduct" });

const activeTab = ref("orders");
const schedWeight = ref(50);
const rescheduleConfig = ref({ emergencyInsert: true, deviceFault: false, materialShort: false });

const workOrders = ref([
  { id: "WO-101", product: "涤纶面料", qty: 5000, deadline: "2025-03-20", priority: "高", status: "待排产" },
  { id: "WO-102", product: "棉布", qty: 3200, deadline: "2025-03-22", priority: "中", status: "待排产" },
  { id: "WO-103", product: "混纺", qty: 7800, deadline: "2025-03-18", priority: "紧急", status: "待排产" },
]);

function startSchedule(orderId: string) {
  ElMessage.info(`已为工单 ${orderId} 提交排产任务`);
}
function batchScheduling() {
  ElMessage.success("批量排产任务已提交，请查看异步任务中心");
}
function saveRescheduleConfig() {
  ElMessage.success("动态重排配置已保存");
}
</script>

<style scoped lang="scss">
.scheduling-page { padding: 8px 0; }
.gantt-placeholder { text-align: center; padding: 24px; p { font-weight: 600; margin: 12px 0; } }
.gantt-bar { height: 28px; border-radius: 10px; background: #e8eaed; margin: 0 auto 12px; max-width: 500px; overflow: hidden; }
.gantt-fill { height: 100%; border-radius: 10px; background: #1a73e8; color: #fff; font-size: 12px; display: flex; align-items: center; justify-content: center; &.info { background: #0dcaf0; } }
.weight-labels { display: flex; justify-content: space-between; font-size: 12px; color: #999; margin-top: -8px; }
</style>
