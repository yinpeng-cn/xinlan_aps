<template>
  <div class="app-container" v-loading="loading">
    <!-- 模块1：客户基本信息 -->
    <el-card class="mb-20" shadow="never">
      <template #header>
        <span class="card-title">客户基本信息</span>
      </template>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="客户编号">
          {{ customerInfo.c_cust_id || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="客户来源">
          {{ customerInfo.n_come || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="国家/地区">
          {{ customerInfo.n_country_area || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="客户类型">
          {{ customerInfo.n_cust_sort || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="地址" :span="2">
          {{ customerInfo.n_address || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="联系电话">
          {{ customerInfo.n_telephone || "-" }}
        </el-descriptions-item>
        <el-descriptions-item label="首次下单时间">
          {{ formatDate(customerInfo.n_initial_contract_date) }}
        </el-descriptions-item>
        <el-descriptions-item label="预计下次下单时间">
          <template v-if="customerInfo.nextOrderWindow">
            {{ formatDate(customerInfo.nextOrderWindow.start) }} 至
            {{ formatDate(customerInfo.nextOrderWindow.end) }}
          </template>
        </el-descriptions-item>
        <el-descriptions-item label="采购旺季">
          {{ formatPeakMonths(timePattern.peakMonths) }}
        </el-descriptions-item>
      </el-descriptions>
    </el-card>

    <!-- 模块2：产品偏好 -->
    <el-card class="mb-20" shadow="never">
      <template #header>
        <span class="card-title">产品偏好 - 热门工艺</span>
      </template>
      <el-table :data="topProcesses" border stripe style="width: 100%">
        <el-table-column type="index" label="序号" width="80" align="center" />
        <el-table-column
          prop="process_type"
          label="工艺类型"
          min-width="200"
          show-overflow-tooltip
        />
        <el-table-column prop="total_amount" label="总金额" min-width="150" align="right" />
        <el-table-column prop="total_quantity" label="采购数量" min-width="150" align="right" />
        <el-table-column prop="amount_ratio" label="占比" min-width="100" align="center" />
      </el-table>
    </el-card>

    <!-- 模块3：分析 Tab 页 -->
    <el-card shadow="never">
      <el-tabs v-model="activeTab" @tab-click="handleTabClick">
        <!-- Tab 1: 趋势分析 -->
        <el-tab-pane label="趋势分析" name="trend">
          <div class="chart-wrapper">
            <!-- 第一行：月度下单频次趋势图 + 季度下单趋势 -->
            <div class="chart-row">
              <div class="chart-container">
                <div ref="frequencyChartRef" style="width: 100%; height: 350px"></div>
                <div class="chart-title">月度下单频次趋势图</div>
              </div>
              <div class="chart-container">
                <div ref="quarterlyChartRef" style="width: 100%; height: 350px"></div>
                <div class="chart-title">季度下单趋势</div>
              </div>
            </div>
            <!-- 第二行：下单数量预测 + 价格区间分布 -->
            <div class="chart-row">
              <div class="chart-container">
                <div ref="predictionChartRef" style="width: 100%; height: 350px"></div>
                <div class="chart-title">下单数量预测</div>
              </div>
              <div class="chart-container">
                <div ref="priceRangeChartRef" style="width: 100%; height: 350px"></div>
                <div class="chart-title">价格区间分布</div>
              </div>
            </div>
          </div>
        </el-tab-pane>

        <!-- Tab 2: 产品推荐 -->
        <el-tab-pane label="产品推荐" name="recommend">
          <div v-if="recommendationInfo.customer_type" class="recommendation-header mb-20">
            <el-descriptions :column="3" border>
              <el-descriptions-item label="客户类型" :span="1">
                {{ recommendationInfo.customer_type === "old_customer" ? "老客户" : "新客户" }}
              </el-descriptions-item>
              <el-descriptions-item label="推荐模式" :span="1">
                {{
                  recommendationInfo.recommendation_mode === "reorder_recommendation"
                    ? "复购推荐"
                    : "新品推荐"
                }}
              </el-descriptions-item>
              <el-descriptions-item label="国家/地区" :span="1">
                {{ recommendationInfo.customer_country || "-" }}
              </el-descriptions-item>
              <el-descriptions-item label="客户业务类型" :span="1">
                {{ recommendationInfo.customer_business_type || "-" }}
              </el-descriptions-item>
              <el-descriptions-item label="总订单数" :span="1">
                {{ formatMoney(recommendationInfo.total_orders) }}
              </el-descriptions-item>
              <el-descriptions-item label="推荐说明" :span="2">
                {{ recommendationInfo.mode_description || "-" }}
              </el-descriptions-item>
            </el-descriptions>
          </div>

          <el-table
            :data="recommendedProducts"
            border
            stripe
            style="width: 100%"
            v-loading="recommendLoading"
          >
            <el-table-column type="index" label="序号" width="60" align="center" />
            <el-table-column
              prop="product_code"
              label="产品编码"
              min-width="120"
              show-overflow-tooltip
            />
            <el-table-column
              prop="product_specification"
              label="产品规格"
              min-width="120"
              show-overflow-tooltip
            />
            <el-table-column
              prop="weaving_organization"
              label="组织"
              min-width="150"
              show-overflow-tooltip
            />
            <el-table-column
              prop="region_sales_30d"
              label="30天内区域销售额"
              min-width="140"
              align="right"
            >
              <template #default="{ row }">
                {{ formatMoney(row.region_sales_30d) }}
              </template>
            </el-table-column>
            <el-table-column
              prop="total_sales_amount"
              label="总销售额"
              min-width="120"
              align="right"
            >
              <template #default="{ row }">
                {{ formatMoney(row.total_sales_amount) }}
              </template>
            </el-table-column>
            <el-table-column
              prop="region_sales_rank"
              label="推荐理由"
              min-width="200"
              show-overflow-tooltip
            />
            <el-table-column label="反馈" width="120" align="center" fixed="right">
              <template #default="{ row, $index }">
                <div class="feedback-buttons">
                  <el-tooltip content="点赞 (好)" placement="top">
                    <el-button
                      :type="row.feedbackStatus === 1 ? 'primary' : 'default'"
                      :icon="row.feedbackStatus === 1 ? 'StarFilled' : 'Star'"
                      :loading="row.feedbackLoading && row.feedbackType === 1"
                      circle
                      size="small"
                      @click="handleFeedback(row, 1, $index)"
                      :disabled="row.feedbackStatus !== 0"
                    />
                  </el-tooltip>
                  <el-tooltip content="踩 (不好)" placement="top">
                    <el-button
                      :type="row.feedbackStatus === 2 ? 'danger' : 'default'"
                      :icon="row.feedbackStatus === 2 ? 'CircleCloseFilled' : 'CircleClose'"
                      :loading="row.feedbackLoading && row.feedbackType === 2"
                      circle
                      size="small"
                      @click="handleFeedback(row, 2, $index)"
                      :disabled="row.feedbackStatus !== 0"
                    />
                  </el-tooltip>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- Tab 3: 样品记录 -->
        <el-tab-pane label="样品记录" name="sample">
          <div v-loading="sampleLoading">
            <el-table :data="sampleList" border stripe style="width: 100%">
              <el-table-column
                type="index"
                label="序号"
                width="60"
                align="center"
                :index="sampleIndexMethod"
              />
              <el-table-column prop="c_pname" label="产品名称" min-width="120" />
              <el-table-column prop="c_pcode" label="产品编码" min-width="150" />
              <el-table-column
                prop="n_series"
                label="产品系列"
                min-width="150"
                show-overflow-tooltip
              />
              <el-table-column prop="n_qty_unit" label="样品数量" min-width="100" />
              <el-table-column prop="release_date" label="发放日期" min-width="120" />
              <el-table-column prop="n_sales_name" label="业务员" min-width="100" />
              <el-table-column prop="c_reason" label="发放原因" min-width="120">
                <template #default="{ row }">{{ row.c_reason || "-" }}</template>
              </el-table-column>
              <el-table-column prop="c_status" label="转化状态" min-width="100">
                <template #default="{ row }">{{ row.c_status || "-" }}</template>
              </el-table-column>
            </el-table>

            <!-- 分页组件 -->
            <div class="pagination-container">
              <el-pagination
                v-model:current-page="sampleQuery.page"
                v-model:page-size="sampleQuery.page_size"
                :total="sampleTotal"
                :page-sizes="[10, 20, 50, 100]"
                layout="total, sizes, prev, pager, next, jumper"
                @size-change="handleSampleChange"
                @current-change="handleSampleChange"
              />
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { useRoute } from "vue-router";
import { onMounted, ref, reactive, nextTick, onBeforeUnmount } from "vue";
import { ElMessage } from "element-plus";
import * as echarts from "echarts";
import request from "@/utils/request";
import { useLocale } from "element-plus";
const { t: te } = useLocale();

const route = useRoute();
const id = ref("");
const loading = ref(false);
const activeTab = ref("trend");
const recommendLoading = ref(false);
const sampleLoading = ref(false);
const trendChartLoading = ref(false);

// --- 接口类型定义 ---
interface NextOrderWindow {
  end: string;
  start: string;
}

interface CustomerBasic {
  c_cust_id?: string;
  n_come?: string;
  n_country_area?: string;
  n_cust_sort?: string;
  n_address?: string;
  n_telephone?: string;
  n_initial_contract_date?: string;
  nextOrderWindow?: NextOrderWindow;
}

interface TimePattern {
  monthlyFrequency: MonthlyFrequency[];
  peakMonths: string[]; // ["2024-05", "2025-05"]
}

interface MonthlyFrequency {
  year: number;
  month: number;
  count: number;
}

interface TopProcess {
  process_type: string;
  total_amount: string;
  total_quantity: string;
  amount_ratio: string;
  raw_amount: number;
  raw_quantity: number;
}

interface QuarterlyData {
  period: string;
  totalAmount: number;
  mountAvgAmount: number;
}

interface PriceRangeItem {
  unit_price_cny: number;
  unit_price_usd: number;
  order_count: number;
  total_amount_cny: number;
  total_amount_usd: number;
  amount_ratio: number;
}

interface PriceRangeResponse {
  data: PriceRangeItem[];
  total_amount_cny: number;
  total_amount_usd: number;
  core_price_point: PriceRangeItem;
}

// 新增：下单数量预测接口类型
interface PredictionData {
  yearMonth: string;
  order_qty: number;
  predictions_qty: number;
}

// 新增：产品推荐接口类型（添加反馈状态）
interface ProductRecommendation {
  product_code: string;
  weaving_organization: string;
  product_specification: string;
  region_sales_rank: string;
  region_sales_30d: number;
  total_sales_amount: number;
  sample_hit_rate: number | null;
  recommendation_type: string;
  rec_uuid: string;
  feedbackStatus?: number; // 0: 未反馈, 1: 点赞, 2: 踩
  feedbackLoading?: boolean;
  feedbackType?: number; // 当前反馈类型
}

interface RecommendationInfo {
  customer_type: string;
  recommendation_mode: string;
  mode_description: string;
  total_orders: number;
  customer_country: string;
  customer_region: string;
  favorite_categories: string | null;
  price_range: string | null;
  customer_business_type: string;
  customer_business_type_raw: string;
  hot_sales_count: number;
  historical_count: number;
}

// 更新样品记录接口类型
interface SampleItem {
  n_id: number;
  release_date: string;
  c_pcode: string;
  c_pname: string;
  n_series: string;
  n_qty_unit: string;
  c_reason: string | null;
  n_sales_name: string;
  c_status: string | null;
}

interface SampleResponse {
  code: number;
  msg: string;
  data: {
    items: SampleItem[];
    total: number;
    page_no: number;
    page_size: number;
    has_next: boolean;
  };
  status_code: number;
  success: boolean;
}

// --- 响应式数据 ---
const customerInfo = ref<CustomerBasic>({});
const timePattern = ref<TimePattern>({ monthlyFrequency: [], peakMonths: [] });
const topProcesses = ref<TopProcess[]>([]);
const predictionData = ref<PredictionData[]>([]);
const recommendedProducts = ref<ProductRecommendation[]>([]);
const recommendationInfo = ref<RecommendationInfo>({
  customer_type: "",
  recommendation_mode: "",
  mode_description: "",
  total_orders: 0,
  customer_country: "",
  customer_region: "",
  favorite_categories: null,
  price_range: null,
  customer_business_type: "",
  customer_business_type_raw: "",
  hot_sales_count: 0,
  historical_count: 0,
});
const sampleList = ref<SampleItem[]>([]);
const sampleTotal = ref(0);
const quarterlyData = ref<QuarterlyData[]>([]);
const priceRangeData = ref<PriceRangeResponse>({
  data: [],
  total_amount_cny: 0,
  total_amount_usd: 0,
  core_price_point: {} as PriceRangeItem,
});

const sampleQuery = reactive({
  page: 1,
  page_size: 10,
});

// 图表 Ref
const frequencyChartRef = ref<HTMLElement>();
const quarterlyChartRef = ref<HTMLElement>();
const predictionChartRef = ref<HTMLElement>();
const priceRangeChartRef = ref<HTMLElement>();

let frequencyChartInstance: echarts.ECharts | null = null;
let quarterlyChartInstance: echarts.ECharts | null = null;
let predictionChartInstance: echarts.ECharts | null = null;
let priceRangeChartInstance: echarts.ECharts | null = null;

onMounted(async () => {
  id.value = route.query.id as string;
  if (id.value) {
    await fetchProfileData();
    if (activeTab.value === "trend") {
      await loadTrendCharts();
    }
  }
  window.addEventListener("resize", resizeCharts);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", resizeCharts);
  frequencyChartInstance?.dispose();
  quarterlyChartInstance?.dispose();
  predictionChartInstance?.dispose();
  priceRangeChartInstance?.dispose();
});

function resizeCharts() {
  frequencyChartInstance?.resize();
  quarterlyChartInstance?.resize();
  predictionChartInstance?.resize();
  priceRangeChartInstance?.resize();
}

// Tab 切换逻辑
async function handleTabClick(tab: any) {
  if (tab.paneName === "trend") {
    nextTick(() => {
      resizeCharts();
      if (!frequencyChartInstance) {
        loadTrendCharts();
      }
    });
  } else if (tab.paneName === "recommend") {
    // 如果还没有加载过推荐数据，则加载
    if (recommendedProducts.value.length === 0) {
      await fetchRecommendations();
    }
  } else if (tab.paneName === "sample") {
    if (sampleList.value.length === 0) fetchSampleData();
  }
}

async function loadTrendCharts() {
  trendChartLoading.value = true;
  try {
    // 获取季度数据
    const quarterlyRes = await request.get(`/marketing/customers/${id.value}/quarterly-amounts`);
    if (quarterlyRes.data.code === 0) {
      quarterlyData.value = quarterlyRes.data.data || [];
      renderQuarterlyChart(quarterlyData.value);
    }

    // 获取价格区间数据
    const priceRangeRes = await request.get(`/marketing/core-price-range?cust_id=${id.value}`);
    if (priceRangeRes.data.code === 0 || priceRangeRes.data.msg === "查询成功") {
      priceRangeData.value = priceRangeRes.data;
      renderPriceRangeChart(priceRangeData.value.data);
    }

    // 获取下单数量预测数据
    const predictionRes = await request.get(`/marketing/amount-predictions/${id.value}`);
    if (predictionRes.data.code === 0) {
      predictionData.value = predictionRes.data.data || [];
      renderPredictionChart(predictionData.value);
    }

    // 渲染月度频次图表
    renderFrequencyChart(timePattern.value.monthlyFrequency);
  } catch (error) {
    console.error("加载趋势图表数据失败:", error);
    ElMessage.error("加载趋势分析数据失败");
  } finally {
    trendChartLoading.value = false;
  }
}

// 获取统一画像接口数据
async function fetchProfileData() {
  loading.value = true;
  try {
    const res = await request.get(`/marketing/${id.value}/profile`);

    if (res.data.code === 0 && res.data.data) {
      const data = res.data.data;

      // 基本信息
      customerInfo.value = data.basic || {};
      customerInfo.value.nextOrderWindow = data.prediction.nextOrderWindow;

      // 时间模式（频次 + 旺季）
      timePattern.value = data.timePattern || { monthlyFrequency: [], peakMonths: [] };

      // 产品偏好
      const productPref = data.productPreference || {};
      topProcesses.value = productPref.topProcesses || [];
    } else {
      ElMessage.error(res.data.message || "获取数据失败");
    }
  } catch (error) {
    console.error("客户画像加载失败:", error);
    ElMessage.error("获取客户详情失败");
  } finally {
    loading.value = false;
  }
}

// 获取产品推荐数据
async function fetchRecommendations() {
  recommendLoading.value = true;
  try {
    const params = {
      c_cust_id: id.value,
      hot_sales_count: 5,
      historical_count: 10,
    };

    const res = await request.post(`/marketing/predictions/customer-recommendations`, params);

    if (res.data.code === 0) {
      // 保存推荐信息
      recommendationInfo.value = {
        customer_type: res.data.customer_type || "",
        recommendation_mode: res.data.recommendation_mode || "",
        mode_description: res.data.mode_description || "",
        total_orders: res.data.total_orders || 0,
        customer_country: res.data.customer_country || "",
        customer_region: res.data.customer_region || "",
        favorite_categories: res.data.favorite_categories,
        price_range: res.data.price_range,
        customer_business_type: res.data.customer_business_type || "",
        customer_business_type_raw: res.data.customer_business_type_raw || "",
        hot_sales_count: res.data.hot_sales_count || 0,
        historical_count: res.data.historical_count || 0,
      };

      // 保存推荐产品列表，添加反馈状态
      recommendedProducts.value = (res.data.data || []).map((item: ProductRecommendation) => ({
        ...item,
        feedbackStatus: 0, // 0: 未反馈
        feedbackLoading: false,
        feedbackType: 0,
      }));
    } else {
      ElMessage.error(res.data.message || "获取产品推荐失败");
    }
  } catch (error) {
    console.error("获取产品推荐失败:", error);
    ElMessage.error("获取产品推荐失败");
  } finally {
    recommendLoading.value = false;
  }
}

// 处理反馈
async function handleFeedback(row: ProductRecommendation, type: number, index: number) {
  // 如果已经反馈过，直接返回
  if (row.feedbackStatus && row.feedbackStatus !== 0) {
    ElMessage.warning("您已经对该推荐进行了反馈");
    return;
  }

  // 设置加载状态
  recommendedProducts.value[index].feedbackLoading = true;
  recommendedProducts.value[index].feedbackType = type;

  try {
    // 构建请求参数
    const params = {
      is_effective: type === 1, // 1: 好, 2: 不好
      ineffective_reason: type, // 1: 好, 2: 不好
      ineffective_remark: type === 1 ? "用户点赞" : "用户踩",
    };

    // 调用反馈接口
    const res = await request.post(`/marketing/recommendations/${row.rec_uuid}/feedback`, params);

    if (res.data.code === 0 || res.data.success) {
      // 更新反馈状态
      recommendedProducts.value[index].feedbackStatus = type;

      // 显示成功消息
      const message = type === 1 ? "点赞成功！" : "踩成功！";
      ElMessage.success(message);
    } else {
      ElMessage.error(res.data.message || "反馈失败");
      // 恢复状态
      recommendedProducts.value[index].feedbackStatus = 0;
    }
  } catch (error) {
    console.error("反馈失败:", error);
    ElMessage.error("反馈失败，请稍后重试");
    // 恢复状态
    recommendedProducts.value[index].feedbackStatus = 0;
  } finally {
    // 清除加载状态
    recommendedProducts.value[index].feedbackLoading = false;
    recommendedProducts.value[index].feedbackType = 0;
  }
}

// 样品记录数据 - 使用新接口
async function fetchSampleData() {
  sampleLoading.value = true;
  try {
    const res = await request.get(`/marketing/analytics/customers/${id.value}/samples`, {
      params: {
        page_no: sampleQuery.page,
        page_size: sampleQuery.page_size,
      },
    });

    const response: SampleResponse = res.data;

    if (response.code === 0 || response.success) {
      sampleList.value = response.data.items || [];
      sampleTotal.value = response.data.total || 0;
    } else {
      ElMessage.error(response.msg || "获取样品记录失败");
    }
  } catch (error) {
    console.error("样品记录加载失败:", error);
    ElMessage.error("获取样品记录失败");
  } finally {
    sampleLoading.value = false;
  }
}

// 样品分页处理
function handleSampleChange() {
  fetchSampleData();
}

// 样品序号计算
function sampleIndexMethod(index: number) {
  return (sampleQuery.page - 1) * sampleQuery.page_size + index + 1;
}

// 渲染图表函数 - 月度频次
function renderFrequencyChart(data: MonthlyFrequency[]) {
  if (!frequencyChartRef.value) return;

  // 过滤掉无效数据并排序
  const validData = data
    .filter((i) => i.year !== null && i.month !== null)
    .sort((a, b) => {
      if (a.year !== b.year) return a.year - b.year;
      return a.month - b.month;
    });

  const x = validData.map((i) => `${i.year}-${String(i.month).padStart(2, "0")}`);
  const s = validData.map((i) => i.count);

  if (!frequencyChartInstance) {
    frequencyChartInstance = echarts.init(frequencyChartRef.value);
  }

  frequencyChartInstance.setOption({
    tooltip: {
      trigger: "axis",
      formatter: (params: any) => {
        const item = params[0];
        return `${item.name}<br/>下单次数: ${item.value} 次`;
      },
    },
    grid: { left: "3%", right: "4%", bottom: "3%", containLabel: true },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: x,
      axisLine: { lineStyle: { color: "#999" } },
      axisLabel: { rotate: 45 },
    },
    yAxis: {
      type: "value",
      minInterval: 1,
      name: "下单次数",
      splitLine: { lineStyle: { type: "dashed", color: "#eee" } },
    },
    series: [
      {
        type: "line",
        data: s,
        smooth: true,
        itemStyle: { color: "#409EFF" },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: "rgba(64, 158, 255, 0.3)" },
            { offset: 1, color: "rgba(64, 158, 255, 0.05)" },
          ]),
        },
      },
    ],
  });
}

// 渲染图表函数 - 季度下单趋势
function renderQuarterlyChart(data: QuarterlyData[]) {
  if (!quarterlyChartRef.value) return;

  // 排序数据
  const sortedData = [...data].sort((a, b) => {
    const [yearA, quarterA] = a.period.split(" Q").map(Number);
    const [yearB, quarterB] = b.period.split(" Q").map(Number);
    if (yearA !== yearB) return yearA - yearB;
    return quarterA - quarterB;
  });

  const periods = sortedData.map((item) => item.period);
  const totalAmounts = sortedData.map((item) => item.totalAmount);
  const avgAmounts = sortedData.map((item) => item.mountAvgAmount);

  if (!quarterlyChartInstance) {
    quarterlyChartInstance = echarts.init(quarterlyChartRef.value);
  }

  quarterlyChartInstance.setOption({
    tooltip: {
      trigger: "axis",
      axisPointer: {
        type: "cross",
        crossStyle: {
          color: "#999",
        },
      },
      formatter: (params: any) => {
        let result = `${params[0].name}<br/>`;
        params.forEach((item: any) => {
          const value = item.value;
          const formattedValue = formatMoney(value);
          result += `${item.seriesName}: ${formattedValue}<br/>`;
        });
        return result;
      },
    },
    grid: {
      left: "3%",
      right: "4%",
      bottom: "3%",
      containLabel: true,
    },
    legend: {
      data: ["总数量", "平均数量"],
    },
    xAxis: {
      type: "category",
      data: periods,
      axisPointer: {
        type: "shadow",
      },
    },
    yAxis: [
      {
        type: "value",
        name: "总数量",
        position: "left",
        axisLabel: {
          formatter: (value: number) => {
            if (value >= 100000000) return (value / 100000000).toFixed(1) + "亿";
            if (value >= 10000) return (value / 10000).toFixed(0) + "万";
            return value;
          },
        },
      },
      {
        type: "value",
        name: "平均数量",
        position: "right",
        axisLabel: {
          formatter: (value: number) => {
            if (value >= 100000000) return (value / 100000000).toFixed(1) + "亿";
            if (value >= 10000) return (value / 10000).toFixed(0) + "万";
            return value;
          },
        },
      },
    ],
    series: [
      {
        name: "总数量",
        type: "bar",
        data: totalAmounts,
        yAxisIndex: 0,
        itemStyle: {
          color: "#409EFF",
        },
      },
      {
        name: "平均数量",
        type: "line",
        data: avgAmounts,
        yAxisIndex: 1,
        symbol: "circle",
        symbolSize: 8,
        itemStyle: {
          color: "#E6A23C",
        },
        lineStyle: {
          width: 3,
        },
      },
    ],
  });
}

// 渲染图表函数 - 下单数量预测
function renderPredictionChart(data: PredictionData[]) {
  if (!predictionChartRef.value) return;

  // 排序数据
  const sortedData = [...data].sort((a, b) => {
    const [yearA, monthA] = a.yearMonth.split("-").map(Number);
    const [yearB, monthB] = b.yearMonth.split("-").map(Number);
    if (yearA !== yearB) return yearA - yearB;
    return monthA - monthB;
  });

  const periods = sortedData.map((item) => item.yearMonth);
  const actualQuantities = sortedData.map((item) => item.order_qty);
  const predictedQuantities = sortedData.map((item) => item.predictions_qty);

  if (!predictionChartInstance) {
    predictionChartInstance = echarts.init(predictionChartRef.value);
  }

  predictionChartInstance.setOption({
    tooltip: {
      trigger: "axis",
      axisPointer: {
        type: "cross",
        crossStyle: {
          color: "#999",
        },
      },
      formatter: (params: any) => {
        let result = `${params[0].name}<br/>`;
        params.forEach((item: any) => {
          const value = item.value;
          const formattedValue = formatQuantity(value);
          result += `${item.seriesName}: ${formattedValue}<br/>`;
        });
        return result;
      },
    },
    grid: {
      left: "3%",
      right: "4%",
      bottom: "3%",
      containLabel: true,
    },
    legend: {
      data: ["实际数量", "预测数量"],
    },
    xAxis: {
      type: "category",
      data: periods,
      axisLabel: { rotate: 45 },
    },
    yAxis: {
      type: "value",
      name: "下单数量",
      axisLabel: {
        formatter: (value: number) => {
          if (value >= 100000000) return (value / 100000000).toFixed(1) + "亿";
          if (value >= 1000000) return (value / 1000000).toFixed(1) + "百万";
          if (value >= 10000) return (value / 10000).toFixed(0) + "万";
          return value;
        },
      },
    },
    series: [
      {
        name: "实际数量",
        type: "bar",
        data: actualQuantities,
        itemStyle: {
          color: "#409EFF",
        },
        barWidth: "40%",
      },
      {
        name: "预测数量",
        type: "line",
        data: predictedQuantities,
        symbol: "circle",
        symbolSize: 8,
        itemStyle: {
          color: "#E6A23C",
        },
        lineStyle: {
          width: 3,
        },
      },
    ],
  });
}

// 渲染图表函数 - 价格区间分布
function renderPriceRangeChart(data: PriceRangeItem[]) {
  if (!priceRangeChartRef.value) return;

  // 对数据进行排序（按单价从低到高）
  const sortedData = [...data].sort((a, b) => a.unit_price_cny - b.unit_price_cny);

  const prices = sortedData.map((item) => item.unit_price_cny);
  const orderCounts = sortedData.map((item) => item.order_count);
  const amountRatios = sortedData.map((item) => item.amount_ratio);

  if (!priceRangeChartInstance) {
    priceRangeChartInstance = echarts.init(priceRangeChartRef.value);
  }

  priceRangeChartInstance.setOption({
    tooltip: {
      trigger: "axis",
      axisPointer: {
        type: "cross",
        crossStyle: {
          color: "#999",
        },
      },
      formatter: (params: any) => {
        const dataIndex = params[0].dataIndex;
        const item = sortedData[dataIndex];
        return `
          <div style="margin-bottom: 5px"><strong>价格区间详情</strong></div>
          <div>单价(CNY): ${item.unit_price_cny.toFixed(2)}</div>
          <div>单价(USD): ${item.unit_price_usd.toFixed(2)}</div>
          <div>订单数量: ${item.order_count} 单</div>
          <div>总金额(CNY): ¥${formatMoney(item.total_amount_cny)}</div>
          <div>金额占比: ${item.amount_ratio.toFixed(2)}%</div>
        `;
      },
    },
    grid: {
      left: "3%",
      right: "4%",
      bottom: "3%",
      containLabel: true,
    },
    legend: {
      data: ["订单数量", "金额占比"],
    },
    xAxis: {
      type: "category",
      data: prices.map((price) => price.toFixed(2)),
      name: "单价(CNY)",
      axisLabel: {
        rotate: 45,
      },
    },
    yAxis: [
      {
        type: "value",
        name: "订单数量",
        position: "left",
      },
      {
        type: "value",
        name: "金额占比(%)",
        position: "right",
        min: 0,
        max: 100,
      },
    ],
    series: [
      {
        name: "订单数量",
        type: "bar",
        data: orderCounts,
        yAxisIndex: 0,
        itemStyle: {
          color: "#67C23A",
        },
        barWidth: "40%",
      },
      {
        name: "金额占比",
        type: "line",
        data: amountRatios,
        yAxisIndex: 1,
        symbol: "circle",
        symbolSize: 8,
        itemStyle: {
          color: "#F56C6C",
        },
        lineStyle: {
          width: 3,
        },
      },
    ],
  });
}

// 工具函数
function formatDate(dateStr?: string) {
  return dateStr?.split("T")[0] || "-";
}

// 格式化旺季月份 ["2024-05", "2025-05"] -> "2024年5月、2025年5月"
function formatPeakMonths(months?: string[]) {
  if (!months || months.length === 0) return "-";
  return months
    .map((m) => {
      const [year, month] = m.split("-");
      return `${year}年${parseInt(month)}月`;
    })
    .join("、");
}

// 格式化金额
function formatMoney(amount?: number) {
  if (amount === undefined || amount === null) return "-";
  return new Intl.NumberFormat("zh-CN").format(amount);
}

// 格式化数量
function formatQuantity(quantity?: number) {
  if (quantity === undefined || quantity === null) return "-";
  if (quantity >= 1000000) return (quantity / 1000000).toFixed(1) + "百万";
  if (quantity >= 10000) return (quantity / 10000).toFixed(0) + "万";
  return new Intl.NumberFormat("zh-CN").format(quantity);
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
.card-title {
  font-size: 16px;
  font-weight: bold;
  color: #303133;
}
:deep(.el-descriptions__label) {
  font-weight: bold;
  color: #606266;
  width: 140px;
  background-color: #fafafa;
}
:deep(.el-descriptions__content) {
  color: #303133;
}
.chart-wrapper {
  display: flex;
  flex-direction: column;
  gap: 30px;
}
.chart-row {
  display: flex;
  justify-content: space-between;
  gap: 20px;
}
.chart-container {
  width: 48%;
  min-width: 400px;
  background: #fff;
  padding: 15px;
  border-radius: 4px;
  box-shadow: 0 2px 12px 0 rgba(0, 0, 0, 0.05);
}
.chart-title {
  text-align: center;
  margin-top: 10px;
  font-size: 14px;
  color: #666;
  font-weight: 500;
}
.recommendation-header {
  background-color: #f8f9fa;
  padding: 15px;
  border-radius: 4px;
}
.pagination-container {
  display: flex;
  justify-content: flex-end;
  margin-top: 20px;
}

/* 反馈按钮样式 */
.feedback-buttons {
  display: flex;
  justify-content: center;
  gap: 8px;
}

:deep(.feedback-buttons .el-button) {
  width: 32px;
  height: 32px;
  padding: 0;
  display: flex;
  align-items: center;
  justify-content: center;
}

:deep(.feedback-buttons .el-button--primary) {
  background-color: #409eff;
  border-color: #409eff;
}

:deep(.feedback-buttons .el-button--danger) {
  background-color: #f56c6c;
  border-color: #f56c6c;
}

:deep(.feedback-buttons .el-button.is-disabled) {
  opacity: 0.6;
}

@media (max-width: 1200px) {
  .chart-row {
    flex-direction: column;
  }
  .chart-container {
    width: 100%;
  }
}
</style>
