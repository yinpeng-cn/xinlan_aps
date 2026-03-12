<template>
  <div class="app-container" v-loading="loading">
    <!-- 模块1：产品基本信息 -->
    <el-card class="mb-20" shadow="never">
      <template #header>
        <span class="card-title">产品基本信息</span>
      </template>
      <el-descriptions :column="3" border>
        <el-descriptions-item label="产品编码">
          {{ productInfo.c_pd_id || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="产品名称">
          {{ productInfo.n_pdname || productInfo.c_pd_id || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="产品生命周期">
          <span :class="getLifecycleClass(productInfo.lifecycle_data?.lifecycle)">
            {{ productInfo.lifecycle_data?.lifecycle || "-" }}
          </span>
        </el-descriptions-item>
        <el-descriptions-item label="克重">{{ productInfo.n_weight || "-" }}</el-descriptions-item>
        <el-descriptions-item label="缩水率">
          {{ productInfo.n_shrinkage || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="后处理">
          {{ productInfo.n_finish || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="门幅">
          {{ productInfo.n_po_width || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="成分">
          {{ productInfo.c_en_component || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="上机组织">
          {{ productInfo.c_weav_structure || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="规格">
          {{ productInfo.c_specifications || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="累计订单金额">
          {{ productInfo.total_amount || 0 }}
        </el-descriptions-item>
        <el-descriptions-item label="累计订单数">
          {{ productInfo.order_count || 0 }}
        </el-descriptions-item>
        <el-descriptions-item label="产品上线时间" :span="3">
          {{ formatDate(productInfo.created_at) }}
        </el-descriptions-item>
      </el-descriptions>
    </el-card>

    <!-- 模块2：分析 Tab 页 -->
    <el-card shadow="never">
      <el-tabs v-model="activeTab" @tab-click="handleTabClick">
        <!-- Tab 1: 趋势分析 -->
        <el-tab-pane label="趋势分析" name="trend">
          <div class="chart-wrapper">
            <!-- 图表1：近12个月成交量趋势 -->
            <div class="chart-container">
              <div ref="quantityChartRef" style="width: 100%; height: 350px"></div>
              <div class="chart-title">近12个月成交量（订单数量）趋势</div>
            </div>

            <!-- 图表2：近12个月成交金额趋势 -->
            <div class="chart-container">
              <div ref="amountChartRef" style="width: 100%; height: 350px"></div>
              <div class="chart-title">近12个月成交金额趋势线图</div>
            </div>

            <!-- 图表3：各国销量统计 -->
            <div class="chart-container">
              <div ref="countryChartRef" style="width: 100%; height: 350px"></div>
              <div class="chart-title">各国销量统计</div>
            </div>

            <!-- 图表4：新老客户成交金额对比 -->
            <div class="chart-container">
              <div ref="customerTypeChartRef" style="width: 100%; height: 350px"></div>
              <div class="chart-title">本年度新老客户成交金额对比</div>
            </div>
          </div>
        </el-tab-pane>

        <!-- Tab 2: 样品记录（已实现） -->
        <el-tab-pane label="样品记录" name="sample">
          <el-table :data="sampleList" border stripe style="width: 100%">
            <el-table-column type="index" label="序号" width="60" align="center">
            </el-table-column>
            <el-table-column prop="n_name" label="客户名称" min-width="200">
              <template #default="{ row }">
                {{ row.n_name.length > 20 ? row.n_name.slice(0, 20) + "..." : row.n_name }}
              </template>
            </el-table-column>
            <el-table-column prop="n_qty_unit" label="样品数量" min-width="120" align="center" />
            <el-table-column prop="release_date" label="发放日期" min-width="140" align="center">
              <template #default="{ row }">
                {{ formatDate(row.release_date) }}
              </template>
            </el-table-column>
            <el-table-column prop="n_sales_name" label="业务员" min-width="120" />
            <el-table-column prop="c_reason" label="发放原因" min-width="140">
              <template #default="{ row }">
                {{ row.c_reason || "-" }}
              </template>
            </el-table-column>
            <el-table-column prop="c_status" label="转化状态" min-width="120">
              <template #default="{ row }">
                {{ row.c_status || "-" }}
              </template>
            </el-table-column>
            <el-table-column label="操作" width="100" align="center">
              <template #default>
                <!-- <el-button type="primary" link size="small">查看</el-button> -->
              </template>
            </el-table-column>
          </el-table>

          <!-- 分页器 -->
          <div class="mt-20 text-right">
            <el-pagination
              v-model:current-page="currentPage"
              v-model:page-size="pageSize"
              :total="totalSamples"
              :page-sizes="[10, 20, 50]"
              layout="total, sizes, prev, pager, next, jumper"
              @size-change="handleSizeChange"
              @current-change="handleCurrentChange"
            />
          </div>
        </el-tab-pane>

        <!-- Tab 3: 成交客户 -->
        <el-tab-pane label="成交客户" name="customer">
          <el-table :data="customerList" border stripe style="width: 100%">
            <el-table-column type="index" label="序号" width="60" align="center" />
            <el-table-column prop="cust_name" label="客户名称" min-width="200" />
            <el-table-column prop="country_region" label="国家地区" min-width="120" />
            <el-table-column prop="order_count" label="下单次数" min-width="100" align="center" />
            <el-table-column prop="total_quantity" label="下单数量" min-width="120" align="right" />
            <el-table-column prop="total_amount" label="下单总金额" min-width="120" align="right" />
            <el-table-column
              prop="first_order_date"
              label="第一次下单日期"
              min-width="140"
              align="center"
            />
            <el-table-column
              prop="last_order_date"
              label="最近一次下单日期"
              min-width="140"
              align="center"
            />
            <el-table-column label="操作" width="100" align="center" fixed="right">
              <template #default>
                <!-- <el-button type="primary" link size="small">查看</el-button> -->
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>
<script setup lang="ts">
import { useRoute } from "vue-router";
import { onMounted, ref, onBeforeUnmount, nextTick } from "vue";
import axios from "axios";
import { ElMessage } from "element-plus";
import * as echarts from "echarts";
import request from "@/utils/request";

const route = useRoute();
const loading = ref(false);
const activeTab = ref("trend");

// --- 接口类型定义 ---
interface LifecycleData {
  lifecycle: string;
  salesTrend: number;
  recentMonthsSales: number;
}
interface ProductInfo {
  c_pd_id?: string;
  n_pdname?: string | null;
  n_weight?: string;
  n_shrinkage?: string;
  n_finish?: string;
  n_po_width?: string;
  c_en_component?: string;
  c_weav_structure?: string;
  c_specifications?: string;
  total_amount?: number;
  order_count?: number;
  created_at?: string;
  lifecycle_data?: LifecycleData;
}
interface SalesTrendItem {
  month: string;
  order_quantity: number;
  amount: number;
}
interface CustomerItem {
  cust_id: string;
  cust_name: string;
  country_region: string;
  order_count: number;
  total_quantity: number;
  total_amount: number;
  first_order_date: string;
  last_order_date: string;
}
interface CustomerTypeRatio {
  new_amount: number;
  old_amount: number;
}
// ✅ 新增：样品记录接口
interface SampleItem {
  n_name: string;
  n_qty_unit: string;
  release_date: string;
  n_sales_name: string;
  c_reason: string | null;
  c_status: string | null;
}

// --- 响应式数据 ---
const productInfo = ref<ProductInfo>({});
const productCode = ref("");
const customerList = ref<CustomerItem[]>([]);
// ✅ 新增：样品记录相关响应式数据
const sampleList = ref<SampleItem[]>([]);
const currentPage = ref(1);
const pageSize = ref(20);
const totalSamples = ref(0);

// 图表 Ref
const quantityChartRef = ref<HTMLElement>();
const amountChartRef = ref<HTMLElement>();
const countryChartRef = ref<HTMLElement>();
const customerTypeChartRef = ref<HTMLElement>();

let quantityChartInstance: echarts.ECharts | null = null;
let amountChartInstance: echarts.ECharts | null = null;
let countryChartInstance: echarts.ECharts | null = null;
let customerTypeChartInstance: echarts.ECharts | null = null;

// --- 初始化 ---
onMounted(async () => {
  const id = route.query.id as string;
  productCode.value = (route.query.c_pd_id as string) || "";

  if (id) {
    await fetchProductData(id);
    if (productCode.value) {
      fetchSalesTrend();
      fetchCountrySales(); // 同时加载客户列表 & 国家图表
      fetchCustomerTypeRatio();
      fetchSamples(currentPage.value, pageSize.value); // ✅ 首次加载样品记录
    }
  }
  window.addEventListener("resize", resizeCharts);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", resizeCharts);
  quantityChartInstance?.dispose();
  amountChartInstance?.dispose();
  countryChartInstance?.dispose();
  customerTypeChartInstance?.dispose();
});

function resizeCharts() {
  quantityChartInstance?.resize();
  amountChartInstance?.resize();
  countryChartInstance?.resize();
  customerTypeChartInstance?.resize();
}

function handleTabClick(tab: any) {
  if (tab.paneName === "trend") {
    nextTick(() => resizeCharts());
  }
}

// --- 工具函数 ---
function formatDate(dateStr?: string) {
  return dateStr?.split("T")[0] || "-";
}
function getLifecycleClass(status?: string) {
  if (status === "衰退期") return "text-danger";
  if (status === "成长期" || status === "成熟期") return "text-success";
  return "";
}

// ✅ 新增：分页控制
function handleSizeChange(size: number) {
  pageSize.value = size;
  fetchSamples(currentPage.value, size);
}

function handleCurrentChange(page: number) {
  currentPage.value = page;
  fetchSamples(page, pageSize.value);
}

// 1. 获取产品基本信息
async function fetchProductData(id: string) {
  loading.value = true;
  try {
    const res = await request.get(`marketing/product/${id}`, {
      params: { c_pd_id: productCode.value },
    });

    if (res.data.code === 0) {
      productInfo.value = res.data.data || {};
      if (!productCode.value && productInfo.value.c_pd_id) {
        productCode.value = productInfo.value.c_pd_id;
      }
    } else {
      ElMessage.warning(res.data.message || "获取数据失败");
    }
  } catch (error) {
    console.error("产品详情加载失败:", error);
    ElMessage.error("获取产品详情失败");
  } finally {
    loading.value = false;
  }
}

// 2. 获取销售趋势数据
async function fetchSalesTrend() {
  if (!productCode.value) return;
  try {
    const res = await request.get(`/marketing/product/sales/trend?product_id=${productCode.value}`);
    if (res.data.code === 0) {
      renderTrendCharts(res.data.data || []);
    }
  } catch (error) {
    console.error("趋势数据加载失败:", error);
  }
}

// 3. 获取各国销量统计 & 成交客户列表
async function fetchCountrySales() {
  if (!productCode.value) return;
  try {
    const res = await  request.get(`/marketing/product/customer/stats?product_id=${productCode.value}`);

    if (res.data.code === 0) {
      const customers: CustomerItem[] = res.data.data.customer_list || [];
      customerList.value = customers;
      renderCountryChart(customers);
    }
  } catch (error) {
    console.error("客户数据加载失败:", error);
  }
}

// 4. 获取新老客户成交金额比例
async function fetchCustomerTypeRatio() {
  if (!productCode.value) return;
  try {
    const res = await request.get(`/marketing/product/customer/type/ratio`, {
      params: {
        product_id:productCode.value,
        stat_period: "12months" },
    });
    if (res.data.code === 0) {
      renderCustomerTypeChart(res.data.data || {});
    }
  } catch (error) {
    console.error("客户比例数据加载失败:", error);
  }
}

// ✅ 5. 获取样品记录（带分页）
async function fetchSamples(page = 1, size = 20) {
  if (!productCode.value) return;
  loading.value = true;
  try {
    const res = await request.get(`/marketing/analytics/products/${productCode.value}/samples`, {
      params: { page_no: page, page_size: size }, 
    });

    if (res.data.code === 0) {
      sampleList.value = res.data.data.items || [];
      totalSamples.value = res.data.data.total || 0;
      currentPage.value = page;
    } else {
      ElMessage.warning(res.data.msg || "获取样品记录失败");
    }
  } catch (error) {
    console.error("样品记录加载失败:", error);
    ElMessage.error("获取样品记录失败");
  } finally {
    loading.value = false;
  }
}

// --- 图表渲染函数 ---
function renderTrendCharts(data: SalesTrendItem[]) {
  const xAxisData = data.map((item) => item.month);
  const quantityData = data.map((item) => item.order_quantity);
  const amountData = data.map((item) => item.amount);

  if (quantityChartRef.value) {
    if (!quantityChartInstance) quantityChartInstance = echarts.init(quantityChartRef.value);
    quantityChartInstance.setOption({
      tooltip: { trigger: "axis" },
      legend: { data: ["订单数量"], bottom: 0 },
      grid: { left: "3%", right: "4%", bottom: "10%", containLabel: true },
      xAxis: {
        type: "category",
        boundaryGap: false,
        data: xAxisData,
        axisLine: { lineStyle: { color: "#999" } },
      },
      yAxis: { type: "value", splitLine: { lineStyle: { type: "dashed", color: "#eee" } } },
      series: [
        {
          name: "订单数量",
          type: "line",
          data: quantityData,
          symbol: "circle",
          symbolSize: 8,
          itemStyle: { color: "#409EFF" },
          lineStyle: { width: 3 },
        },
      ],
    });
  }

  if (amountChartRef.value) {
    if (!amountChartInstance) amountChartInstance = echarts.init(amountChartRef.value);
    amountChartInstance.setOption({
      tooltip: { trigger: "axis" },
      legend: { data: ["成交金额"], bottom: 0 },
      grid: { left: "3%", right: "4%", bottom: "10%", containLabel: true },
      xAxis: {
        type: "category",
        boundaryGap: false,
        data: xAxisData,
        axisLine: { lineStyle: { color: "#999" } },
      },
      yAxis: { type: "value", splitLine: { lineStyle: { type: "dashed", color: "#eee" } } },
      series: [
        {
          name: "成交金额",
          type: "line",
          data: amountData,
          symbol: "circle",
          symbolSize: 8,
          itemStyle: { color: "#409EFF" },
          lineStyle: { width: 3 },
        },
      ],
    });
  }
}

function renderCountryChart(customers: CustomerItem[]) {
  if (!countryChartRef.value) return;

  const colors = ["#A0522D", "#76EE00", "#409EFF", "#FFD700"];
  const chartData = customers.map((cust, index) => ({
    name: cust.country_region
      ? cust.country_region.split(">").pop() || cust.country_region
      : "未知",
    value: cust.total_amount,
    itemStyle: { color: colors[index % colors.length] },
  }));

  if (!countryChartInstance) countryChartInstance = echarts.init(countryChartRef.value);

  const option = {
    tooltip: {
      trigger: "item",
      formatter: (params: any) =>
        `${customers[params.dataIndex].cust_name}<br/>${params.marker}${params.name}: ${
          params.value
        }`,
    },
    series: [
      {
        name: "销量统计",
        type: "pie",
        radius: ["45%", "70%"],
        center: ["50%", "50%"],
        itemStyle: { borderRadius: 0, borderColor: "#fff", borderWidth: 2 },
        label: { show: true, position: "outside", formatter: "{c}", color: "#333", fontSize: 12 },
        labelLine: { show: true, length: 15, length2: 10 },
        data: chartData,
      },
    ],
  };
  countryChartInstance.setOption(option);
}

function renderCustomerTypeChart(data: CustomerTypeRatio) {
  if (!customerTypeChartRef.value) return;

  if (!customerTypeChartInstance)
    customerTypeChartInstance = echarts.init(customerTypeChartRef.value);

  const option = {
    tooltip: { trigger: "item" },
    legend: { bottom: 0 },
    color: ["#00FA9A", "#7FFFD4"],
    series: [
      {
        name: "成交金额占比",
        type: "pie",
        radius: "65%",
        center: ["50%", "45%"],
        itemStyle: { borderWidth: 2, borderColor: "#fff" },
        label: { 
          show: true, 
          position: "outside", 
          formatter: function(params:any) {
            // 同时显示数值和百分比
            return params.name + '\n' + params.value + ' (' + params.percent + '%)';
          }, 
          color: "#333",
          lineHeight: 16
        },
        labelLine: { show: true, length: 15, length2: 10 },
        data: [
          { value: data.new_amount, name: "新客户成交金额" },
          { value: data.old_amount, name: "老客户成交金额" },
        ],
      },
    ],
  };
  customerTypeChartInstance.setOption(option);
}
</script>
<style scoped>
.app-container {
  padding: 20px;
  background-color: #f5f7fa;
  height: auto;
}
.mb-20 {
  margin-bottom: 20px;
}
.mt-20 {
  margin-top: 20px;
}
.card-title {
  font-size: 16px;
  font-weight: bold;
  color: #303133;
}
:deep(.el-descriptions__label) {
  font-weight: bold;
  color: #606266;
  width: 120px;
  background-color: #fafafa;
}
:deep(.el-descriptions__content) {
  color: #303133;
}
.text-danger {
  color: #f56c6c;
  font-weight: bold;
}
.text-success {
  color: #67c23a;
  font-weight: bold;
}
.chart-wrapper {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
}
.chart-container {
  width: 48%;
  margin-bottom: 30px;
  min-width: 400px;
}
.chart-title {
  text-align: center;
  margin-top: 10px;
  font-size: 14px;
  color: #666;
}
.text-right {
  text-align: right;
}
</style>