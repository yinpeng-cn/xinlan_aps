<template>
  <div class="app-container">
    <el-card class="data-table">
      <template #header>
        <div class="card-header">
          <span>任务管理</span>
          <el-button
            v-hasPerm="['module_system:task:query']"
            type="primary"
            icon="refresh"
            @click="loadData"
          >
            刷新
          </el-button>
        </div>
      </template>

      <el-table v-loading="loading" :data="tableData" border stripe>
        <el-table-column type="index" label="序号" width="70" />
        <el-table-column prop="task_name" label="任务名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="module_code" label="模块" min-width="120" />
        <el-table-column prop="task_type" label="类型" min-width="120" />
        <el-table-column prop="task_status" label="状态" min-width="110">
          <template #default="{ row }">
            <el-tag :type="statusType(row.task_status)">
              {{ row.task_status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="progress" label="进度" min-width="160">
          <template #default="{ row }">
            <el-progress :percentage="Number(row.progress || 0)" />
          </template>
        </el-table-column>
        <el-table-column prop="trace_id" label="Trace ID" min-width="180" show-overflow-tooltip />
        <el-table-column prop="failure_reason" label="失败原因" min-width="200" show-overflow-tooltip />
        <el-table-column prop="created_time" label="创建时间" min-width="180" />
      </el-table>

      <template #footer>
        <pagination
          v-model:total="total"
          v-model:page="query.page_no"
          v-model:limit="query.page_size"
          @pagination="loadData"
        />
      </template>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import TaskAPI, { type AsyncTaskItem } from "@/api/admin/tasks";

defineOptions({ name: "TaskCenter" });

const loading = ref(false);
const total = ref(0);
const tableData = ref<AsyncTaskItem[]>([]);
const query = reactive({
  page_no: 1,
  page_size: 20,
});

function statusType(status: string) {
  if (status === "success" || status === "completed") return "success";
  if (status === "failed" || status === "error") return "danger";
  if (status === "running") return "warning";
  return "info";
}

async function loadData() {
  loading.value = true;
  try {
    const res = await TaskAPI.list(query);
    tableData.value = res.data.data.items || [];
    total.value = res.data.data.total || 0;
  } finally {
    loading.value = false;
  }
}

onMounted(loadData);
</script>

<style scoped>
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
</style>
