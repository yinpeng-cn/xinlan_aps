<template>
  <div class="product-center">
    <div class="page-header">
      <div>
        <h2>📦 产品中心</h2>
        <p class="text-muted">当前租户 · 已授权产品模块概览</p>
      </div>
      <el-radio-group v-model="viewMode" size="small">
        <el-radio-button value="table"><el-icon><Grid /></el-icon> 表格</el-radio-button>
        <el-radio-button value="card"><el-icon><Monitor /></el-icon> 卡片</el-radio-button>
      </el-radio-group>
    </div>

    <!-- 表格视图 -->
    <el-card v-if="viewMode === 'table'" shadow="never" class="main-card">
      <template #header>
        <div class="card-toolbar">
          <div>
            <el-button size="small" type="danger" plain @click="batchToggle('disable')">批量停用</el-button>
            <el-button size="small" type="success" plain @click="batchToggle('enable')">批量启用</el-button>
          </div>
          <el-input v-model="searchKeyword" placeholder="搜索产品..." style="width:200px" size="small" clearable>
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
        </div>
      </template>
      <el-table :data="filteredProducts" border stripe @selection-change="onSelectionChange">
        <el-table-column type="selection" width="40" />
        <el-table-column label="产品编码" width="140">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ row.code }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="产品名称" min-width="200">
          <template #default="{ row }">
            <div class="product-cell">
              <el-icon :size="20" :color="row.status === 'active' ? '#1a73e8' : '#999'"><component :is="row.icon" /></el-icon>
              <div>
                <strong>{{ row.name }}</strong>
                <div class="desc">{{ row.description }}</div>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="授权状态" width="120">
          <template #default="{ row }">
            <el-tag v-if="row.status === 'active'" type="success" size="small">已授权</el-tag>
            <el-tag v-else-if="row.status === 'trial'" type="warning" size="small">试用中</el-tag>
            <el-tag v-else type="info" size="small">未授权</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="packageVersion" label="定制包版本" width="130" />
        <el-table-column prop="lastActive" label="最后活跃" width="120" />
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="primary" @click="enterProduct(row)">进入</el-button>
            <el-button size="small" @click="showPackage(row)">定制包</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="table-footer">
        <span class="text-muted">共 <strong>{{ products.length }}</strong> 个产品</span>
        <el-pagination v-model:current-page="currentPage" :page-size="pageSize" :total="products.length" small background layout="prev, pager, next" />
      </div>
    </el-card>

    <!-- 卡片视图 -->
    <el-row v-else :gutter="16">
      <el-col v-for="p in filteredProducts" :key="p.code" :xs="24" :sm="12" :md="8" :lg="6" style="margin-bottom:16px">
        <el-card shadow="hover" :body-style="{ padding: '16px' }" class="product-card" @click="enterProduct(p)">
          <div class="card-top">
            <el-icon :size="28" :color="p.status === 'active' ? '#1a73e8' : '#999'"><component :is="p.icon" /></el-icon>
            <el-tag v-if="p.status === 'active'" type="success" size="small">已授权</el-tag>
            <el-tag v-else-if="p.status === 'trial'" type="warning" size="small">试用中</el-tag>
            <el-tag v-else type="info" size="small">未授权</el-tag>
          </div>
          <h4>{{ p.name }}</h4>
          <p class="desc">{{ p.description }}</p>
          <div class="meta-row">
            <span><el-icon><Coin /></el-icon> {{ p.packageVersion }}</span>
            <span><el-icon><Clock /></el-icon> {{ p.lastActive }}</span>
          </div>
          <el-divider style="margin:12px 0" />
          <div class="card-actions">
            <el-button size="small" type="primary" @click.stop="enterProduct(p)">进入产品</el-button>
            <el-button size="small" @click.stop="showPackage(p)">定制包</el-button>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { Search, Grid, Monitor, Coin, Clock } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { useRouter } from "vue-router";

defineOptions({ name: "ProductCenter" });

const router = useRouter();
const viewMode = ref<"table" | "card">("table");
const searchKeyword = ref("");
const currentPage = ref(1);
const pageSize = ref(10);
const selectedProducts = ref<any[]>([]);

const products = ref([
  { code: "dyeing", name: "印染能效优化", icon: "Bolt", status: "active", packageVersion: "v2.3.1", lastActive: "2025-03-21", description: "工艺推荐+实时监控+能耗优化" },
  { code: "scheduling", name: "智能排产", icon: "TrendCharts", status: "active", packageVersion: "v1.4.0", lastActive: "2025-03-20", description: "工单排程+甘特图+动态重排" },
  { code: "print_design", name: "印花自动生成", icon: "MagicStick", status: "inactive", packageVersion: "—", lastActive: "2025-03-15", description: "AI图案生成+PLM集成" },
  { code: "quality_analysis", name: "质量分析", icon: "DataAnalysis", status: "trial", packageVersion: "v0.5.0", lastActive: "2025-03-18", description: "缺陷检测+SPC控制图" },
  { code: "warehouse_opt", name: "仓储路径优化", icon: "Box", status: "inactive", packageVersion: "—", lastActive: "2025-03-10", description: "智能拣货+路径规划" },
  { code: "equipment_health", name: "设备健康预测", icon: "Microphone", status: "trial", packageVersion: "v0.9.0", lastActive: "2025-03-19", description: "故障预测+维护建议" },
]);

const filteredProducts = computed(() => {
  let list = products.value;
  if (searchKeyword.value) {
    const kw = searchKeyword.value.toLowerCase();
    list = list.filter(p => p.name.toLowerCase().includes(kw) || p.code.toLowerCase().includes(kw));
  }
  const start = (currentPage.value - 1) * pageSize.value;
  return list.slice(start, start + pageSize.value);
});

function onSelectionChange(val: any[]) {
  selectedProducts.value = val;
}

function batchToggle(action: "enable" | "disable") {
  if (selectedProducts.value.length === 0) {
    ElMessage.warning("请先选择产品");
    return;
  }
  selectedProducts.value.forEach(p => {
    if (action === "enable") p.status = "active";
    else if (p.status === "active") p.status = "inactive";
  });
  ElMessage.success(`已${action === "enable" ? "启用" : "停用"} ${selectedProducts.value.length} 个产品`);
}

function enterProduct(product: any) {
  if (product.code === "dyeing") router.push("/productization/energy");
  else if (product.code === "scheduling") router.push("/productization/scheduling");
  else ElMessage.info(`${product.name} 功能开发中`);
}

function showPackage(product: any) {
  router.push("/productization/package");
}
</script>

<style scoped lang="scss">
.product-center {
  padding: 8px 0;
}
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 16px;
  h2 { margin: 0 0 4px; font-weight: 700; }
  .text-muted { margin: 0; font-size: 13px; color: #999; }
}
.main-card { border-radius: 8px; }
.card-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.product-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  .desc { font-size: 12px; color: #999; }
}
.table-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 0 0;
}
.product-card {
  cursor: pointer;
  transition: transform .2s, box-shadow .2s;
  &:hover { transform: translateY(-2px); }
  .card-top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    margin-bottom: 12px;
  }
  h4 { margin: 0 0 8px; font-weight: 600; }
  .desc { font-size: 13px; color: #999; margin: 0 0 12px; }
  .meta-row {
    display: flex;
    gap: 12px;
    font-size: 12px;
    color: #999;
    span { display: flex; align-items: center; gap: 4px; }
  }
  .card-actions {
    display: flex;
    gap: 8px;
  }
}
</style>
