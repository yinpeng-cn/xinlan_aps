<!-- 定时任务 -->
<template>
  <div class="app-container">
    <!-- 搜索区域 -->
    <div class="search-container">
      <el-form
        ref="queryFormRef"
        :model="queryFormData"
        :inline="true"
        label-suffix=":"
        @submit.prevent="handleQuery"
      >
        <el-form-item prop="name" label="客户名称">
          <el-input v-model="queryFormData.name" placeholder="请输入客户名称" clearable />
        </el-form-item>
        <el-form-item v-if="isExpand" prop="continent" label="州">
          <el-select
            v-model="queryFormData.continent"
            placeholder="请选择"
            clearable
            style="width: 167.5px"
          >
            <el-option value="亚洲" label="亚洲" />
            <el-option value="欧洲" label="欧洲" />
            <el-option value="非洲" label="非洲" />
            <el-option value="美洲" label="美洲" />
            <el-option value="大洋洲" label="大洋洲" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="isExpand" prop="country" label="国家">
          <el-select
            v-model="queryFormData.country"
            @change="handleCountryChange"
            placeholder="请选择"
            clearable
            style="width: 167.5px"
          >
            <el-option
              v-for="(item, index) in countryOptions"
              :value="item.name"
              :label="item.name"
              :key="index"
            />
          </el-select>
        </el-form-item>
        <!-- <el-form-item v-if="isExpand" prop="region" label="地区">
          <el-select
            multiple
            collapse-tags
            v-model="queryFormData.region"
            placeholder="请选择"
            clearable
            style="width: 167.5px"
          >
            <el-option
              v-for="(item, index) in regionOptions"
              :value="item.name"
              :label="item.name"
              :key="index"
            />
          </el-select>
        </el-form-item> -->
        <!-- 查询、重置、展开/收起按钮 -->
        <el-form-item class="search-buttons">
          <el-button
            v-hasPerm="['module_ai:customerManagement:query']"
            type="primary"
            icon="search"
            native-type="submit"
          >
            查询
          </el-button>
          <el-button
            v-hasPerm="['module_ai:customerManagement:query']"
            icon="refresh"
            @click="handleResetQuery"
          >
            重置
          </el-button>
          <!-- 展开/收起 -->
          <template v-if="isExpandable">
            <el-link class="ml-3" type="primary" underline="never" @click="isExpand = !isExpand">
              {{ isExpand ? "收起" : "展开" }}
              <el-icon>
                <template v-if="isExpand">
                  <ArrowUp />
                </template>
                <template v-else>
                  <ArrowDown />
                </template>
              </el-icon>
            </el-link>
          </template>
        </el-form-item>
      </el-form>
    </div>

    <!-- 内容区域 -->
    <el-card class="data-table">
      <template #header>
        <div class="card-header">
          <span>
            <el-tooltip content="客户列表">
              <QuestionFilled class="w-4 h-4 mx-1" />
            </el-tooltip>
            客户列表
          </span>
        </div>
      </template>

      <!-- 表格区域：系统配置列表 -->
      <el-table
        ref="dataTableRef"
        v-loading="loading"
        :data="pageTableData"
        class="data-table__content"
        highlight-current-row
        height="450"
        max-height="450"
        border
        stripe
        @selection-change="handleSelectionChange"
      >
        <template #empty>
          <el-empty :image-size="80" description="暂无数据" />
        </template>
        <!-- <el-table-column type="selection" align="center" min-width="55" /> -->
        <el-table-column type="index" fixed label="序号" min-width="60">
          <template #default="scope">
            {{ (queryFormData.page_no - 1) * queryFormData.page_size + scope.$index + 1 }}
          </template>
        </el-table-column>
        <el-table-column label="客户名称" prop="name" min-width="140" />
        <el-table-column label="客户简称" prop="abbreviation" min-width="140" />
        <el-table-column label="所属洲" prop="continent" min-width="140" />
        <el-table-column label="国家/地区" prop="country" min-width="140" />
        <!-- <el-table-column label="地区" prop="region" min-width="140" /> -->
        <OperationColumn :list-data-length="pageTableData.length">
          <template #default="scope">
            <div class="flex">
              <el-button
                v-hasPerm="['module_application:job:detail']"
                type="info"
                size="small"
                link
                icon="document"
                @click="handleOpen('detail', scope.row.customer_id)"
              >
                详情
              </el-button>
            </div>
          </template>
        </OperationColumn>
      </el-table>

      <!-- 分页区域 -->
      <template #footer>
        <pagination
          v-model:total="total"
          v-model:page="queryFormData.page_no"
          v-model:limit="queryFormData.page_size"
          @pagination="loadingData"
        />
      </template>
    </el-card>
  </div>
</template>

<script lang="ts" setup>
defineOptions({
  name: "Job",
  inheritAttrs: false,
});

import AICUSTOMERAPI, { JobTable, JobPageQuery } from "@/api/module_ai/customer";
import "vue3-cron-plus/dist/index.css"; // 引入样式
import OperationColumn from "@/components/OperationColumn/index.vue";
//  import request from "request";
import { useRouter } from "vue-router"; // 1. 引入 useRoute
import request from "@/utils/request"; //引入请求头
const router = useRouter(); // 2. 获取 router 实例

const queryFormRef = ref();
const total = ref(0);
const selectIds = ref<number[]>([]);
const loading = ref(false);

const isExpand = ref(false);
const isExpandable = ref(true);

// 2. 国家列表数据源
const countryOptions = ref<Array<{name: string}>>([]);
// 地区数据源
const regionOptions = ref([]);

// 3. 加载国家数据
async function loadCountries() {
  try {
    const res = await request.get("/marketing/filter/countries");
    countryOptions.value = res.data.data;
  } catch (err) {
    console.error("加载国家数据失败", err);
  }
}

async function handleCountryChange(value: string) {
  try {
    const res = await request.post(`/marketing/filter/regions`, {
      country_names: [value],
    });

    regionOptions.value = res.data.data;
  } catch (err) {
    console.error("加载地区数据失败", err);
  }
}

// 分页表单
const pageTableData = ref<JobTable[]>([]);

// 导出弹窗显示状态 & 选中行
const selectionRows = ref<JobTable[]>([]);

// 详情表单
async function handleOpen(type: string, id: number) {
  console.log(id);
  if (type === "detail") {
    // 详情跳转
    router.push({
      path: "/ai/customerDetails",
      query: {
        id: id,
      },
    });
  }
}

// 分页查询参数
const queryFormData = reactive<JobPageQuery>({
  page_no: 1,
  page_size: 10,
  name: undefined,
  country: undefined,
  continent: undefined,
  region: undefined,
});

// 加载表格数据
async function loadingData() {
  loading.value = true;
  try {
    // 构建查询参数数组
    let paramsList: string[] = [];

    // 修正：每个条件使用对应的字段名
    if (queryFormData.name) {
      paramsList.push(`name=${queryFormData.name}`);
    }
    if (queryFormData.country) {
      paramsList.push(`country=${queryFormData.country}`);
    }
    if (queryFormData.continent) {
      paramsList.push(`continent=${queryFormData.continent}`);
    }
    if (queryFormData.region) {
      paramsList.push(`region=${queryFormData.region}`);
    }

    // 构建URL - 添加分页参数
    let url = `/marketing/predictions/customers?page_no=${queryFormData.page_no}&page_size=${queryFormData.page_size}`;

    // 如果有查询条件，添加到URL
    if (paramsList.length > 0) {
      url += "&" + paramsList.join("&");
    }

    // 发送请求
    const response = await request.get(url);

    // 从响应中获取数据
    // 根据你的返回格式，直接使用response.data
    pageTableData.value = response.data.items; // items在根层级
    total.value = response.data.total; // total也在根层级

    console.log("分页数据:", {
      page: response.data.page_no,
      size: response.data.page_size,
      total: response.data.total,
      hasNext: response.data.has_next,
      itemCount: response.data.items.length,
    });
  } catch (error: any) {
    console.error("加载数据失败:", error);
    // 可以添加错误提示
    ElMessage.error("加载数据失败: " + (error.message || "未知错误"));
  } finally {
    loading.value = false;
  }
}

// 查询（重置页码后获取数据）
async function handleQuery() {
  queryFormData.page_no = 1;
  loadingData();
}

// 重置查询
async function handleResetQuery() {
  queryFormRef.value.resetFields();
  queryFormData.page_no = 1;
  loadingData();
}

// 行复选框选中项变化
async function handleSelectionChange(selection: any) {
  selectIds.value = selection.map((item: any) => item.id);
  selectionRows.value = selection;
}

onMounted(async () => {
  // 加载表格数据
  loadingData();
  loadCountries();
});
</script>

<style lang="scss" scoped></style>
