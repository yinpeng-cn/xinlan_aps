<!-- 紧急插单管理 -->
<template>
  <div class="app-container">
    <div class="page-header">
      <h2 class="page-title">紧急插单管理</h2>
    </div>

    <!-- 紧急订单表单 -->
    <el-card class="mb-4">
      <template #header><span class="card-title">紧急订单信息</span></template>
      <el-row :gutter="20">
        <el-col :span="8">
          <el-form-item label="订单编号">
            <el-input v-model="rushOrder.order_no" placeholder="输入订单号" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="客户等级">
            <el-select v-model="rushOrder.level" style="width:100%">
              <el-option label="A级(优先)" value="A" />
              <el-option label="B级" value="B" />
              <el-option label="C级" value="C" />
            </el-select>
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="要求交期">
            <el-date-picker v-model="rushOrder.delivery_date" type="date" style="width:100%" value-format="YYYY-MM-DD" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="产品编码">
            <el-input v-model="rushOrder.product_code" placeholder="输入产品编码" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="数量">
            <el-input-number v-model="rushOrder.quantity" :min="1" style="width:100%" />
          </el-form-item>
        </el-col>
        <el-col :span="8">
          <el-form-item label="工序">
            <el-select v-model="rushOrder.process" style="width:100%">
              <el-option label="染色" value="dyeing" />
              <el-option label="织造" value="weaving" />
            </el-select>
          </el-form-item>
        </el-col>
      </el-row>
      <div class="form-footer">
        <el-button type="warning" :loading="analyzing" @click="analyzeImpact">
          <el-icon><Search /></el-icon>{{ analyzing ? '影响分析中...' : '影响分析' }}
        </el-button>
      </div>
    </el-card>

    <!-- 影响分析结果 -->
    <el-card v-if="rushAnalysis" class="mb-4">
      <template #header><span class="card-title">影响分析结果</span></template>
      <el-row :gutter="20">
        <!-- 受影响订单 -->
        <el-col :span="12">
          <div class="impact-orders-box">
            <div class="impact-title">受影响订单 ({{ rushAnalysis.impactOrders?.length || 0 }})</div>
            <div class="impact-list">
              <div
                v-for="order in (rushAnalysis.impactOrders || [])"
                :key="order.id"
                class="impact-item"
              >
                <span class="order-no">{{ order.no }}</span>
                <span class="delay-tag">延期 {{ order.delayDays }} 天</span>
              </div>
              <div v-if="!rushAnalysis.impactOrders?.length" class="no-impact">无受影响订单</div>
            </div>
          </div>
        </el-col>
        <!-- 推荐信息 -->
        <el-col :span="12">
          <div class="suggest-cards">
            <div class="suggest-card blue">
              <div class="suggest-label">推荐插入时间</div>
              <div class="suggest-val">{{ rushAnalysis.suggestTime }}</div>
            </div>
            <div class="suggest-card yellow">
              <div class="suggest-label">预计总延期</div>
              <div class="suggest-val">{{ rushAnalysis.totalDelay }} 天</div>
            </div>
            <div class="suggest-card green">
              <div class="suggest-label">推荐设备</div>
              <div class="suggest-val">{{ rushAnalysis.suggestEquipment }}</div>
            </div>
          </div>
        </el-col>
      </el-row>
      <div class="analysis-footer">
        <el-button @click="resetForm">取消</el-button>
        <el-button type="warning" :loading="confirming" @click="confirmRush">
          确认插单并局部重排
        </el-button>
      </div>
    </el-card>

    <!-- 成功结果 -->
    <el-card v-if="insertSuccess">
      <el-result icon="success" title="插单成功" sub-title="紧急订单已插入排程，相关任务已重新安排">
        <template #extra>
          <el-button type="primary" @click="resetForm">继续插单</el-button>
        </template>
      </el-result>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { Search } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { analyzeRushOrderImpact, confirmRushOrder } from "@/api/module_schedule";

defineOptions({ name: "ScheduleRush", inheritAttrs: false });

const rushOrder = ref({
  order_no: "",
  level: "A",
  delivery_date: "",
  product_code: "",
  quantity: 1,
  process: "dyeing",
});

const rushAnalysis = ref<any>(null);
const analyzing = ref(false);
const confirming = ref(false);
const insertSuccess = ref(false);

const analyzeImpact = async () => {
  if (!rushOrder.value.order_no || !rushOrder.value.product_code) {
    ElMessage.warning("请填写订单编号和产品编码");
    return;
  }
  analyzing.value = true;
  try {
    const res = await analyzeRushOrderImpact(rushOrder.value);
    if (res.data?.data) {
      rushAnalysis.value = res.data.data;
    }
  } catch (error) {
    console.error("分析失败:", error);
  } finally {
    analyzing.value = false;
  }
};

const confirmRush = async () => {
  confirming.value = true;
  try {
    const res = await confirmRushOrder(rushOrder.value);
    if (res.data?.data || res.data?.code === 0) {
      insertSuccess.value = true;
      rushAnalysis.value = null;
      ElMessage.success("插单成功");
    }
  } catch (error) {
    console.error("插单失败:", error);
  } finally {
    confirming.value = false;
  }
};

const resetForm = () => {
  rushOrder.value = { order_no: "", level: "A", delivery_date: "", product_code: "", quantity: 1, process: "dyeing" };
  rushAnalysis.value = null;
  insertSuccess.value = false;
};
</script>

<style scoped lang="scss">
.page-header { margin-bottom: 16px; .page-title { font-size: 22px; font-weight: bold; color: #303133; margin: 0; } }
.mb-4 { margin-bottom: 16px; }
.card-title { font-size: 15px; font-weight: 600; }
.form-footer { display: flex; justify-content: flex-end; margin-top: 8px; }

.impact-orders-box {
  border: 1px solid #fbc4c4; border-radius: 8px; overflow: hidden;
  .impact-title { background: #fef0f0; color: #c0392b; font-weight: 600; font-size: 13px; padding: 10px 14px; }
  .impact-list { padding: 8px 0; max-height: 200px; overflow-y: auto;
    .impact-item { display: flex; justify-content: space-between; padding: 8px 14px; border-bottom: 1px solid #fff5f5;
      &:last-child { border-bottom: none; }
      .order-no { font-weight: 500; font-size: 13px; }
      .delay-tag { color: #f56c6c; font-size: 12px; }
    }
    .no-impact { text-align: center; color: #c0c4cc; padding: 16px; font-size: 13px; }
  }
}

.suggest-cards { display: flex; flex-direction: column; gap: 12px;
  .suggest-card { padding: 12px 16px; border-radius: 8px;
    .suggest-label { font-size: 12px; margin-bottom: 4px; }
    .suggest-val { font-size: 18px; font-weight: bold; }
    &.blue { background: #ecf5ff; .suggest-label { color: #5b8ff9; } .suggest-val { color: #1d6fa4; } }
    &.yellow { background: #fdf6ec; .suggest-label { color: #e6a23c; } .suggest-val { color: #b7780a; } }
    &.green { background: #f0f9eb; .suggest-label { color: #67c23a; } .suggest-val { color: #3d8b1e; } }
  }
}

.analysis-footer { display: flex; justify-content: flex-end; gap: 10px; margin-top: 16px; }
</style>
