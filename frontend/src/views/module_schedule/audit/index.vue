<!-- 审计日志 -->
<template>
  <div class="app-container">
    <!-- 筛选区 -->
    <el-card class="filter-card">
      <div class="filter-header">
        <span class="page-title">审计日志</span>
        <div class="filter-actions">
          <el-date-picker
            v-model="searchForm.dateRange"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            style="width:260px"
          />
          <el-select v-model="searchForm.type" placeholder="全部类型" clearable style="width:140px">
            <el-option label="时间调整" value="adjust" />
            <el-option label="设备变更" value="equipment" />
            <el-option label="违规授权" value="violation" />
            <el-option label="故障申报" value="fault" />
          </el-select>
          <el-input v-model="searchForm.task_id_str" placeholder="任务ID" clearable style="width:120px" />
          <el-button type="primary" :icon="Search" @click="search">查询</el-button>
          <el-button @click="reset">重置</el-button>
          <el-button :icon="Download" @click="exportLogs">导出</el-button>
        </div>
      </div>
    </el-card>

    <!-- 统计概览 -->
    <div class="stats-row">
      <div class="stat-item" v-for="s in statsItems" :key="s.label">
        <div class="stat-value" :style="{ color: s.color }">{{ s.value }}</div>
        <div class="stat-label">{{ s.label }}</div>
      </div>
    </div>

    <!-- 时间线日志列表 -->
    <div v-loading="loading" class="timeline-container">
      <el-empty v-if="!loading && logs.length === 0" description="暂无审计日志" />

      <div
        v-for="(log, idx) in logs"
        :key="log.id || idx"
        class="timeline-item"
        :class="`type-${log.type || 'adjust'}`"
      >
        <!-- 左侧时间线 -->
        <div class="timeline-aside">
          <div class="timeline-dot" :class="`dot-${log.type || 'adjust'}`"></div>
          <div class="timeline-line" v-if="idx < logs.length - 1"></div>
        </div>

        <!-- 右侧内容 -->
        <div class="timeline-content">
          <!-- 头部：标题 + 类型标签 + 时间 -->
          <div class="log-header">
            <div class="log-title-wrap">
              <el-tag size="small" :type="typeTagType(log.type)" class="type-tag">
                {{ log.typeText || typeLabel(log.type) }}
              </el-tag>
              <span class="log-title">{{ log.title || log.operation_type || '排程操作' }}</span>
              <el-tag v-if="log.is_violation" size="small" type="danger" class="violation-tag">违规</el-tag>
            </div>
            <span class="log-time">{{ log.time || log.created_time }}</span>
          </div>

          <!-- 详情描述 -->
          <div class="log-detail">
            {{ log.detail || log.operation_desc || '暂无详情' }}
          </div>

          <!-- 元数据行 -->
          <div class="log-meta">
            <div class="meta-item" v-if="log.operator || log.user_name">
              <el-icon><User /></el-icon>
              <span class="meta-label">操作人：</span>
              <span class="meta-val">{{ log.operator || log.user_name }}</span>
            </div>
            <div class="meta-item" v-if="log.reason">
              <el-icon><ChatDotRound /></el-icon>
              <span class="meta-label">原因：</span>
              <span class="meta-val">{{ log.reason }}</span>
            </div>
            <div class="meta-item" v-if="log.authorizedBy">
              <el-icon><Stamp /></el-icon>
              <span class="meta-label">授权人：</span>
              <span class="meta-val">{{ log.authorizedBy }}</span>
            </div>
            <div class="meta-item" v-if="log.order_no">
              <el-icon><Document /></el-icon>
              <span class="meta-label">订单：</span>
              <span class="meta-val">{{ log.order_no }}</span>
            </div>
            <div class="meta-item" v-if="log.task_id">
              <el-icon><Cpu /></el-icon>
              <span class="meta-label">任务ID：</span>
              <span class="meta-val">{{ log.task_id }}</span>
            </div>
          </div>

          <!-- 修改前后（折叠展示） -->
          <el-collapse-transition>
            <div v-if="log.old_value || log.new_value" class="log-diff">
              <div v-if="log.old_value" class="diff-row diff-old">
                <span class="diff-label">修改前</span>
                <span class="diff-val">{{ log.old_value }}</span>
              </div>
              <div v-if="log.new_value" class="diff-row diff-new">
                <span class="diff-label">修改后</span>
                <span class="diff-val">{{ log.new_value }}</span>
              </div>
            </div>
          </el-collapse-transition>
        </div>
      </div>
    </div>

    <!-- 分页 -->
    <div class="pagination-wrap">
      <pagination
        v-model:page="searchForm.page"
        v-model:limit="searchForm.limit"
        :total="total"
        @pagination="fetchData"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import { ElMessage } from "element-plus";
import { Search, Download, User, ChatDotRound, Stamp, Document, Cpu } from "@element-plus/icons-vue";
import { getAuditLogs } from "@/api/module_schedule";
import Pagination from "@/components/Pagination/index.vue";

defineOptions({
  name: "ScheduleAudit",
  inheritAttrs: false,
});

const searchForm = ref({
  task_id_str: "",
  type: "",
  dateRange: null as [string, string] | null,
  page: 1,
  limit: 20,
});

const logs = ref<any[]>([]);
const total = ref(0);
const loading = ref(false);

// 统计
const statsItems = computed(() => [
  { label: "全部日志", value: total.value, color: "#409eff" },
  { label: "违规操作", value: logs.value.filter((l) => l.is_violation).length, color: "#f56c6c" },
  { label: "时间调整", value: logs.value.filter((l) => l.type === "adjust" || l.operation_type === "adjust_time").length, color: "#e6a23c" },
  { label: "设备变更", value: logs.value.filter((l) => l.type === "equipment" || l.operation_type === "move_equipment").length, color: "#909399" },
]);

const typeLabel = (v: string) =>
  ({ adjust: "时间调整", equipment: "设备变更", violation: "违规授权", fault: "故障申报" }[v] || v || "其他");

const typeTagType = (v: string): "success" | "warning" | "danger" | "info" | "" =>
  ({ adjust: "warning", equipment: "", violation: "danger", fault: "info" }[v] as any) || "";

const fetchData = async () => {
  loading.value = true;
  try {
    const params: Record<string, any> = {
      limit: searchForm.value.limit,
      page: searchForm.value.page,
    };
    if (searchForm.value.task_id_str) params.task_id = searchForm.value.task_id_str;
    if (searchForm.value.type) params.type = searchForm.value.type;
    if (searchForm.value.dateRange) {
      params.start_date = searchForm.value.dateRange[0];
      params.end_date = searchForm.value.dateRange[1];
    }
    const res = await getAuditLogs(params);
    if (res.data?.data) {
      const data = res.data.data;
      logs.value = Array.isArray(data) ? data : (data.list || []);
      total.value = Array.isArray(data) ? data.length : (data.total || logs.value.length);
    }
  } catch (error) {
    console.error("获取审计日志失败:", error);
  } finally {
    loading.value = false;
  }
};

const search = () => {
  searchForm.value.page = 1;
  fetchData();
};

const reset = () => {
  searchForm.value = { task_id_str: "", type: "", dateRange: null, page: 1, limit: 20 };
  fetchData();
};

const exportLogs = () => {
  const headers = ["时间", "类型", "标题", "详情", "操作人", "原因", "授权人", "订单号", "是否违规"];
  const rows = logs.value.map((l) => [
    l.time || l.created_time || "",
    l.typeText || typeLabel(l.type) || "",
    l.title || l.operation_type || "",
    l.detail || l.operation_desc || "",
    l.operator || l.user_name || "",
    l.reason || "",
    l.authorizedBy || "",
    l.order_no || "",
    l.is_violation ? "违规" : "正常",
  ]);
  const csv = [headers, ...rows].map((r) => r.join(",")).join("\n");
  const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `审计日志_${new Date().toLocaleDateString()}.csv`;
  a.click();
  URL.revokeObjectURL(url);
  ElMessage.success("导出成功");
};

onMounted(() => { fetchData(); });
</script>

<style scoped lang="scss">
.app-container {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.filter-card {
  .filter-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    .page-title { font-size: 18px; font-weight: 600; color: #1d2129; }
    .filter-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  }
}

.stats-row {
  display: flex;
  gap: 16px;
  .stat-item {
    flex: 1;
    background: #fff;
    border: 1px solid #e4e7ed;
    border-radius: 8px;
    padding: 16px;
    text-align: center;
    .stat-value { font-size: 28px; font-weight: 700; line-height: 1; }
    .stat-label { font-size: 12px; color: #909399; margin-top: 6px; }
  }
}

.timeline-container {
  background: #fff;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  padding: 20px 24px;
  min-height: 200px;
}

.timeline-item {
  display: flex;
  gap: 16px;
  position: relative;

  /* 左侧类型边框颜色 */
  &.type-adjust .timeline-content { border-left-color: #e6a23c; }
  &.type-equipment .timeline-content { border-left-color: #909399; }
  &.type-violation .timeline-content { border-left-color: #f56c6c; }
  &.type-fault .timeline-content { border-left-color: #409eff; }
}

.timeline-aside {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 20px;
  flex-shrink: 0;
}

.timeline-dot {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 2px solid #e4e7ed;
  background: #fff;
  margin-top: 6px;
  flex-shrink: 0;
  &.dot-adjust { border-color: #e6a23c; background: #e6a23c; }
  &.dot-equipment { border-color: #909399; background: #909399; }
  &.dot-violation { border-color: #f56c6c; background: #f56c6c; }
  &.dot-fault { border-color: #409eff; background: #409eff; }
}

.timeline-line {
  flex: 1;
  width: 2px;
  background: #e4e7ed;
  margin: 6px 0;
}

.timeline-content {
  flex: 1;
  background: #fafafa;
  border: 1px solid #e4e7ed;
  border-left: 4px solid #c0c4cc;
  border-radius: 0 8px 8px 0;
  padding: 14px 16px;
  margin-bottom: 16px;
  transition: box-shadow 0.2s;
  &:hover { box-shadow: 0 2px 12px rgba(0,0,0,0.08); }
}

.log-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 8px;
  .log-title-wrap {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    .type-tag { }
    .log-title { font-size: 14px; font-weight: 600; color: #1d2129; }
    .violation-tag { }
  }
  .log-time { font-size: 12px; color: #909399; white-space: nowrap; margin-left: 12px; }
}

.log-detail {
  font-size: 13px;
  color: #606266;
  line-height: 1.6;
  margin-bottom: 10px;
}

.log-meta {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  .meta-item {
    display: flex;
    align-items: center;
    gap: 4px;
    font-size: 12px;
    color: #606266;
    .el-icon { color: #909399; }
    .meta-label { color: #909399; }
    .meta-val { color: #303133; font-weight: 500; }
  }
}

.log-diff {
  margin-top: 10px;
  border-radius: 6px;
  overflow: hidden;
  .diff-row {
    display: flex;
    align-items: baseline;
    gap: 8px;
    padding: 6px 10px;
    font-size: 12px;
    .diff-label {
      font-weight: 600;
      flex-shrink: 0;
      width: 40px;
    }
    .diff-val { font-family: monospace; }
  }
  .diff-old {
    background: #fff1f0;
    color: #cf1322;
    .diff-label { color: #cf1322; }
  }
  .diff-new {
    background: #f6ffed;
    color: #389e0d;
    .diff-label { color: #389e0d; }
  }
}

.pagination-wrap {
  display: flex;
  justify-content: flex-end;
}
</style>
