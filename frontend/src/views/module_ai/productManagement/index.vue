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
        <el-form-item prop="c_pd_id" label="产品编码">
          <el-input v-model="queryFormData.c_pd_id" placeholder="请输入产品编码" clearable />
        </el-form-item>
        <el-form-item v-if="isExpand" prop="tags" label="成分">
          <el-input v-model="queryFormData.tags" placeholder="请输入成分" clearable />
        </el-form-item>
        <el-form-item v-if="isExpand" prop="c_weav_structure" label="上机组织">
          <el-input
            v-model="queryFormData.c_weav_structure"
            placeholder="请输入上机组织"
            clearable
          />
        </el-form-item>
        <!-- 查询、重置、展开/收起按钮 -->
        <el-form-item class="search-buttons">
          <el-button
            v-hasPerm="['module_ai:productManagement:query']"
            type="primary"
            icon="search"
            native-type="submit"
          >
            查询
          </el-button>
          <el-button
            v-hasPerm="['module_ai:productManagement:query']"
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
            <el-tooltip content="产品列表">
              <QuestionFilled class="w-4 h-4 mx-1" />
            </el-tooltip>
            产品列表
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
        <el-table-column label="产品编码" prop="c_pd_id" min-width="140" />
        <el-table-column label="产品名称" prop="n_pdname" min-width="140" />
        <el-table-column label="克重" prop="n_weight" min-width="140" />
        <el-table-column label="成分" prop="c_en_component" min-width="140" />
        <el-table-column label="缩水率" prop="n_shrinkage" min-width="140" />
        <el-table-column label="后处理" prop="n_finish" min-width="140" />
        <el-table-column label="门幅" prop="n_po_width" min-width="140" />
        <el-table-column label="上机组织" prop="c_weav_structure" min-width="140" />
        <OperationColumn :list-data-length="pageTableData?.length || 0">
          <template #default="scope">
            <div class="flex">
              <el-button
                v-hasPerm="['module_application:job:detail']"
                type="info"
                size="small"
                link
                icon="document"
                @click="handleOpen('detail', scope.row.id, scope.row.c_pd_id)"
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

import AICUSTOMERAPI, { JobTable, JobPageQuery } from "@/api/module_ai/product";
import "vue3-cron-plus/dist/index.css"; // 引入样式
import OperationColumn from "@/components/OperationColumn/index.vue";
import axios from "axios";
import { useRouter } from "vue-router";
import request from "@/utils/request";

const router = useRouter();

const queryFormRef = ref();
const total = ref(0);
const selectIds = ref<number[]>([]);
const loading = ref(false);

const isExpand = ref(false);
const isExpandable = ref(true);

// 分页表单
const pageTableData = ref<JobTable[]>([]);

// 导出弹窗显示状态 & 选中行
const selectionRows = ref<JobTable[]>([]);

// 详情表单
async function handleOpen(type: string, id: number, c_pd_id: string) {
  if (type === "detail") {
    // 详情跳转
    router.push({
      path: "/ai/productDetails",
      query: {
        id: id, // 传递参数
        c_pd_id: c_pd_id,
      },
    });
  }
}

// 分页查询参数
const queryFormData = reactive<JobPageQuery>({
  page_no: 1,
  page_size: 10,
  c_pd_id: undefined,
  tags: undefined,
  c_weav_structure: undefined,
});

// 加载表格数据
async function loadingData() {
  loading.value = true;
  try {
    // 构建查询参数
    const queryParams: string[] = [];
    queryParams.push(`page_no=${queryFormData.page_no}`);
    queryParams.push(`page_size=${queryFormData.page_size}`);

    if (queryFormData.c_pd_id) {
      queryParams.push(`c_pd_id=${queryFormData.c_pd_id}`);
    }

    if (queryFormData.tags) {
      queryParams.push(`tags=${queryFormData.tags}`);
    }

    if (queryFormData.c_weav_structure) {
      queryParams.push(`c_weav_structure=${queryFormData.c_weav_structure}`);
    }

    const queryString = queryParams.join("&");
    const response = await request.get(`/marketing/product/list?${queryString}`);

    // 根据实际API响应结构调整数据提取方式
    if (response && response.data && response.data.data && response.data.data.items) {
      pageTableData.value = response.data.data.items;
    } else {
      pageTableData.value = []; // 确保即使没有数据也设置为空数组
    }

    // 正确地从嵌套的data对象中提取total值
    total.value = response.data.data?.total || 0;
  } catch (error: any) {
    console.error(error);
    // 发生错误时清空数据，避免显示旧数据
    pageTableData.value = [];
    total.value = 0;
  } finally {
    loading.value = false;
  }
}

// 查询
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
});
</script>

<style lang="scss" scoped></style>
