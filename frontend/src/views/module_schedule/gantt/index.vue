<template>
  <div class="app-container gantt-page">
    <!-- 工具栏 -->
    <div class="gantt-toolbar">
      <div class="toolbar-left">
        <div class="page-title-wrap">
          <span class="page-icon">📅</span>
          <h2 class="page-title">甘特图排程</h2>
        </div>
        <div class="divider-v"></div>
        <div class="legend">
          <span class="legend-item">
            <span class="legend-dot dyeing-dot"></span>
            <span>染色工序</span>
          </span>
          <span class="legend-item">
            <span class="legend-dot weaving-dot"></span>
            <span>织造工序</span>
          </span>
          <span class="legend-item">
            <span class="legend-dot conflict-dot"></span>
            <span>冲突任务</span>
          </span>
          <span class="legend-item">
            <span class="legend-dot fault-dot"></span>
            <span>故障停机</span>
          </span>
        </div>
      </div>
      <div class="toolbar-right">
        <el-select v-model="timeRange" size="small" style="width: 110px" placeholder="视图">
          <el-option label="📆 日视图" value="day" />
          <el-option label="📅 周视图" value="week" />
        </el-select>
        <el-button size="small" type="warning" plain @click="checkConflicts">
          <el-icon><Warning /></el-icon>冲突检查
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
          <div class="sidebar-header-left">
            <el-icon class="sidebar-icon"><OfficeBuilding /></el-icon>
            <span>资源结构</span>
          </div>
          <span class="expand-all" @click="expandAll">展开全部</span>
        </div>

        <template v-for="ws in workshopTree" :key="ws.code">
          <!-- 车间行 -->
          <div class="tree-node level-1" @click="ws.expanded = !ws.expanded">
            <el-icon class="toggle-icon"><ArrowDown v-if="ws.expanded" /><ArrowRight v-else /></el-icon>
            <el-icon class="node-icon ws-icon"><OfficeBuilding /></el-icon>
            <span class="node-name">{{ ws.name }}</span>
            <div class="load-pill" :class="getLoadClass(ws.load)">
              {{ ws.load }}%
            </div>
          </div>

          <template v-if="ws.expanded" v-for="line in ws.lines" :key="line.code">
            <!-- 产线行 -->
            <div class="tree-node level-2" @click="line.expanded = !line.expanded">
              <el-icon class="toggle-icon"><ArrowDown v-if="line.expanded" /><ArrowRight v-else /></el-icon>
              <el-icon class="node-icon line-icon"><Grid /></el-icon>
              <span class="node-name">{{ line.name }}</span>
            </div>

            <template v-if="line.expanded" v-for="eq in line.equipments" :key="eq.code">
              <!-- 设备行 -->
              <div class="tree-node level-3" :class="{fault: eq.fault}">
                <div class="eq-left">
                  <el-icon class="node-icon eq-icon" :class="{fault: eq.fault}"><Monitor /></el-icon>
                  <div class="eq-info">
                    <div class="eq-name-row">
                      <span class="eq-name">{{ eq.name }}</span>
                      <el-tag v-if="eq.fault" type="danger" size="small" effect="dark" class="fault-tag">故障</el-tag>
                    </div>
                    <div v-if="eq.fixed_product" class="fixed-tag">
                      <el-icon><Lock /></el-icon>{{ eq.fixed_product }}
                    </div>
                  </div>
                </div>
                <div class="eq-load">
                  <div class="load-track">
                    <div class="load-fill" :class="getLoadClass(eq.load)" :style="{width: eq.load + '%'}"></div>
                  </div>
                  <span class="load-num" :class="getLoadClass(eq.load)">{{ eq.load }}%</span>
                </div>
              </div>
            </template>
          </template>
        </template>

        <!-- 空状态 -->
        <div v-if="workshopTree.length === 0 && !loading" class="sidebar-empty">
          <el-icon style="font-size:32px;color:#cbd5e1"><OfficeBuilding /></el-icon>
          <p>暂无资源数据</p>
        </div>
      </div>

      <!-- 右侧时间轴 -->
      <div class="gantt-timeline" ref="timelineRef" @scroll="syncScroll">
        <div class="timeline-inner" :style="{width: timelineWidth + 'px'}">
          <!-- 时间刻度头 -->
          <div class="time-header">
            <div
              v-for="(slot, i) in timeSlots"
              :key="i"
              class="time-slot"
              :class="{
                odd: i % 2 === 1,
                'day-start': timeRange === 'week' && i % 6 === 0
              }"
              :style="{width: slotWidth + 'px'}"
            >
              <span class="time-label">{{ slot.label }}</span>
            </div>
          </div>
          <!-- 背景网格 -->
          <div class="grid-bg">
            <div
              v-for="(slot, i) in timeSlots"
              :key="i"
              class="grid-col"
              :class="{
                odd: i % 2 === 1,
                'day-start': timeRange === 'week' && i % 6 === 0
              }"
              :style="{width: slotWidth + 'px'}"
            ></div>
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
                    <!-- 无任务空状态 -->
                    <div v-if="getTasksByEquipment(eq.code).length === 0" class="empty-row-hint">暂无排程</div>
                    <div
                      v-for="task in getTasksByEquipment(eq.code)"
                      :key="task.id"
                      class="task-block"
                      :class="{
                        conflict: task.conflict,
                        violation: task.violation,
                        dragging: draggingTask?.id === task.id,
                        dyeing: task.process_type === 'dyeing',
                        weaving: task.process_type === 'weaving',
                        selected: selectedTask?.id === task.id
                      }"
                      :style="getTaskStyle(task)"
                      draggable="true"
                      @dragstart="handleDragStart($event, task)"
                      @dragend="handleDragEnd"
                      @click="selectTask(task)"
                    >
                      <span class="task-type-icon">{{ task.process_type === 'dyeing' ? '🎨' : '🧵' }}</span>
                      <span class="task-no">{{ task.orderNo }}</span>
                      <span class="task-score">{{ task.priorityScore }}</span>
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
    <transition name="slide-up">
      <div v-if="selectedTask" class="task-detail-panel">
        <div class="panel-header">
          <div class="panel-title-wrap">
            <span class="panel-type-badge" :class="selectedTask.process_type">
              {{ selectedTask.process_type === 'dyeing' ? '🎨 染色' : '🧵 织造' }}
            </span>
            <h3 class="panel-title">{{ selectedTask.orderNo }}</h3>
            <span class="panel-sub">{{ selectedTask.product }}</span>
            <span class="panel-sep">·</span>
            <span class="panel-sub">{{ selectedTask.customer }}</span>
          </div>
          <el-button text circle @click="selectedTask = null"><el-icon><Close /></el-icon></el-button>
        </div>
        <div class="panel-body">
          <div class="panel-metrics">
            <div class="metric-item">
              <span class="metric-label">计划开始</span>
              <span class="metric-val">{{ selectedTask.planned_start }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">计划结束</span>
              <span class="metric-val">{{ selectedTask.planned_end }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">优先级</span>
              <span class="metric-val score">{{ selectedTask.priorityScore }}</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">当前设备</span>
              <span class="metric-val">{{ selectedTask.equipment_name || '-' }}</span>
            </div>
          </div>
          <div v-if="selectedTask.conflict || selectedTask.violation" class="conflict-banner">
            <el-icon><WarningFilled /></el-icon>
            <span>{{ selectedTask.conflict ? '冲突: ' + selectedTask.conflict_reason : '违规: ' + selectedTask.violation_reason }}</span>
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
      </div>
    </transition>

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
import { ref, computed, watch, onMounted, onActivated } from "vue";
import {
  Warning, Finished, ArrowRight, ArrowDown, OfficeBuilding, Grid, Monitor, Lock, Close, Clock, Switch,
  Document, TrendCharts, WarningFilled
} from "@element-plus/icons-vue";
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

// 时间轴配置
// 日视图：每格1小时，共24格；周视图：每格4小时，共7*6=42格
const slotWidth = 54; // 每格像素宽度

const slotConfig = computed(() => {
  if (timeRange.value === "week") {
    // 周视图：7天 × 6格/天（每格4小时）= 42格，每格标注日期+时段
    const slots: { label: string }[] = [];
    const base = baseTime.value;
    for (let d = 0; d < 7; d++) {
      for (let h = 0; h < 24; h += 4) {
        const day = new Date(base);
        day.setDate(base.getDate() + d);
        const mm = String(day.getMonth() + 1).padStart(2, "0");
        const dd = String(day.getDate()).padStart(2, "0");
        slots.push({ label: h === 0 ? `${mm}/${dd}` : `${h}:00` });
      }
    }
    return { slots, hoursPerSlot: 4 };
  } else {
    // 日视图：24格，每格1小时
    return {
      slots: Array.from({ length: 24 }, (_, i) => ({ label: `${i}:00` })),
      hoursPerSlot: 1,
    };
  }
});

const timeSlots = computed(() => slotConfig.value.slots);
const slotCount = computed(() => timeSlots.value.length);
const timelineWidth = computed(() => slotCount.value * slotWidth);

// 切换视图时重置滚动
watch(timeRange, () => {
  if (timelineRef.value) timelineRef.value.scrollLeft = 0;
});

// 任务时间基准（取任务的最早开始时间）
const baseTime = ref<Date>(new Date());

const getTasksByEquipment = (code: string) => tasks.value.filter((t) => t.equipment_code === code);

const getTaskStyle = (task: any) => {
  const start = new Date(task.planned_start);
  const end = new Date(task.planned_end);
  const base = baseTime.value;
  const { hoursPerSlot } = slotConfig.value;
  // 换算：相对基准时间的小时数 → 槽数 → 像素
  const startH = (start.getTime() - base.getTime()) / 3600000;
  const endH = (end.getTime() - base.getTime()) / 3600000;
  const left = Math.max(0, (startH / hoursPerSlot) * slotWidth);
  const minWidth = 32;
  const width = Math.max(minWidth, ((endH - startH) / hoursPerSlot) * slotWidth);
  return { left: left + "px", width: width + "px", top: "10px" };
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

const syncScroll = () => { /* 侧边栏同步滚动预留 */ };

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
onActivated(() => { fetchData(); });
</script>
<style scoped lang="scss">
// =========================================
// 全局布局
// =========================================
.gantt-page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 140px);
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
  gap: 8px;
}

// =========================================
// 工具栏
// =========================================
.gantt-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  background: #fff;
  padding: 10px 18px;
  border-radius: 10px;
  border: 1px solid #e8edf3;
  box-shadow: 0 1px 4px rgba(0,0,0,0.04);
  flex-shrink: 0;

  .toolbar-left {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .toolbar-right {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .page-title-wrap {
    display: flex;
    align-items: center;
    gap: 8px;

    .page-icon { font-size: 18px; }
  }

  .page-title {
    font-size: 16px;
    font-weight: 700;
    margin: 0;
    color: #1e293b;
    letter-spacing: 0.3px;
  }

  .divider-v {
    width: 1px;
    height: 20px;
    background: #e2e8f0;
  }

  .legend {
    display: flex;
    gap: 14px;
    font-size: 12px;
    color: #64748b;
    align-items: center;

    .legend-item {
      display: flex;
      align-items: center;
      gap: 5px;
    }

    .legend-dot {
      width: 12px;
      height: 12px;
      border-radius: 3px;
      flex-shrink: 0;

      &.dyeing-dot { background: linear-gradient(135deg, #60a5fa, #3b82f6); }
      &.weaving-dot { background: linear-gradient(135deg, #34d399, #10b981); }
      &.conflict-dot { background: #ef4444; box-shadow: 0 0 0 2px rgba(239,68,68,0.25); }
      &.fault-dot { background: repeating-linear-gradient(45deg, #fca5a5, #fca5a5 3px, #f87171 3px, #f87171 6px); }
    }
  }
}

// =========================================
// 甘特图主体
// =========================================
.gantt-body {
  display: flex;
  flex: 1;
  overflow: hidden;
  background: #fff;
  border-radius: 10px;
  border: 1px solid #e8edf3;
  box-shadow: 0 1px 4px rgba(0,0,0,0.04);
}

// =========================================
// 左侧资源树
// =========================================
.gantt-sidebar {
  width: 280px;
  flex-shrink: 0;
  border-right: 1px solid #e8edf3;
  overflow-y: auto;
  background: #f8fafc;

  &::-webkit-scrollbar { width: 4px; }
  &::-webkit-scrollbar-thumb { background: #cbd5e1; border-radius: 2px; }

  .sidebar-header {
    position: sticky;
    top: 0;
    background: #f1f5f9;
    border-bottom: 1px solid #e2e8f0;
    padding: 10px 14px;
    font-size: 13px;
    font-weight: 600;
    color: #475569;
    display: flex;
    justify-content: space-between;
    align-items: center;
    z-index: 2;

    .sidebar-header-left {
      display: flex;
      align-items: center;
      gap: 6px;

      .sidebar-icon { color: #64748b; font-size: 15px; }
    }

    .expand-all {
      color: #3b82f6;
      cursor: pointer;
      font-weight: 400;
      font-size: 12px;
      padding: 2px 6px;
      border-radius: 4px;
      transition: background 0.15s;

      &:hover { background: #dbeafe; }
    }
  }

  // 车间行
  .tree-node {
    border-bottom: 1px solid #edf2f7;
    cursor: pointer;
    transition: background 0.12s;
    position: relative;

    &:hover { background: #f1f5f9; }

    // 车间
    &.level-1 {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 9px 14px;
      font-weight: 700;
      font-size: 13px;
      color: #1e293b;
      background: #f0f4f8;
      border-left: 3px solid #3b82f6;

      &:hover { background: #e8f0fe; }

      .node-name { flex: 1; }
    }

    // 产线
    &.level-2 {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 7px 14px 7px 28px;
      font-size: 12.5px;
      color: #334155;
      background: #fafbfd;

      &:hover { background: #f1f5f9; }

      .node-name { flex: 1; }
    }

    // 设备
    &.level-3 {
      display: flex;
      align-items: center;
      gap: 0;
      padding: 6px 14px 6px 42px;
      font-size: 12px;
      cursor: default;

      &.fault {
        background: #fff5f5;
        &:hover { background: #feeaea; }
      }

      .eq-left {
        display: flex;
        align-items: flex-start;
        gap: 6px;
        flex: 1;
        min-width: 0;
      }

      .eq-load {
        display: flex;
        align-items: center;
        gap: 4px;
        flex-shrink: 0;
        width: 72px;

        .load-track {
          flex: 1;
          height: 5px;
          background: #e2e8f0;
          border-radius: 3px;
          overflow: hidden;

          .load-fill {
            height: 100%;
            border-radius: 3px;
            transition: width 0.4s;

            &.load-low { background: #10b981; }
            &.load-medium { background: #f59e0b; }
            &.load-high { background: #ef4444; }
          }
        }

        .load-num {
          font-size: 10px;
          font-weight: 600;
          min-width: 28px;
          text-align: right;

          &.load-low { color: #059669; }
          &.load-medium { color: #d97706; }
          &.load-high { color: #dc2626; }
        }
      }
    }

    .toggle-icon {
      color: #94a3b8;
      flex-shrink: 0;
      font-size: 12px;
    }

    .node-icon {
      flex-shrink: 0;
      font-size: 14px;

      &.ws-icon { color: #3b82f6; }
      &.line-icon { color: #8b5cf6; }
      &.eq-icon { color: #64748b; }
      &.fault { color: #ef4444; }
    }

    .eq-info {
      flex: 1;
      min-width: 0;

      .eq-name-row {
        display: flex;
        align-items: center;
        gap: 4px;

        .eq-name {
          font-size: 12px;
          color: #334155;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }

        .fault-tag { font-size: 10px; height: 16px; padding: 0 4px; flex-shrink: 0; }
      }

      .fixed-tag {
        font-size: 10px;
        color: #d97706;
        margin-top: 2px;
        display: flex;
        align-items: center;
        gap: 2px;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }
    }

    .load-pill {
      font-size: 11px;
      font-weight: 600;
      padding: 1px 7px;
      border-radius: 10px;
      flex-shrink: 0;

      &.load-low { background: #d1fae5; color: #065f46; }
      &.load-medium { background: #fef3c7; color: #92400e; }
      &.load-high { background: #fee2e2; color: #991b1b; }
    }
  }

  .sidebar-empty {
    padding: 40px 20px;
    text-align: center;
    color: #94a3b8;
    font-size: 13px;

    p { margin: 8px 0 0; }
  }
}

// =========================================
// 右侧时间轴
// =========================================
.gantt-timeline {
  flex: 1;
  overflow: auto;
  position: relative;
  background: #fff;

  &::-webkit-scrollbar { height: 6px; width: 6px; }
  &::-webkit-scrollbar-thumb { background: #cbd5e1; border-radius: 3px; }

  .timeline-inner {
    position: relative;
    min-height: 100%;
  }

  // 时间刻度头
  .time-header {
    position: sticky;
    top: 0;
    background: #f8fafc;
    border-bottom: 2px solid #e2e8f0;
    display: flex;
    height: 40px;
    z-index: 10;

    .time-slot {
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 11.5px;
      font-weight: 500;
      color: #64748b;
      flex-shrink: 0;
      border-right: 1px solid #e8edf3;
      transition: background 0.1s;

      &.odd { background: #f1f5f9; }
      &.day-start {
        background: #e8f0fe !important;
        border-left: 2px solid #3b82f6;
        font-weight: 700;
        color: #1d4ed8;
      }

      .time-label { letter-spacing: 0.2px; }
    }
  }

  // 背景网格
  .grid-bg {
    position: absolute;
    top: 40px;
    left: 0;
    right: 0;
    bottom: 0;
    display: flex;
    pointer-events: none;

    .grid-col {
      border-right: 1px solid #f0f4f8;
      height: 100%;
      flex-shrink: 0;

      &.odd { background: rgba(241,245,249,0.4); }
      &.day-start { background: rgba(219,234,254,0.3) !important; border-left: 2px solid #93c5fd; }
    }
  }

  .task-rows { padding-top: 0; }

  // 任务行
  .task-row {
    height: 56px;
    border-bottom: 1px solid #f0f4f8;
    position: relative;
    display: flex;
    align-items: center;

    &.fault {
      background: repeating-linear-gradient(45deg, #fff, #fff 8px, #fff5f5 8px, #fff5f5 16px);
    }

    .fault-overlay {
      position: absolute;
      inset: 0;
      pointer-events: none;
      background: rgba(239,68,68,0.04);
    }

    .empty-row-hint {
      position: absolute;
      left: 8px;
      font-size: 11px;
      color: #cbd5e1;
      pointer-events: none;
      user-select: none;
    }
  }

  // 任务块
  .task-block {
    position: absolute;
    height: 36px;
    border-radius: 7px;
    font-size: 11px;
    font-weight: 600;
    display: flex;
    align-items: center;
    padding: 0 8px;
    cursor: pointer;
    white-space: nowrap;
    overflow: hidden;
    z-index: 5;
    gap: 4px;
    transition: transform 0.12s, box-shadow 0.12s, filter 0.12s;
    border: 1.5px solid transparent;

    // 染色工序：蓝色系
    &.dyeing {
      background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%);
      color: #fff;
      border-color: rgba(59,130,246,0.3);
      box-shadow: 0 2px 6px rgba(59,130,246,0.3), 0 1px 2px rgba(0,0,0,0.06);
    }

    // 织造工序：绿色系
    &.weaving {
      background: linear-gradient(135deg, #10b981 0%, #059669 100%);
      color: #fff;
      border-color: rgba(16,185,129,0.3);
      box-shadow: 0 2px 6px rgba(16,185,129,0.3), 0 1px 2px rgba(0,0,0,0.06);
    }

    &:hover {
      transform: translateY(-2px) scaleX(1.01);
      filter: brightness(1.08);
      box-shadow: 0 6px 14px rgba(0,0,0,0.15) !important;
      z-index: 15;
    }

    // 选中状态
    &.selected {
      outline: 2px solid #fff;
      outline-offset: 1px;
      filter: brightness(1.1);
      z-index: 20;
    }

    // 冲突
    &.conflict {
      border: 2px solid #ef4444;
      animation: conflict-pulse 1.5s infinite;
      box-shadow: 0 0 0 3px rgba(239,68,68,0.2) !important;
    }

    // 违规
    &.violation {
      border: 2px dashed #f97316;
      opacity: 0.85;
    }

    // 拖拽中
    &.dragging {
      opacity: 0.4;
      transform: scale(0.96);
    }

    .task-type-icon { font-size: 13px; flex-shrink: 0; }

    .task-no {
      font-weight: 700;
      overflow: hidden;
      text-overflow: ellipsis;
      font-size: 11.5px;
      letter-spacing: 0.2px;
    }

    .task-score {
      font-size: 10px;
      opacity: 0.8;
      background: rgba(255,255,255,0.2);
      padding: 0 4px;
      border-radius: 4px;
      flex-shrink: 0;
    }
  }
}

@keyframes conflict-pulse {
  0%, 100% { box-shadow: 0 0 0 3px rgba(239,68,68,0.2); }
  50% { box-shadow: 0 0 0 5px rgba(239,68,68,0.4); }
}

// =========================================
// 任务详情面板（底部）
// =========================================
.task-detail-panel {
  flex-shrink: 0;
  background: #fff;
  border-top: 2px solid #3b82f6;
  padding: 12px 20px;
  box-shadow: 0 -2px 12px rgba(0,0,0,0.05);

  .panel-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;

    .panel-title-wrap {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }

    .panel-type-badge {
      font-size: 11px;
      font-weight: 600;
      padding: 2px 10px;
      border-radius: 20px;
      flex-shrink: 0;

      &.dyeing { background: #dbeafe; color: #1d4ed8; }
      &.weaving { background: #d1fae5; color: #065f46; }
    }

    .panel-title {
      font-size: 15px;
      font-weight: 700;
      margin: 0;
      color: #0f172a;
    }

    .panel-sub { font-size: 12px; color: #64748b; }
    .panel-sep { color: #cbd5e1; }
  }

  .panel-body { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }

  .panel-metrics {
    display: flex;
    gap: 8px;
    flex: 1;
    flex-wrap: wrap;

    .metric-item {
      display: flex;
      flex-direction: column;
      gap: 2px;
      background: #f8fafc;
      border: 1px solid #e8edf3;
      border-radius: 8px;
      padding: 6px 12px;
      min-width: 120px;

      .metric-label {
        font-size: 10px;
        color: #94a3b8;
        text-transform: uppercase;
        letter-spacing: 0.5px;
      }

      .metric-val {
        font-size: 13px;
        font-weight: 600;
        color: #1e293b;

        &.score { color: #7c3aed; }
      }
    }
  }

  .conflict-banner {
    background: #fef2f2;
    border: 1px solid #fecaca;
    border-radius: 6px;
    padding: 6px 12px;
    color: #b91c1c;
    font-size: 12px;
    display: flex;
    align-items: center;
    gap: 6px;
    flex-shrink: 0;
  }

  .panel-actions {
    display: flex;
    gap: 8px;
    flex-shrink: 0;
  }
}

// 详情面板滑入动画
.slide-up-enter-active { transition: all 0.2s ease-out; }
.slide-up-leave-active { transition: all 0.15s ease-in; }
.slide-up-enter-from { transform: translateY(100%); opacity: 0; }
.slide-up-leave-to { transform: translateY(20px); opacity: 0; }

// =========================================
// 弹窗内表单
// =========================================
.mono-info {
  font-family: 'SF Mono', Monaco, monospace;
  background: #f1f5f9;
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 13px;
  color: #1e293b;
}
</style>