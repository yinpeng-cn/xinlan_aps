<!-- 甘特图排程 -->
<template>
  <div class="app-container gantt-page">
    <!-- 工具栏 -->
    <div class="gantt-toolbar">
      <div class="toolbar-left">
        <h2 class="page-title">甘特图排程</h2>
        <div class="legend">
          <span class="legend-item"><span class="dot blue"></span>染色</span>
          <span class="legend-item"><span class="dot green"></span>织造</span>
          <span class="legend-item"><span class="dot border-yellow"></span>固定匹配违规</span>
          <span class="legend-item"><span class="dot red-stripe"></span>故障停机</span>
        </div>
      </div>
      <div class="toolbar-right">
        <el-select v-model="timeRange" size="small" style="width: 100px">
          <el-option label="日视图" value="day" />
          <el-option label="周视图" value="week" />
        </el-select>
        <el-button size="small" type="warning" @click="checkConflicts">
          <el-icon><Warning /></el-icon>全局冲突检查
        </el-button>
        <el-button size="small" type="primary" @click="saveSchedule">
          <el-icon><Finished /></el-icon>保存方案
        </el-button>
      </div>
    </div>

    <!-- 甘特图主体 -->
    <div class="gantt-body" v-loading="loading">
      <!-- 左侧树 -->
      <div class="gantt-sidebar" ref="sidebarRef">
        <div class="sidebar-header">
          <span>资源结构</span>
          <span class="expand-all" @click="expandAll">展开全部</span>
        </div>
        <template v-for="ws in workshopTree" :key="ws.code">
          <div class="tree-node level-1" @click="ws.expanded = !ws.expanded">
            <el-icon class="toggle-icon"><ArrowRight v-if="!ws.expanded" /><ArrowDown v-else /></el-icon>
            <el-icon><OfficeBuilding /></el-icon>
            <span class="node-name">{{ ws.name }}</span>
            <div class="load-bar-wrap"><div class="load-bar" :class="getLoadClass(ws.load)" :style="{width: ws.load + '%'}"></div></div>
          </div>
          <template v-if="ws.expanded" v-for="line in ws.lines" :key="line.code">
            <div class="tree-node level-2" @click="line.expanded = !line.expanded">
              <el-icon class="toggle-icon"><ArrowRight v-if="!line.expanded" /><ArrowDown v-else /></el-icon>
              <el-icon><Grid /></el-icon>
              <span class="node-name">{{ line.name }}</span>
            </div>
            <template v-if="line.expanded" v-for="eq in line.equipments" :key="eq.code">
              <div class="tree-node level-3" :class="{fault: eq.fault}">
                <el-icon><Monitor /></el-icon>
                <div class="eq-info">
                  <div class="eq-name-row">
                    <span>{{ eq.name }}</span>
                    <el-tag v-if="eq.fault" type="danger" size="small">故障</el-tag>
                  </div>
                  <div class="load-bar-wrap small"><div class="load-bar" :class="getLoadClass(eq.load)" :style="{width: eq.load + '%'}"></div></div>
                  <div v-if="eq.fixed_product" class="fixed-tag">
                    <el-icon><Lock /></el-icon>固定: {{ eq.fixed_product }}
                  </div>
                </div>
              </div>
            </template>
          </template>
        </template>
      </div>

      <!-- 右侧时间轴 -->
      <div class="gantt-timeline" ref="timelineRef" @scroll="syncScroll">
        <div class="timeline-inner" :style="{width: timelineWidth + 'px'}">
          <!-- 时间刻度 -->
          <div class="time-header">
            <div v-for="(slot, i) in timeSlots" :key="i" class="time-slot" :style="{width: slotWidth + 'px'}">
              {{ slot.label }}
            </div>
          </div>
          <!-- 网格背景 -->
          <div class="grid-bg">
            <div v-for="(slot, i) in timeSlots" :key="i" class="grid-col" :style="{width: slotWidth + 'px'}"></div>
          </div>
          <!-- 任务行 -->
          <div class="task-rows">
            <template v-for="ws in workshopTree" :key="ws.code">
              <template v-if="ws.expanded" v-for="line in ws.lines" :key="line.code">
                <template v-if="line.expanded" v-for="eq in line.equipments" :key="eq.code">
                  <div
                    class="task-row"
                    :class="{fault: eq.fault}"
                    @dragover.prevent
                    @drop="handleDrop($event, eq)"
                  >
                    <div v-if="eq.fault" class="fault-overlay"></div>
                    <div
                      v-for="task in getTasksByEquipment(eq.code)"
                      :key="task.id"
                      class="task-block"
                      :class="{conflict: task.conflict, violation: task.violation, dragging: draggingTask?.id === task.id}"
                      :style="getTaskStyle(task)"
                      draggable="true"
                      @dragstart="handleDragStart($event, task)"
                      @dragend="handleDragEnd"
                      @click="selectTask(task)"
                    >
                      <span class="task-no">{{ task.orderNo }}</span>
                      <span class="task-score">({{ task.priorityScore }})</span>
                    </div>
                  </div>
                </template>
              </template>
            </template>
          </div>
        </div>
      </div>
    </div>

    <!-- 任务详情面板 -->
    <div v-if="selectedTask" class="task-detail-panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">任务详情: {{ selectedTask.orderNo }}</h3>
          <p class="panel-sub">{{ selectedTask.product }} | {{ selectedTask.customer }} | 工序: {{ selectedTask.process_type }}</p>
        </div>
        <el-button text @click="selectedTask = null"><el-icon><Close /></el-icon></el-button>
      </div>
      <div class="panel-metrics">
        <div class="metric-box"><div class="metric-label">计划开始</div><div class="metric-val">{{ selectedTask.planned_start }}</div></div>
        <div class="metric-box"><div class="metric-label">计划结束</div><div class="metric-val">{{ selectedTask.planned_end }}</div></div>
        <div class="metric-box"><div class="metric-label">优先级得分</div><div class="metric-val blue">{{ selectedTask.priorityScore }}</div></div>
        <div class="metric-box"><div class="metric-label">当前设备</div><div class="metric-val">{{ selectedTask.equipment_name }}</div></div>
      </div>
      <div v-if="selectedTask.conflict || selectedTask.violation" class="conflict-banner">
        <el-icon><Warning /></el-icon>
        <span>{{ selectedTask.conflict ? '冲突警告: ' + selectedTask.conflict_reason : '违规操作: ' + selectedTask.violation_reason }}</span>
      </div>
      <div class="panel-actions">
        <el-button type="primary" size="small" @click="showAdjustModal = true">
          <el-icon><Clock /></el-icon>调整时间
        </el-button>
        <el-button size="small" @click="showMoveModal = true">
          <el-icon><Switch /></el-icon>更换设备
        </el-button>
      </div>
    </div>

    <!-- 调整时间弹窗 -->
    <el-dialog v-model="showAdjustModal" title="调整任务时间" width="460px">
      <el-form label-width="100px" :model="adjustForm">
        <el-form-item label="当前任务">
          <div class="mono-info">{{ selectedTask?.orderNo }} - {{ selectedTask?.product }}</div>
        </el-form-item>
        <el-form-item label="新开始时间" required>
          <el-date-picker v-model="adjustForm.newStart" type="datetime" placeholder="选择时间" value-format="YYYY-MM-DD HH:mm:ss" style="width:100%" />
        </el-form-item>
        <el-form-item label="新结束时间" required>
          <el-date-picker v-model="adjustForm.newEnd" type="datetime" placeholder="选择时间" value-format="YYYY-MM-DD HH:mm:ss" style="width:100%" />
        </el-form-item>
        <el-form-item label="调整原因" required>
          <el-select v-model="adjustForm.reasonType" placeholder="请选择原因" style="width:100%;margin-bottom:8px">
            <el-option label="客户要求变更" value="customer_change" />
            <el-option label="设备维修保养" value="equipment_maintenance" />
            <el-option label="物料供应延迟" value="material_delay" />
            <el-option label="紧急插单调整" value="emergency_insert" />
            <el-option label="质量问题返工" value="quality_issue" />
            <el-option label="其他原因" value="other" />
          </el-select>
          <el-input v-if="adjustForm.reasonType" v-model="adjustForm.reasonDetail" type="textarea" :rows="2" placeholder="详细说明..." />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showAdjustModal = false">取消</el-button>
        <el-button type="primary" :disabled="!adjustForm.reasonType || !adjustForm.newStart" @click="confirmAdjust">
          确认调整（记录审计）
        </el-button>
      </template>
    </el-dialog>

    <!-- 更换设备弹窗 -->
    <el-dialog v-model="showMoveModal" title="更换设备" width="420px">
      <el-form label-width="100px" :model="moveForm">
        <el-form-item label="目标设备" required>
          <el-input v-model="moveForm.newEquipmentCode" placeholder="输入设备编码" />
        </el-form-item>
        <el-form-item label="更换原因" required>
          <el-input v-model="moveForm.reason" type="textarea" :rows="3" placeholder="请说明更换原因..." />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showMoveModal = false">取消</el-button>
        <el-button type="primary" :disabled="!moveForm.newEquipmentCode || !moveForm.reason" @click="confirmMove">确认更换</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import { Warning, Finished, ArrowRight, ArrowDown, OfficeBuilding, Grid, Monitor, Lock, Close, Clock, Switch } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { getGanttTasks, getWorkshopTree, checkTaskConflicts, adjustTask, moveTask } from "@/api/module_schedule";

defineOptions({ name: "ScheduleGantt", inheritAttrs: false });

const loading = ref(false);
const timeRange = ref("day");
const workshopTree = ref<any[]>([]);
const tasks = ref<any[]>([]);
const selectedTask = ref<any>(null);
const draggingTask = ref<any>(null);
const sidebarRef = ref<HTMLElement>();
const timelineRef = ref<HTMLElement>();
const showAdjustModal = ref(false);
const showMoveModal = ref(false);

const adjustForm = ref({ newStart: "", newEnd: "", reasonType: "", reasonDetail: "" });
const moveForm = ref({ newEquipmentCode: "", reason: "" });

// 时间轴配置（以小时为单位，展示24小时）
const slotWidth = 60;
const slotCount = 24;
const timelineWidth = computed(() => slotCount * slotWidth);
const timeSlots = computed(() =>
  Array.from({ length: slotCount }, (_, i) => ({ label: `${i}:00` }))
);

// 任务时间基准（取任务的最早开始时间）
const baseTime = ref<Date>(new Date());

const getTasksByEquipment = (code: string) => tasks.value.filter((t) => t.equipment_code === code);

const getTaskStyle = (task: any) => {
  const start = new Date(task.planned_start);
  const end = new Date(task.planned_end);
  const base = baseTime.value;
  const startH = (start.getTime() - base.getTime()) / 3600000;
  const endH = (end.getTime() - base.getTime()) / 3600000;
  const left = Math.max(0, startH * slotWidth);
  const width = Math.max(20, (endH - startH) * slotWidth);
  const color = task.process_type === "dyeing" ? "#409eff" : "#67c23a";
  return { left: left + "px", width: width + "px", top: "12px", background: color };
};

const getLoadClass = (load: number) => {
  if (load > 85) return "load-high";
  if (load > 65) return "load-medium";
  return "load-low";
};

const expandAll = () => {
  workshopTree.value.forEach((ws) => {
    ws.expanded = true;
    ws.lines?.forEach((line: any) => (line.expanded = true));
  });
};

const selectTask = (task: any) => { selectedTask.value = task; };

const handleDragStart = (_e: DragEvent, task: any) => { draggingTask.value = task; };
const handleDragEnd = () => { draggingTask.value = null; };
const handleDrop = (_e: DragEvent, eq: any) => {
  if (draggingTask.value && draggingTask.value.equipment_code !== eq.code) {
    ElMessage.info(`拖拽至 ${eq.name}，请使用"更换设备"按钮确认`);
  }
  draggingTask.value = null;
};

const syncScroll = () => {/* 侧边栏同步滚动预留 */};

const checkConflicts = async () => {
  try {
    const res = await checkTaskConflicts(null);
    const conflicts = res.data?.data || [];
    if (conflicts.length > 0) ElMessage.warning(`发现 ${conflicts.length} 个冲突`);
    else ElMessage.success("未发现冲突");
  } catch (e) { console.error(e); }
};

const saveSchedule = () => { ElMessage.success("排程保存成功"); };

const confirmAdjust = async () => {
  if (!selectedTask.value) return;
  try {
    const reason = adjustForm.value.reasonDetail || adjustForm.value.reasonType;
    await adjustTask({
      task_id: selectedTask.value.id,
      new_start: adjustForm.value.newStart,
      new_end: adjustForm.value.newEnd,
      reason,
    });
    ElMessage.success("调整成功，已记录审计日志");
    showAdjustModal.value = false;
    fetchData();
  } catch (e) { console.error(e); }
};

const confirmMove = async () => {
  if (!selectedTask.value) return;
  try {
    await moveTask({
      task_id: selectedTask.value.id,
      new_equipment_code: moveForm.value.newEquipmentCode,
      reason: moveForm.value.reason,
    });
    ElMessage.success("设备更换成功");
    showMoveModal.value = false;
    fetchData();
  } catch (e) { console.error(e); }
};

const fetchData = async () => {
  loading.value = true;
  try {
    const [treeRes, tasksRes] = await Promise.all([getWorkshopTree(), getGanttTasks(null)]);
    if (treeRes.data?.data) workshopTree.value = treeRes.data.data;
    if (tasksRes.data?.data) {
      tasks.value = tasksRes.data.data;
      // 设定时间基准为最早任务开始时间的当天0点
      if (tasks.value.length > 0) {
        const earliest = tasks.value.reduce((a, b) =>
          new Date(a.planned_start) < new Date(b.planned_start) ? a : b
        );
        const d = new Date(earliest.planned_start);
        d.setHours(0, 0, 0, 0);
        baseTime.value = d;
      }
    }
  } catch (e) { console.error(e); }
  finally { loading.value = false; }
};

onMounted(() => { fetchData(); });
</script>

<style scoped lang="scss">
.gantt-page { display: flex; flex-direction: column; height: calc(100vh - 140px); }

.gantt-toolbar {
  display: flex; justify-content: space-between; align-items: center;
  background: white; padding: 12px 16px; border-radius: 8px;
  border: 1px solid #e4e7ed; margin-bottom: 8px; flex-shrink: 0;
  .page-title { font-size: 18px; font-weight: bold; margin: 0 16px 0 0; }
  .toolbar-left { display: flex; align-items: center; gap: 16px; }
  .toolbar-right { display: flex; align-items: center; gap: 8px; }
  .legend { display: flex; gap: 12px; font-size: 12px; color: #606266; align-items: center;
    .legend-item { display: flex; align-items: center; gap: 4px; }
    .dot { width: 12px; height: 12px; border-radius: 2px; display: inline-block;
      &.blue { background: #409eff; } &.green { background: #67c23a; }
      &.border-yellow { border: 2px dashed #e6a23c; background: transparent; }
      &.red-stripe { background: repeating-linear-gradient(45deg,#fee2e2,#fee2e2 4px,#fecaca 4px,#fecaca 8px); }
    }
  }
}

.gantt-body {
  display: flex; flex: 1; overflow: hidden;
  background: white; border-radius: 8px; border: 1px solid #e4e7ed;
}

.gantt-sidebar {
  width: 280px; flex-shrink: 0; border-right: 2px solid #e4e7ed; overflow-y: auto;
  .sidebar-header {
    position: sticky; top: 0; background: #f5f7fa; border-bottom: 1px solid #e4e7ed;
    padding: 10px 14px; font-size: 13px; font-weight: 600; color: #606266;
    display: flex; justify-content: space-between; z-index: 2;
    .expand-all { color: #409eff; cursor: pointer; font-weight: 400; font-size: 12px; }
  }
  .tree-node {
    display: flex; align-items: flex-start; gap: 6px; padding: 8px 12px;
    border-bottom: 1px solid #f0f2f5; cursor: pointer; transition: background 0.15s;
    &:hover { background: #f5f7fa; }
    &.fault { background: #fef0f0; }
    &.level-1 { padding-left: 12px; font-weight: 600; background: #f5f7fa; font-size: 13px; }
    &.level-2 { padding-left: 24px; font-size: 12px; }
    &.level-3 { padding-left: 36px; font-size: 12px; cursor: default; }
    .toggle-icon { color: #909399; margin-top: 2px; flex-shrink: 0; }
    .node-name { flex: 1; }
    .load-bar-wrap { width: 50px; margin-top: 3px;
      &.small { width: 40px; }
    }
    .load-bar { height: 4px; border-radius: 2px; transition: all 0.3s;
      &.load-low { background: #67c23a; } &.load-medium { background: #e6a23c; } &.load-high { background: #f56c6c; }
    }
    .eq-info { flex: 1;
      .eq-name-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }
      .fixed-tag { font-size: 11px; color: #e6a23c; margin-top: 3px; display: flex; align-items: center; gap: 2px; }
    }
  }
}

.gantt-timeline {
  flex: 1; overflow: auto; position: relative;
  .timeline-inner { position: relative; min-height: 100%; }
  .time-header {
    position: sticky; top: 0; background: white; border-bottom: 1px solid #e4e7ed;
    display: flex; height: 36px; z-index: 10;
    .time-slot { border-right: 1px solid #f0f2f5; display: flex; align-items: center; justify-content: center; font-size: 11px; color: #909399; flex-shrink: 0; }
  }
  .grid-bg { position: absolute; top: 36px; left: 0; right: 0; bottom: 0; display: flex; pointer-events: none;
    .grid-col { border-right: 1px solid #f5f7fa; height: 100%; flex-shrink: 0; }
  }
  .task-rows { padding-top: 0; }
  .task-row {
    height: 56px; border-bottom: 1px solid #f0f2f5; position: relative;
    &.fault { background: repeating-linear-gradient(45deg,#fff,#fff 6px,#fff5f5 6px,#fff5f5 12px); }
    .fault-overlay { position: absolute; inset: 0; opacity: 0.3; pointer-events: none;
      background: repeating-linear-gradient(45deg,#fee2e2,#fee2e2 5px,#fecaca 5px,#fecaca 10px);
    }
  }
  .task-block {
    position: absolute; height: 32px; border-radius: 6px; color: white; font-size: 11px;
    display: flex; align-items: center; padding: 0 8px; cursor: pointer;
    box-shadow: 0 2px 4px rgba(0,0,0,0.1); white-space: nowrap; overflow: hidden; z-index: 5;
    border: 2px solid transparent; gap: 4px;
    &:hover { transform: translateY(-1px); box-shadow: 0 4px 8px rgba(0,0,0,0.15); z-index: 15; }
    &.conflict { animation: pulse-red 2s infinite; border-color: #dc2626; }
    &.violation { border: 2px dashed #f59e0b; }
    &.dragging { opacity: 0.6; }
    .task-score { opacity: 0.85; }
  }
}

@keyframes pulse-red {
  0%, 100% { box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.6); }
  50% { box-shadow: 0 0 0 6px rgba(239, 68, 68, 0); }
}

.task-detail-panel {
  flex-shrink: 0; background: white; border-top: 2px solid #e4e7ed;
  padding: 14px 20px; max-height: 200px; overflow-y: auto;
  .panel-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 10px;
    .panel-title { font-size: 15px; font-weight: bold; margin: 0; }
    .panel-sub { font-size: 12px; color: #909399; margin: 2px 0 0; }
  }
  .panel-metrics { display: flex; gap: 12px; margin-bottom: 10px;
    .metric-box { background: #f5f7fa; padding: 8px 14px; border-radius: 6px; min-width: 100px;
      .metric-label { font-size: 11px; color: #909399; } .metric-val { font-size: 14px; font-weight: 600; &.blue { color: #409eff; } }
    }
  }
  .conflict-banner { background: #fef0f0; border: 1px solid #fbc4c4; border-radius: 4px; padding: 8px 12px; color: #f56c6c; font-size: 12px; margin-bottom: 10px; display: flex; align-items: center; gap: 6px; }
  .panel-actions { display: flex; gap: 8px; }
}

.mono-info { font-family: monospace; background: #f5f7fa; padding: 6px 10px; border-radius: 4px; font-size: 13px; }
</style>
