<template>
  <div class="app-container">
    <!-- 筛选区域容器 -->
    <el-card shadow="hover" class="filter-card">
      <el-form :inline="true" :model="form" class="filter-form">
        <!-- 1. 国家选择 -->
        <el-form-item label="国家">
          <el-select
            v-model="form.country"
            placeholder="请选择国家"
            clearable
            filterable
            @change="handleCountryChange"
            @clear="handleCountryClear"
            style="width: 200px"
          >
            <el-option
              v-for="item in countryOptions"
              :key="item.n_country_id"
              :label="item.name"
              :value="item.name"
            />
          </el-select>
        </el-form-item>

        <!-- 2. 地区选择 (多选) -->
        <el-form-item label="地区">
          <el-select
            v-model="form.region"
            placeholder="请选择地区"
            multiple
            collapse-tags
            collapse-tags-tooltip
            clearable
            filterable
            :disabled="!form.country"
            @change="handleRegionChange"
            style="width: 200px"
          >
            <el-option
              v-for="item in regionOptions"
              :key="item.n_country_area"
              :label="item.name"
              :value="item.name"
            />
          </el-select>
        </el-form-item>

        <!-- 3. 客户名称 (远程搜索) -->
        <el-form-item label="客户名称">
          <el-select
            v-model="form.customer"
            placeholder="请输入客户名称搜索"
            clearable
            filterable
            remote
            :remote-method="handleCustomerRemoteSearch"
            :loading="customerLoading"
            @focus="handleCustomerFocus"
            @change="handleCustomerChange"
            style="width: 240px"
          >
            <el-option
              v-for="item in customerOptions"
              :key="item.customer_id"
              :label="item.name"
              :value="item.customer_id"
            >
              <span style="float: left">{{ item.name }}</span>
              <span style="float: right; color: #8492a6; font-size: 13px; margin-left: 10px">
                {{ item.abbreviation || "" }}
              </span>
            </el-option>
          </el-select>
        </el-form-item>

        <!-- 4. 时间范围 -->
        <el-form-item label="时间范围">
          <el-select v-model="form.timeRange" placeholder="请选择" style="width: 120px">
            <el-option label="近一年" value="1year" />
            <el-option label="近半年" value="6months" />
            <el-option label="近二年" value="24months" />
          </el-select>
        </el-form-item>

        <!-- 按钮组 -->
        <el-form-item>
          <el-button type="primary" @click="handleSearch">查询</el-button>
          <el-button @click="handleReset">一键清空</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 结果展示区域 - 左右布局 -->
    <el-card shadow="hover" class="result-card">
      <h3>热门产品统计分析</h3>

      <!-- 左右布局容器 -->
      <div class="result-container">
        <!-- 表格展示 (左侧) -->
        <div class="table-container">
          <el-table :data="tableData" border style="height: 100%">
            <el-table-column prop="region" label="国家/地区" width="150" />
            <el-table-column prop="product" label="产品编码" width="150" />
            <el-table-column prop="sales" label="销售额(元)" width="150">
              <template #default="{ row }">
                {{ formatCurrency(row.sales) }}
              </template>
            </el-table-column>
            <el-table-column prop="avgOrderAmount" label="平均订单金额" width="150">
              <template #default="{ row }">
                {{ formatCurrency(row.avgOrderAmount) }}
              </template>
            </el-table-column>
            <el-table-column prop="growthRate" label="同比增长" width="150">
              <template #default="{ row }">
                {{ formatGrowthRate(row.growthRate) }}
              </template>
            </el-table-column>
            <el-table-column prop="customerName" label="客户名称" width="150" />
          </el-table>
        </div>

        <!-- 图表展示 (右侧) -->
        <div class="chart-container">
          <div ref="chartRef" style="width: 100%; height: 100%"></div>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted, watch, onUnmounted } from "vue";
import request from "@/utils/request";
import { ElMessage } from "element-plus";
import * as echarts from "echarts";

// --- 类型定义 ---
interface CountryItem {
  name: string;
  n_country_id: string;
}
interface RegionItem {
  name: string;
  n_country_area: string;
}
interface CustomerItem {
  customer_id: string;
  name: string;
  abbreviation: string | null;
}
interface IndicatorItem {
  country_region: string;
  top_product_id: string;
  top_product_sales: number;
  avg_order_amount: number;
  sales_growth_rate: number;
}

// --- 响应式数据 ---
const form = reactive({
  country: "",
  region: [] as string[],
  customer: "", // 存储选中的 customer_id
  timeRange: "1year",
});

const countryOptions = ref<CountryItem[]>([]);
const regionOptions = ref<RegionItem[]>([]);
const customerOptions = ref<CustomerItem[]>([]);
const customerLoading = ref(false);

// 图表和表格数据
const chartData = ref<IndicatorItem[]>([]);
const tableData = ref<any[]>([]);
const chartRef = ref<HTMLElement | null>(null);
let chartInstance: echarts.ECharts | null = null;

// --- 初始化数据 ---
async function initData() {
  await fetchCountries();

  // 默认选中中国
  const defaultCountry = "中国";
  const exists = countryOptions.value.some((c) => c.name === defaultCountry);

  if (exists) {
    form.country = defaultCountry;
    await fetchRegions(defaultCountry);
  }
}

// --- API 方法 ---

// 1. 获取国家
async function fetchCountries() {
  try {
    const res = await request.get("/marketing/filter/countries");
    if (res.data.code === 0) {
      countryOptions.value = res.data.data || [];
    }
  } catch (error) {
    console.error("获取国家失败:", error);
  }
}

// 2. 获取地区
async function fetchRegions(countryName: string) {
  try {
    const res = await request.post("/marketing/filter/regions", {
      country_names: [countryName],
    });
    if (res.data.code === 0) {
      regionOptions.value = res.data.data || [];
    }
  } catch (error) {
    console.error("获取地区失败:", error);
  }
}

// 3. 获取客户列表 (仅供输入框触发)
async function fetchCustomers(keyword: string = "") {
  customerLoading.value = true;
  try {
    const queryParams = {
      page_no: 1,
      page_size: 100, // 限制下拉显示数量
      name: keyword || undefined,
      // 始终带上当前选中的国家和地区
      country: form.country || undefined,
      region: form.region.length ? form.region.join(",") : undefined,
    };

    const res = await request.get("/marketing/predictions/customers", {
      params: queryParams,
    });

    if (res.data.code === 0) {
      customerOptions.value = res.data.items || [];
    }
  } catch (error) {
    console.error("获取客户失败:", error);
  } finally {
    customerLoading.value = false;
  }
}

// 4. 获取指标分析数据
async function fetchIndicatorsData() {
  // 时间范围映射
  const timeRangeMap: Record<string, string> = {
    "1year": "one_year",
    "6months": "half_year",
    "3months": "two_years",
  };
  const backendTimeRange = timeRangeMap[form.timeRange] || "one_year";

  // 根据 customer_id 查找客户名称
  let customerName = "";
  if (form.customer) {
    const selectedCustomer = customerOptions.value.find(
      (item) => item.customer_id === form.customer
    );
    customerName = selectedCustomer?.name || "";
  }

  try {
    const res = await request.post("/marketing/analysis/indicators", {
      customer_name_keyword: customerName,
      country_names: form.country ? [form.country] : [],
      region_names: form.region,
      time_range: backendTimeRange,
    });

    if (res.data.code === 0) {
      chartData.value = res.data.data.items || [];
      convertToTableData(res.data.data.items);
      updateChart();
    } else {
      ElMessage.error(res.data.msg || "获取数据失败");
      chartData.value = [];
      tableData.value = [];
    }
  } catch (error) {
    console.error("获取指标数据失败:", error);
    ElMessage.error("获取数据失败");
    chartData.value = [];
    tableData.value = [];
  }
}

// --- 数据转换 ---
function convertToTableData(items: IndicatorItem[]) {
  if (items.length === 0) {
    tableData.value = [];
    return;
  }

  const data = items.map((item) => {
    const region = item.country_region.split(">").pop() || "";
    return {
      region: region,
      product: item.top_product_id,
      sales: item.top_product_sales,
      avgOrderAmount: item.avg_order_amount,
      growthRate: item.sales_growth_rate,
      customerName: "", // 客户名称在示例数据中没有，可以后续补充
    };
  });

  tableData.value = data;
}

// --- 图表初始化 ---
function initChart() {
  if (chartRef.value) {
    chartInstance = echarts.init(chartRef.value);
    setupChartOptions();

    // 窗口大小变化时重新渲染图表
    window.addEventListener("resize", () => {
      chartInstance?.resize();
    });
  }
}

function setupChartOptions() {
  if (!chartInstance) return;

  // 如果数据为空，清空图表
  if (chartData.value.length === 0) {
    chartInstance.clear();
    return;
  }

  // 准备数据用于环形图
  const seriesData = chartData.value.map((item) => ({
    name: item.top_product_id,
    value: item.top_product_sales,
    region: item.country_region.split(">").pop() || "",
  }));

  // 按地区分组数据
  const regionMap = new Map<string, number>();
  chartData.value.forEach((item) => {
    const region = item.country_region.split(">").pop() || "其他";
    regionMap.set(region, (regionMap.get(region) || 0) + item.top_product_sales);
  });

  // 将Map转换为数组用于环形图的外环
  const outerData = Array.from(regionMap).map(([name, value]) => ({
    name: name,
    value: value,
  }));

  // 构建图表配置
  const option = {
    title: {
      text: "热门产品分布",
      left: "center",
      top: "center",
    },
    tooltip: {
      trigger: "item",
      formatter: (params: any) => {
        if (params.seriesIndex === 0) {
          return `${params.seriesName}<br/>${params.name}: ${params.value.toLocaleString()}元`;
        } else {
          return `${params.seriesName}<br/>${params.name}: ${params.value.toLocaleString()}元`;
        }
      },
    },
    legend: {
      orient: "vertical",
      left: "left",
      data: chartData.value.map((item) => item.top_product_id),
      formatter: (name: string) => {
        const item = chartData.value.find((i) => i.top_product_id === name);
        return item ? `${name} (${item.top_product_sales.toLocaleString()})` : name;
      },
    },
    series: [
      {
        name: "产品",
        type: "pie",
        radius: ["40%", "60%"],
        center: ["50%", "50%"],
        data: seriesData,
        label: {
          show: false,
        },
        emphasis: {
          label: {
            show: true,
            fontSize: "18",
            fontWeight: "bold",
          },
        },
      },
      {
        name: "地区",
        type: "pie",
        radius: ["70%", "80%"],
        center: ["50%", "50%"],
        data: outerData,
        // ★ 优化标签：放在外部、自动避让、添加引导线
        label: {
          show: true,
          position: 'outside',          // 标签放在扇区外部
          formatter: "{b}",              // 只显示地区名称（去掉百分比）
          avoidLabelOverlap: true,       // 自动避免重叠
        },
        labelLine: {
          length: 10,                    // 引导线第一段长度
          length2: 10,                   // 引导线第二段长度
          smooth: true,                   // 平滑曲线
        },
        itemStyle: {
          borderColor: "#fff",
          borderWidth: 2,
        },
      },
    ],
  };

  chartInstance.setOption(option);
}

function updateChart() {
  if (chartInstance) {
    setupChartOptions();
  }
}

// --- 事件处理 ---

// 国家改变 -> 加载地区 -> 清空客户选项
function handleCountryChange(val: string) {
  form.region = [];
  form.customer = "";
  regionOptions.value = [];
  customerOptions.value = []; // 清空旧的客户选项，确保下次点击输入框时重新加载

  if (val) {
    fetchRegions(val);
  }
}

function handleCountryClear() {
  handleCountryChange("");
}

// 地区改变 -> 清空客户选项
function handleRegionChange() {
  form.customer = "";
  customerOptions.value = []; // 清空选项，强制下次点击时重载
}

// 🟢 输入关键字时搜索
function handleCustomerRemoteSearch(query: string) {
  fetchCustomers(query);
}

// 🟢 聚焦输入框时搜索 (加载默认列表)
function handleCustomerFocus() {
  // 每次点击都重新查询，保证数据是最新的筛选结果
  fetchCustomers("");
}

function handleCustomerChange(val: string) {
  console.log("选中客户ID:", val);
}

function handleSearch() {
  fetchIndicatorsData();
}

function handleReset() {
  form.country = "中国";
  form.region = [];
  form.customer = "";
  form.timeRange = "1year";

  fetchRegions("中国");
  customerOptions.value = [];
  // 重置图表数据
  chartData.value = [];
  tableData.value = [];
  // 重新获取数据
  fetchIndicatorsData();
}

// --- 格式化函数 ---
function formatCurrency(value: number): string {
  return value.toLocaleString();
}

function formatGrowthRate(value: number): string {
  const sign = value >= 0 ? "+" : "";
  return `${sign}${value.toFixed(2)}%`;
}

// --- 生命周期钩子 ---
// 监听chartData变化更新图表
watch(
  chartData,
  () => {
    if (chartInstance) {
      updateChart();
    }
  },
  { deep: true }
);

// 组件卸载时清理资源
onUnmounted(() => {
  window.removeEventListener("resize", () => {
    chartInstance?.resize();
  });
  chartInstance?.dispose();
});

// 初始化
onMounted(async () => {
  await initData();
  initChart();
  await fetchIndicatorsData();
});
</script>

<style scoped>
.app-container {
  padding: 20px;
  background-color: #f5f7fa;
}

.filter-card {
  margin-bottom: 20px;
  border-radius: 8px;
}

.filter-form :deep(.el-form-item) {
  margin-bottom: 0;
  margin-right: 20px;
}

.filter-form :deep(.el-form-item:last-child) {
  margin-right: 0;
}

.result-card {
  border-radius: 8px;
}

.result-card h3 {
  margin: 0 0 15px 0;
  font-size: 18px;
  font-weight: bold;
}

/* 左右布局容器 */
.result-container {
  display: flex;
  height: 500px; /* 固定高度，确保图表有合适空间 */
  margin-top: 10px;
}

.table-container {
  flex: 0 0 40%; /* 表格占40%宽度 */
  overflow: auto; /* 表格内容过多时可滚动 */
  height: 100%;
  padding-right: 10px;
}

.chart-container {
  flex: 0 0 60%; /* 图表占60%宽度 */
  height: 100%;
  padding-left: 10px;
  border-left: 1px solid #ebeef5; /* 添加分隔线 */
}

/* 响应式调整 - 在小屏幕时改为垂直布局 */
@media (max-width: 1200px) {
  .result-container {
    flex-direction: column;
  }
  .table-container,
  .chart-container {
    flex: 0 0 auto;
    width: 100%;
    height: 250px;
  }
}
</style>