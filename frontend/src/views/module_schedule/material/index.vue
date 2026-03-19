<!-- 物料协同与预警 -->
<template>
  <div class="app-container">
    <div class="page-header">
      <h2 class="page-title">物料协同与预警</h2>
      <el-button @click="refreshData" :loading="loading">
        <el-icon><Refresh /></el-icon>刷新库存
      </el-button>
    </div>

    <el-row :gutter="16">
      <!-- 缺料预警清单 -->
      <el-col :span="16">
        <el-card>
          <template #header>
            <div class="card-header">
              <span class="card-title">物料缺料预警清单</span>
              <el-tag type="danger" v-if="filteredAlerts.length">{{ filteredAlerts.length }} 条预警</el-tag>
            </div>
          </template>

          <!-- 搜索区 -->
          <el-form :inline="true" :model="searchForm" class="search-form">
            <el-form-item label="订单号">
              <el-input v-model="searchForm.orderNo" placeholder="请输入订单号" clearable style="width:140px" />
            </el-form-item>
            <el-form-item label="产品">
              <el-input v-model="searchForm.product" placeholder="请输入产品" clearable style="width:120px" />
            </el-form-item>
            <el-form-item label="物料">
              <el-input v-model="searchForm.material" placeholder="请输入物料" clearable style="width:120px" />
            </el-form-item>
              <el-form-item label="缺口">
                <el-select v-model="searchForm.gapType" placeholder="全部" clearable style="width:100px">
                  <el-option label="大于10" value="large" />
                  <el-option label="小于等于10" value="small" />
                </el-select>
              </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="searchAlerts">搜索</el-button>
              <el-button @click="resetAlerts">重置</el-button>
            </el-form-item>
          </el-form>

          <el-table :data="pagedAlerts" v-loading="loading" stripe>
            <el-table-column prop="orderNo" label="订单号" min-width="110" />
            <el-table-column prop="product" label="产品" min-width="100" />
            <el-table-column prop="material" label="所需物料" min-width="120" />
            <el-table-column prop="required" label="需求" align="right" width="80" />
            <el-table-column prop="available" label="可用" align="right" width="80">
              <template #default="{ row }">
                <span :class="{ 'text-danger': row.gap > 0 }">{{ row.available }}</span>
              </template>
            </el-table-column>
              <el-table-column label="缺口" align="right" width="80">
                <template #default="{ row }">
                  <span class="text-danger font-bold">
                    {{ row.gap ? row.gap.toFixed(2) : '0.00' }}
                  </span>
                </template>
              </el-table-column>
            <el-table-column prop="etaDate" label="预计齐套日" width="115">
              <template #default="{ row }">{{ row.etaDate || '待定' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="100" align="center">
              <template #default="{ row }">
                <el-button type="primary" link size="small" @click="postponeByMaterial(row)">推迟排程</el-button>
              </template>
            </el-table-column>
          </el-table>

          <!-- 分页 -->
          <div class="pagination-wrap">
            <el-pagination
              v-model:current-page="pagination.page"
              v-model:page-size="pagination.limit"
              :page-sizes="[10, 20, 50]"
              :total="filteredAlerts.length"
              layout="total, sizes, prev, pager, next, jumper"
              @size-change="onSizeChange"
              @current-change="onPageChange"
            />
          </div>
        </el-card>
      </el-col>

      <!-- MRP展望列表 -->
      <el-col :span="8">
        <el-card style="height:100%">
          <template #header>
            <span class="card-title">物料需求展望 (MRP)</span>
          </template>
          <div class="mrp-list" v-loading="forecastLoading">
            <div v-for="(item, idx) in forecast" :key="idx" class="mrp-item">
              <div class="mrp-top">
                <span class="mrp-name">{{ item.material }}</span>
                <span class="mrp-date">{{ item.etaDate || '' }}</span>
              </div>
              <div class="mrp-bottom">
                <span class="mrp-stock">库存: {{ item.current_stock }}</span>
                <span class="mrp-safety">安全: {{ item.safety_stock }}</span>
                <span :class="item.shortage > 0 ? 'mrp-shortage danger' : 'mrp-shortage ok'">
                  {{ item.shortage > 0 ? `缺口: ${item.shortage}` : '库存充足' }}
                </span>
              </div>
              <div class="mrp-bar-wrap">
                <div
                  class="mrp-bar"
                  :class="item.shortage > 0 ? 'bar-danger' : 'bar-ok'"
                  :style="{ width: Math.min(100, item.shortage > 0 ? (item.shortage / (item.safety_stock || 1)) * 100 : 100) + '%' }"
                ></div>
              </div>
            </div>
            <div v-if="forecast.length === 0 && !forecastLoading" class="empty-tip">暂无物料展望数据</div>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onActivated } from "vue";
import { Refresh } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { getMaterialAlerts, getMaterialForecast } from "@/api/module_schedule";

defineOptions({ name: "ScheduleMaterial", inheritAttrs: false });

const alerts = ref<any[]>([]);
const forecast = ref<any[]>([]);
const loading = ref(false);
const forecastLoading = ref(false);

// 搜索条件
const searchForm = reactive({
  orderNo: "",
  product: "",
  material: "",
  gapType: "",
});

// 分页
const pagination = reactive({
  page: 1,
  limit: 10,
});

// 筛选后的预警
const filteredAlerts = computed(() => {
  return alerts.value.filter((a) => {
    if (searchForm.orderNo && !a.orderNo?.includes(searchForm.orderNo)) return false;
    if (searchForm.product && !a.product?.includes(searchForm.product)) return false;
    if (searchForm.material && !a.material?.includes(searchForm.material)) return false;
    if (searchForm.gapType) {
      if (searchForm.gapType === "large" && a.gap <= 10) return false;
      if (searchForm.gapType === "small" && a.gap > 10) return false;
    }
    return true;
  });
});

// 分页后的预警
const pagedAlerts = computed(() => {
  const start = (pagination.page - 1) * pagination.limit;
  const end = start + pagination.limit;
  return filteredAlerts.value.slice(start, end);
});

const fetchData = async () => {
  loading.value = true;
  forecastLoading.value = true;
  try {
    const [alertsRes, forecastRes] = await Promise.all([getMaterialAlerts(), getMaterialForecast()]);
    if (alertsRes.data?.data) alerts.value = alertsRes.data.data;
    if (forecastRes.data?.data) forecast.value = forecastRes.data.data;
  } catch (error) {
    console.error("获取物料数据失败:", error);
  } finally {
    loading.value = false;
    forecastLoading.value = false;
  }
};

const refreshData = () => { fetchData(); };

const postponeByMaterial = (alert: any) => {
  ElMessage.info(`已标记订单 ${alert.orderNo} 推迟排程，等待物料 ${alert.material} 到货`);
};

// 搜索/重置
const searchAlerts = () => {
  pagination.page = 1;
};

const resetAlerts = () => {
  searchForm.orderNo = "";
  searchForm.product = "";
  searchForm.material = "";
  searchForm.gapType = "";
  pagination.page = 1;
};

// 分页事件
const onSizeChange = (size: number) => {
  pagination.limit = size;
  pagination.page = 1;
};

const onPageChange = (page: number) => {
  pagination.page = page;
};

onMounted(() => { fetchData(); });
onActivated(() => { fetchData(); });
</script>

<style scoped lang="scss">
.page-header {
  display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px;
  .page-title { font-size: 22px; font-weight: bold; color: #303133; margin: 0; }
}
.card-title { font-size: 15px; font-weight: 600; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
.text-danger { color: #f56c6c; }
.font-bold { font-weight: bold; }

.search-form {
  margin-bottom: 16px;
  padding: 12px 16px;
  background: #f8f9fb;
  border-radius: 8px;
}

.pagination-wrap {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

.mrp-list {
  max-height: 500px; overflow-y: auto;
  .mrp-item {
    padding: 12px 0; border-bottom: 1px solid #f0f2f5;
    &:last-child { border-bottom: none; }
    .mrp-top { display: flex; justify-content: space-between; margin-bottom: 4px;
      .mrp-name { font-weight: 500; font-size: 13px; color: #303133; }
      .mrp-date { font-size: 11px; color: #909399; }
    }
    .mrp-bottom { display: flex; gap: 12px; font-size: 12px; color: #606266; margin-bottom: 6px;
      .mrp-shortage { &.danger { color: #f56c6c; font-weight: bold; } &.ok { color: #67c23a; } }
    }
    .mrp-bar-wrap { height: 4px; background: #ebeef5; border-radius: 2px; overflow: hidden;
      .mrp-bar { height: 100%; border-radius: 2px; transition: width 0.3s;
        &.bar-danger { background: #f56c6c; } &.bar-ok { background: #67c23a; }
      }
    }
  }
  .empty-tip { text-align: center; color: #c0c4cc; padding: 30px; }
}
</style>
