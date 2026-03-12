<template>
  <div class="app-container">
    <!-- 页头 -->
    <div class="page-header">
      <div>
        <h2 class="page-title">系统设置</h2>
        <span class="page-desc">工艺管理与系统参数配置</span>
      </div>
    </div>

    <!-- Tabs -->
    <el-card shadow="hover">
      <el-tabs v-model="currentTab">
        <!-- 工艺管理 -->
        <el-tab-pane label="工艺管理" name="process">
          <div class="tab-header">
            <h3 class="tab-title">工艺管理</h3>
            <el-button type="primary" size="small" @click="openCreateProcess">
              <el-icon><Plus /></el-icon> 新增工艺
            </el-button>
          </div>

          <el-table :data="processListData" border stripe v-loading="processLoading">
            <el-table-column prop="process_code" label="工艺编号" width="140" />
            <el-table-column prop="process_name" label="工艺名称" min-width="140">
              <template #default="{ row }">{{ row.process_name || "-" }}</template>
            </el-table-column>
            <el-table-column prop="spec_height" label="毛高(mm)" width="100" />
            <el-table-column label="烫光温度" width="100">
              <template #default="{ row }">{{ row.ironing_temp ?? "-" }}</template>
            </el-table-column>
            <el-table-column label="刷毛温度" width="100">
              <template #default="{ row }">{{ row.brushing_temp ?? "-" }}</template>
            </el-table-column>
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag :type="processStatusType(row.status)" size="small">{{ row.status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="来源" width="100" prop="source_type" />
            <el-table-column label="标准" width="80">
              <template #default="{ row }">{{ row.is_standard ? "是" : "否" }}</template>
            </el-table-column>
            <el-table-column label="操作" width="180" fixed="right" align="center">
              <template #default="{ row }">
                <el-button type="primary" link size="small" @click="editProcess(row)">编辑</el-button>
                <el-button type="warning" link size="small" @click="toggleProcessStatus(row)">
                  {{ row.status === "启用" ? "禁用" : "启用" }}
                </el-button>
              </template>
            </el-table-column>
          </el-table>

          <div class="pagination-wrapper">
            <el-pagination
              v-model:current-page="processPage"
              v-model:page-size="processPageSize"
              :total="processTotal"
              layout="total, prev, pager, next"
              background
              small
              @current-change="fetchProcessList"
              @size-change="fetchProcessList"
            />
          </div>
        </el-tab-pane>

        <!-- 用户权限配置 -->
        <el-tab-pane label="用户权限配置" name="permissions">
          <div class="tab-header">
            <h3 class="tab-title">用户权限配置</h3>
          </div>

          <el-table :data="users" border stripe v-loading="userLoading">
            <el-table-column label="用户信息" min-width="160">
              <template #default="{ row }">
                <div class="user-info-cell">
                  <el-avatar :size="32" class="user-avatar">{{ (row.nickname || row.username || "U").charAt(0) }}</el-avatar>
                  <div>
                    <div class="user-name">{{ row.nickname || row.username }}</div>
                    <div class="user-account">{{ row.username }}</div>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="角色" width="150">
              <template #default="{ row }">
                <el-tag v-for="role in (row.roles || [])" :key="role.id" size="small" style="margin-right: 4px">
                  {{ role.name }}
                </el-tag>
                <span v-if="!row.roles?.length">-</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="80">
              <template #default="{ row }">
                <el-tag :type="row.status ? 'success' : 'info'" size="small">
                  {{ row.status ? "启用" : "禁用" }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="last_login" label="最后登录" width="180">
              <template #default="{ row }">{{ row.last_login || "-" }}</template>
            </el-table-column>
            <el-table-column label="操作" width="100" align="center">
              <template #default="{ row }">
                <el-button :type="row.status ? 'danger' : 'success'" link size="small" @click="toggleUserStatus(row)">
                  {{ row.status ? "禁用" : "启用" }}
                </el-button>
              </template>
            </el-table-column>
          </el-table>

          <div class="pagination-wrapper">
            <el-pagination
              v-model:current-page="userPage"
              :page-size="10"
              :total="userTotal"
              layout="total, prev, pager, next"
              background
              small
              @current-change="fetchUserList"
            />
          </div>
        </el-tab-pane>

        <!-- 工艺对比 -->
        <el-tab-pane label="工艺对比" name="compare">
          <div class="tab-header">
            <h3 class="tab-title">工艺对比分析</h3>
          </div>

          <el-form :inline="true" :model="compareForm" class="compare-form">
            <el-form-item label="工艺编号 (2-5个)">
              <el-select
                v-model="compareForm.process_codes"
                multiple
                filterable
                placeholder="输入工艺编号"
                style="width: 400px"
                :multiple-limit="5"
              >
                <el-option
                  v-for="item in allProcessCodes"
                  :key="item"
                  :label="item"
                  :value="item"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="毛高筛选">
              <el-input-number v-model="compareForm.spec_height" :min="1" :max="50" size="small" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="doCompare" :loading="compareLoading" :disabled="compareForm.process_codes.length < 2">
                开始对比
              </el-button>
            </el-form-item>
          </el-form>

          <el-table v-if="compareResult.length" :data="compareResult" border stripe style="margin-top: 16px" v-loading="compareLoading">
            <el-table-column prop="process_code" label="工艺编号" width="140" />
            <el-table-column prop="process_name" label="工艺名称" min-width="140" />
            <el-table-column prop="spec_height" label="毛高(mm)" width="100" />
            <el-table-column label="烫光温度" width="110">
              <template #default="{ row }">{{ row.ironing_temp ?? "-" }} ℃</template>
            </el-table-column>
            <el-table-column label="烫光速度" width="120">
              <template #default="{ row }">{{ row.ironing_speed ?? "-" }} m/min</template>
            </el-table-column>
            <el-table-column label="刷毛温度" width="110">
              <template #default="{ row }">{{ row.brushing_temp ?? "-" }} ℃</template>
            </el-table-column>
            <el-table-column label="刷毛速度" width="120">
              <template #default="{ row }">{{ row.brushing_speed ?? "-" }} m/min</template>
            </el-table-column>
            <el-table-column label="能效评分" width="100">
              <template #default="{ row }">
                <span class="text-green">{{ row.efficiency_score ?? "-" }}</span>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-else-if="!compareLoading" description="请选择至少2个工艺进行对比" />
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <!-- 工艺编辑/新增弹窗 -->
    <el-dialog v-model="processDialogVisible" :title="editingProcess?.process_code ? '编辑工艺' : '新增工艺'" width="600px">
      <el-form v-if="editingProcess" :model="editingProcess" label-width="130px">
        <el-form-item label="工艺名称">
          <el-input v-model="editingProcess.process_name" placeholder="工艺名称" />
        </el-form-item>
        <el-form-item label="毛高规格(mm)" required>
          <el-input-number v-model="editingProcess.spec_height" :min="1" :max="50" />
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="克重下限">
              <el-input-number v-model="editingProcess.spec_weight_min" :min="0" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="克重上限">
              <el-input-number v-model="editingProcess.spec_weight_max" :min="0" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="烫光温度(℃)">
              <el-input-number v-model="editingProcess.ironing_temp" :min="0" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="烫光速度">
              <el-input-number v-model="editingProcess.ironing_speed" :min="0" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="刷毛温度(℃)">
              <el-input-number v-model="editingProcess.brushing_temp" :min="0" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="刷毛速度">
              <el-input-number v-model="editingProcess.brushing_speed" :min="0" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="刷烫次数">
          <el-input-number v-model="editingProcess.brush_count" :min="0" :max="20" />
        </el-form-item>
        <el-form-item label="是否标准工艺">
          <el-switch v-model="editingProcess.is_standard" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="processDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveProcess" :loading="processSaving">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted, watch } from "vue";
import { ElMessage } from "element-plus";
import { Plus } from "@element-plus/icons-vue";
import request from "@/utils/request";

type TagType = "primary" | "success" | "warning" | "info" | "danger";

const currentTab = ref("process");

// --- 工艺管理 ---
const processLoading = ref(false);
const processSaving = ref(false);
const processDialogVisible = ref(false);
const processPage = ref(1);
const processPageSize = ref(10);
const processTotal = ref(0);
const processListData = ref<any[]>([]);
const allProcessCodes = ref<string[]>([]);
const editingProcess = ref<any>(null);

async function fetchProcessList() {
  processLoading.value = true;
  try {
    const res = await request.get("/process/list", {
      params: { page_no: processPage.value, page_size: processPageSize.value },
    });
    if (res.data.code === 0) {
      const data = res.data.data;
      if (data?.items) {
        processListData.value = data.items;
        processTotal.value = data.total || data.items.length;
      } else if (Array.isArray(data)) {
        processListData.value = data;
        processTotal.value = data.length;
      }
      // 收集所有工艺编号供对比用
      allProcessCodes.value = processListData.value.map((p: any) => p.process_code);
    }
  } catch (error) {
    console.error("获取工艺列表失败:", error);
  } finally {
    processLoading.value = false;
  }
}

function openCreateProcess() {
  editingProcess.value = {
    process_name: "",
    spec_height: 18,
    spec_weight_min: undefined,
    spec_weight_max: undefined,
    ironing_temp: undefined,
    ironing_speed: undefined,
    brushing_temp: undefined,
    brushing_speed: undefined,
    brush_count: undefined,
    is_standard: false,
  };
  processDialogVisible.value = true;
}

function editProcess(row: any) {
  editingProcess.value = { ...row };
  processDialogVisible.value = true;
}

async function saveProcess() {
  if (!editingProcess.value) return;
  processSaving.value = true;
  try {
    if (editingProcess.value.process_code) {
      // 更新
      const res = await request.put(`/process/update/${editingProcess.value.process_code}`, editingProcess.value);
      if (res.data.code === 0) {
        ElMessage.success("工艺已更新");
        processDialogVisible.value = false;
        await fetchProcessList();
      }
    } else {
      // 新增
      const res = await request.post("/process/create", editingProcess.value);
      if (res.data.code === 0) {
        ElMessage.success("工艺已创建");
        processDialogVisible.value = false;
        await fetchProcessList();
      }
    }
  } catch (error) {
    console.error("保存工艺失败:", error);
  } finally {
    processSaving.value = false;
  }
}

async function toggleProcessStatus(row: any) {
  const newStatus = row.status === "启用" ? "禁用" : "启用";
  try {
    const res = await request.patch(`/process/status/${row.process_code}`, { status: newStatus });
    if (res.data.code === 0) {
      ElMessage.success(`工艺已${newStatus}`);
      await fetchProcessList();
    }
  } catch (error) {
    console.error("状态变更失败:", error);
  }
}

function processStatusType(status: string): TagType {
  const map: Record<string, TagType> = { "启用": "success", "禁用": "danger", "废弃": "info" };
  return map[status] || "info";
}

// --- 用户管理 ---
const userLoading = ref(false);
const userPage = ref(1);
const userTotal = ref(0);
const users = ref<any[]>([]);

async function fetchUserList() {
  userLoading.value = true;
  try {
    const res = await request.get("/system/user/list", {
      params: { page_no: userPage.value, page_size: 10 },
    });
    if (res.data.code === 0) {
      const data = res.data.data;
      if (data?.items) {
        users.value = data.items;
        userTotal.value = data.total || data.items.length;
      } else if (Array.isArray(data)) {
        users.value = data;
        userTotal.value = data.length;
      }
    }
  } catch (error) {
    console.error("获取用户列表失败:", error);
  } finally {
    userLoading.value = false;
  }
}

async function toggleUserStatus(row: any) {
  try {
    const res = await request.patch("/system/user/available/setting", {
      ids: [row.id],
      status: !row.status,
    });
    if (res.data.code === 0) {
      ElMessage.success(row.status ? "用户已禁用" : "用户已启用");
      await fetchUserList();
    }
  } catch (error) {
    console.error("用户状态变更失败:", error);
  }
}

// --- 工艺对比 ---
const compareLoading = ref(false);
const compareResult = ref<any[]>([]);
const compareForm = reactive({
  process_codes: [] as string[],
  spec_height: undefined as number | undefined,
});

async function doCompare() {
  if (compareForm.process_codes.length < 2) {
    ElMessage.warning("请选择至少2个工艺");
    return;
  }
  compareLoading.value = true;
  try {
    const body: Record<string, any> = { process_codes: compareForm.process_codes };
    if (compareForm.spec_height != null) body.spec_height = compareForm.spec_height;
    const res = await request.post("/recommend/compare", body);
    if (res.data.code === 0) {
      compareResult.value = res.data.data?.items || res.data.data || [];
    }
  } catch (error) {
    console.error("工艺对比失败:", error);
  } finally {
    compareLoading.value = false;
  }
}

// --- 初始化 ---
watch(currentTab, (tab) => {
  if (tab === "permissions" && users.value.length === 0) fetchUserList();
  if (tab === "compare" && allProcessCodes.value.length === 0) fetchProcessList();
});

onMounted(() => {
  fetchProcessList();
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

.tab-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}

.tab-title {
  font-size: 16px;
  font-weight: 600;
  color: #303133;
  margin: 0;
}

.pagination-wrapper {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.user-info-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.user-avatar {
  background: linear-gradient(135deg, #409eff, #337ecc);
  color: white;
  font-weight: bold;
}

.user-name {
  font-weight: 600;
  color: #303133;
}

.user-account {
  font-size: 12px;
  color: #909399;
}

.compare-form {
  background-color: #f5f7fa;
  padding: 16px;
  border-radius: 8px;
}

.text-green {
  color: #67c23a;
  font-weight: 600;
}
</style>
