<template>
  <div class="app-container">
    <!-- 页头 -->
    <div class="page-header">
      <div>
        <h2 class="page-title">机台排产优化</h2>
        <span class="page-desc">
          共 {{ overviewData.total_lines ?? 0 }} 条产线，{{ overviewData.running_lines ?? 0 }} 条运行中，{{ overviewData.alert_lines ?? 0 }} 条异常
        </span>
      </div>
      <div class="header-actions">
        <el-button @click="refreshData" :loading="refreshing">
          <el-icon><Refresh /></el-icon> 刷新状态
        </el-button>
        <el-button type="primary" @click="openRecommend">
          <el-icon><MagicStick /></el-icon> 最优工艺推荐
        </el-button>
      </div>
    </div>

    <!-- 筛选栏 -->
    <el-card shadow="hover" class="filter-card">
      <el-form :inline="true" :model="processFilter">
        <el-form-item label="状态筛选">
          <el-select v-model="processFilter.status" style="width: 130px" clearable placeholder="全部状态">
            <el-option label="启用" value="启用" />
            <el-option label="禁用" value="禁用" />
            <el-option label="废弃" value="废弃" />
          </el-select>
        </el-form-item>
        <el-form-item label="毛高规格">
          <el-select v-model="processFilter.spec_height" style="width: 120px" clearable placeholder="全部规格">
            <el-option label="18mm" :value="18" />
            <el-option label="20mm" :value="20" />
            <el-option label="22mm" :value="22" />
            <el-option label="25mm" :value="25" />
          </el-select>
        </el-form-item>
        <el-form-item label="标准工艺">
          <el-select v-model="processFilter.is_standard" style="width: 120px" clearable placeholder="全部">
            <el-option label="标准工艺" :value="true" />
            <el-option label="非标准" :value="false" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-input v-model="processFilter.process_code" placeholder="搜索工艺编号..." clearable style="width: 200px" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="fetchProcessList">查询</el-button>
          <el-button @click="resetFilter">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 工艺列表表格 -->
    <el-card shadow="hover">
      <el-table :data="processList" border stripe v-loading="tableLoading" highlight-current-row @row-click="selectProcess" style="width: 100%">
        <el-table-column prop="process_code" label="工艺编号" width="140" />
        <el-table-column prop="process_name" label="工艺名称" min-width="150">
          <template #default="{ row }">{{ row.process_name || "-" }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small" effect="dark">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="毛高规格(mm)" width="130" prop="spec_height" />
        <el-table-column label="烫光温度(℃)" width="130">
          <template #default="{ row }">{{ row.ironing_temp ?? "-" }}</template>
        </el-table-column>
        <el-table-column label="烫光速度(m/min)" width="150">
          <template #default="{ row }">{{ row.ironing_speed ?? "-" }}</template>
        </el-table-column>
        <el-table-column label="刷毛温度(℃)" width="130">
          <template #default="{ row }">{{ row.brushing_temp ?? "-" }}</template>
        </el-table-column>
        <el-table-column label="刷毛速度(m/min)" width="150">
          <template #default="{ row }">{{ row.brushing_speed ?? "-" }}</template>
        </el-table-column>
        <el-table-column label="刷烫次数" width="100">
          <template #default="{ row }">{{ row.brush_count ?? "-" }}</template>
        </el-table-column>
        <el-table-column label="来源" width="100" prop="source_type" />
        <el-table-column label="标准工艺" width="100">
          <template #default="{ row }">
            <el-tag :type="row.is_standard ? 'primary' : 'info'" size="small" effect="plain">
              {{ row.is_standard ? "是" : "否" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right" align="center">
          <template #default="{ row }">
            <el-button type="primary" link size="small" @click.stop="viewDetail(row)">详情</el-button>
            <el-button type="warning" link size="small" @click.stop="handleStatusChange(row)">
              {{ row.status === "启用" ? "禁用" : "启用" }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination-wrapper">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next"
          background
          @current-change="fetchProcessList"
          @size-change="fetchProcessList"
        />
      </div>
    </el-card>

    <!-- 工艺详情弹窗 -->
    <el-dialog v-model="detailDialogVisible" title="工艺详情" width="700px">
      <el-descriptions v-if="selectedProcess" :column="2" border>
        <el-descriptions-item label="工艺编号">{{ selectedProcess.process_code }}</el-descriptions-item>
        <el-descriptions-item label="工艺名称">{{ selectedProcess.process_name || "-" }}</el-descriptions-item>
        <el-descriptions-item label="毛高规格(mm)">{{ selectedProcess.spec_height }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag :type="statusTagType(selectedProcess.status)" size="small">{{ selectedProcess.status }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="克重范围">
          {{ selectedProcess.spec_weight_min ?? "-" }} ~ {{ selectedProcess.spec_weight_max ?? "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="是否标准">{{ selectedProcess.is_standard ? "是" : "否" }}</el-descriptions-item>
        <el-descriptions-item label="烫光温度(℃)">{{ selectedProcess.ironing_temp ?? "-" }}</el-descriptions-item>
        <el-descriptions-item label="烫光速度(m/min)">{{ selectedProcess.ironing_speed ?? "-" }}</el-descriptions-item>
        <el-descriptions-item label="刷毛温度(℃)">{{ selectedProcess.brushing_temp ?? "-" }}</el-descriptions-item>
        <el-descriptions-item label="刷毛速度(m/min)">{{ selectedProcess.brushing_speed ?? "-" }}</el-descriptions-item>
        <el-descriptions-item label="刷烫次数">{{ selectedProcess.brush_count ?? "-" }}</el-descriptions-item>
        <el-descriptions-item label="来源类型">{{ selectedProcess.source_type }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ selectedProcess.create_time || "-" }}</el-descriptions-item>
        <el-descriptions-item label="更新时间">{{ selectedProcess.update_time || "-" }}</el-descriptions-item>
      </el-descriptions>
    </el-dialog>

    <!-- 最优工艺推荐弹窗 -->
    <el-dialog v-model="recommendDialogVisible" title="最优工艺推荐" width="900px">
      <el-form :inline="true" :model="recommendParams" class="recommend-form">
        <el-form-item label="毛高规格(mm)" required>
          <el-input-number v-model="recommendParams.spec_height" :min="1" :max="50" :step="1" />
        </el-form-item>
        <el-form-item label="克重规格">
          <el-input-number v-model="recommendParams.spec_weight" :min="0" :step="10" />
        </el-form-item>
        <el-form-item label="返回数量">
          <el-input-number v-model="recommendParams.top_n" :min="1" :max="10" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="fetchRecommendation" :loading="recommendLoading">获取推荐</el-button>
        </el-form-item>
      </el-form>

      <el-table :data="recommendations" border stripe v-loading="recommendLoading" style="margin-top: 16px">
        <el-table-column prop="process_code" label="工艺编号" width="140" />
        <el-table-column prop="process_name" label="工艺名称" min-width="150" />
        <el-table-column prop="spec_height" label="毛高(mm)" width="100" />
        <el-table-column label="烫光温度(℃)" width="130">
          <template #default="{ row }">{{ row.ironing_temp ?? "-" }}</template>
        </el-table-column>
        <el-table-column label="刷毛温度(℃)" width="130">
          <template #default="{ row }">{{ row.brushing_temp ?? "-" }}</template>
        </el-table-column>
        <el-table-column label="匹配度" width="100">
          <template #default="{ row }">
            <span style="color: #67c23a; font-weight: bold">{{ row.score ?? "-" }}</span>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from "vue";
import { ElMessage } from "element-plus";
import { Refresh, MagicStick } from "@element-plus/icons-vue";
import request from "@/utils/request";

type TagType = "primary" | "success" | "warning" | "info" | "danger";

const tableLoading = ref(false);
const refreshing = ref(false);
const detailDialogVisible = ref(false);
const recommendDialogVisible = ref(false);
const recommendLoading = ref(false);

const currentPage = ref(1);
const pageSize = ref(10);
const total = ref(0);

const overviewData = reactive<Record<string, any>>({});
const processList = ref<any[]>([]);
const selectedProcess = ref<any>(null);
const recommendations = ref<any[]>([]);

const processFilter = reactive({
  status: undefined as string | undefined,
  spec_height: undefined as number | undefined,
  is_standard: undefined as boolean | undefined,
  process_code: "",
});

const recommendParams = reactive({
  spec_height: 18,
  spec_weight: undefined as number | undefined,
  top_n: 3,
});

// --- API ---

async function fetchOverview() {
  try {
    const res = await request.get("/monitor/overview");
    if (res.data.code === 0) {
      Object.assign(overviewData, res.data.data || {});
    }
  } catch (error) {
    console.error("获取概览失败:", error);
  }
}

async function fetchProcessList() {
  tableLoading.value = true;
  try {
    const params: Record<string, any> = {
      page_no: currentPage.value,
      page_size: pageSize.value,
    };
    if (processFilter.status) params.status = processFilter.status;
    if (processFilter.spec_height != null) params.spec_height = processFilter.spec_height;
    if (processFilter.is_standard != null) params.is_standard = processFilter.is_standard;
    if (processFilter.process_code) params.process_code = processFilter.process_code;

    const res = await request.get("/process/list", { params });
    if (res.data.code === 0) {
      const data = res.data.data;
      if (data && data.items) {
        processList.value = data.items;
        total.value = data.total || data.items.length;
      } else if (Array.isArray(data)) {
        processList.value = data;
        total.value = data.length;
      }
    }
  } catch (error) {
    console.error("获取工艺列表失败:", error);
  } finally {
    tableLoading.value = false;
  }
}

async function handleStatusChange(row: any) {
  const newStatus = row.status === "启用" ? "禁用" : "启用";
  try {
    const res = await request.patch(`/process/status/${row.process_code}`, { status: newStatus });
    if (res.data.code === 0) {
      ElMessage.success(`工艺 ${row.process_code} 已${newStatus}`);
      await fetchProcessList();
    }
  } catch (error) {
    console.error("状态变更失败:", error);
  }
}

async function fetchRecommendation() {
  recommendLoading.value = true;
  try {
    const params: Record<string, any> = {
      spec_height: recommendParams.spec_height,
      top_n: recommendParams.top_n,
    };
    if (recommendParams.spec_weight != null) params.spec_weight = recommendParams.spec_weight;
    const res = await request.get("/recommend/optimal", { params });
    if (res.data.code === 0) {
      recommendations.value = res.data.data?.items || res.data.data || [];
    }
  } catch (error) {
    console.error("获取推荐失败:", error);
  } finally {
    recommendLoading.value = false;
  }
}

// --- 事件 ---

function selectProcess(row: any) {
  selectedProcess.value = row;
}

async function viewDetail(row: any) {
  try {
    const res = await request.get(`/process/detail/${row.process_code}`);
    if (res.data.code === 0) {
      selectedProcess.value = res.data.data;
      detailDialogVisible.value = true;
    }
  } catch (error) {
    console.error("获取详情失败:", error);
    selectedProcess.value = row;
    detailDialogVisible.value = true;
  }
}

function openRecommend() {
  recommendations.value = [];
  recommendDialogVisible.value = true;
}

function resetFilter() {
  processFilter.status = undefined;
  processFilter.spec_height = undefined;
  processFilter.is_standard = undefined;
  processFilter.process_code = "";
  currentPage.value = 1;
  fetchProcessList();
}

async function refreshData() {
  refreshing.value = true;
  try {
    await Promise.all([fetchOverview(), fetchProcessList()]);
    ElMessage.success("数据已刷新");
  } finally {
    refreshing.value = false;
  }
}

function statusTagType(status: string): TagType {
  const map: Record<string, TagType> = { "启用": "success", "禁用": "danger", "废弃": "info" };
  return map[status] || "info";
}

onMounted(async () => {
  await Promise.all([fetchOverview(), fetchProcessList()]);
});
</script>

<style scoped>
.app-container {
  padding: 20px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.page-title {
  font-size: 20px;
  font-weight: bold;
  color: #303133;
  margin: 0;
}

.page-desc {
  font-size: 14px;
  color: #909399;
}

.header-actions {
  display: flex;
  gap: 8px;
}

.filter-card {
  margin-bottom: 16px;
}

.pagination-wrapper {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.recommend-form {
  background-color: #f5f7fa;
  padding: 16px;
  border-radius: 8px;
}
</style>
