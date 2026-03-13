<!-- 创建/编辑排程方案 -->
<template>
  <div class="app-container">
    <div class="page-header">
      <div>
        <h2 class="page-title">{{ isEdit ? '编辑方案' : '创建新方案' }}</h2>
        <p class="page-subtitle">{{ isEdit ? '修改方案信息' : '创建一个新的排程方案' }}</p>
      </div>
      <div class="header-actions">
        <el-button @click="goBack">
          <el-icon><ArrowLeft /></el-icon>返回
        </el-button>
      </div>
    </div>

    <el-card class="form-card">
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-width="100px"
        class="scenario-form"
      >
        <el-form-item label="方案名称" prop="name">
          <el-input
            v-model="form.name"
            placeholder="请输入方案名称"
            maxlength="50"
            show-word-limit
            style="width: 400px"
          />
        </el-form-item>

        <el-form-item label="方案描述" prop="description">
          <el-input
            v-model="form.description"
            type="textarea"
            placeholder="请输入方案描述（可选）"
            maxlength="200"
            show-word-limit
            :rows="3"
            style="width: 400px"
          />
        </el-form-item>

        <el-form-item label="排程参数">
          <el-collapse v-model="activeCollapse" style="width: 400px">
            <el-collapse-item title="设置排程参数" name="params">
              <el-form :model="form.params" label-width="120px" size="small">
                <el-form-item label="排程天数">
                  <el-input-number v-model="form.params.schedule_days" :min="1" :max="365" />
                </el-form-item>
                <el-form-item label="交期权重">
                  <el-slider v-model="form.params.date_weight" :min="0" :max="100" show-input />
                </el-form-item>
                <el-form-item label="客户等级权重">
                  <el-slider v-model="form.params.customer_weight" :min="0" :max="100" show-input />
                </el-form-item>
                <el-form-item label="订单金额权重">
                  <el-slider v-model="form.params.amount_weight" :min="0" :max="100" show-input />
                </el-form-item>
                <el-form-item label="物料齐套权重">
                  <el-slider v-model="form.params.material_weight" :min="0" :max="100" show-input />
                </el-form-item>
              </el-form>
            </el-collapse-item>
          </el-collapse>
        </el-form-item>

        <el-form-item label="设为当前" v-if="isEdit">
          <el-switch
            v-model="form.is_current"
            active-text="是"
            inactive-text="否"
          />
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :loading="submitting" @click="handleSubmit">
            {{ isEdit ? '保存修改' : '创建方案' }}
          </el-button>
          <el-button @click="goBack">取消</el-button>
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { ArrowLeft } from "@element-plus/icons-vue";
import { createScenario, updateScenario, getScenarios } from "@/api/module_schedule";

const route = useRoute();
const router = useRouter();

const isEdit = ref(false);
const scenarioId = ref<number | null>(null);
const submitting = ref(false);
const formRef = ref<any>(null);
const activeCollapse = ref<string[]>([]);

const form = reactive({
  name: "",
  description: "",
  is_current: false,
  params: {
    schedule_days: 60,
    date_weight: 30,
    customer_weight: 25,
    amount_weight: 20,
    material_weight: 10,
  },
});

const rules = {
  name: [
    { required: true, message: "请输入方案名称", trigger: "blur" },
    { min: 2, max: 50, message: "长度在 2 到 50 个字符", trigger: "blur" },
  ],
};

onMounted(() => {
  const id = route.query.id;
  if (id) {
    isEdit.value = true;
    scenarioId.value = Number(id);
    loadScenarioData(Number(id));
  }
});

const loadScenarioData = async (id: number) => {
  try {
    const res = await getScenarios();
    if (res.data?.data) {
      const scenario = res.data.data.find((s: any) => s.id === id);
      if (scenario) {
        form.name = scenario.name;
        form.description = scenario.description || "";
        form.is_current = scenario.is_current;
        // 加载参数
        if (scenario.params) {
          form.params.schedule_days = scenario.params.schedule_days ?? 60;
          form.params.date_weight = scenario.params.date_weight ?? 30;
          form.params.customer_weight = scenario.params.customer_weight ?? 25;
          form.params.amount_weight = scenario.params.amount_weight ?? 20;
          form.params.material_weight = scenario.params.material_weight ?? 10;
        }
      }
    }
  } catch (error) {
    console.error("加载方案数据失败:", error);
    ElMessage.error("加载方案数据失败");
  }
};

const handleSubmit = async () => {
  const valid = await formRef.value?.validate().catch(() => false);
  if (!valid) return;

  submitting.value = true;
  try {
    // 构建提交数据
    const submitData = {
      name: form.name,
      description: form.description,
      params: {
        schedule_days: form.params.schedule_days,
        date_weight: form.params.date_weight,
        customer_weight: form.params.customer_weight,
        amount_weight: form.params.amount_weight,
        material_weight: form.params.material_weight,
      },
    };
    console.log("提交数据:", submitData);
    
    if (isEdit.value && scenarioId.value) {
      const res = await updateScenario(scenarioId.value, {
        ...submitData,
        is_current: form.is_current,
      });
      console.log("更新响应:", res.data);
      if (res.data?.data?.success) {
        ElMessage.success("修改成功");
        goBack(true);
      } else {
        ElMessage.error(res.data?.data?.message || "修改失败");
      }
    } else {
      const res = await createScenario(submitData);
      console.log("创建响应:", res.data);
      if (res.data?.data?.id) {
        ElMessage.success("创建成功");
        try {
          await ElMessageBox.confirm(
            "方案创建成功，是否立即前往排程页面？",
            "提示",
            { confirmButtonText: "前往排程", cancelButtonText: "留在当前页" }
          );
          router.push({ name: "ScheduleExecute" });
        } catch {
          goBack(true);
        }
      }
    }
  } catch (error) {
    console.error("提交失败:", error);
    ElMessage.error("操作失败");
  } finally {
    submitting.value = false;
  }
};

const goBack = (refresh = false) => {
  router.push({ 
    path: "/schedule/compare",
    query: refresh ? { _t: Date.now() } : undefined
  });
};
</script>

<style scoped lang="scss">
.app-container {
  padding: 16px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 16px;

  .page-title {
    font-size: 22px;
    font-weight: bold;
    color: #303133;
    margin: 0;
  }

  .page-subtitle {
    font-size: 13px;
    color: #909399;
    margin-top: 4px;
  }

  .header-actions {
    display: flex;
    gap: 10px;
  }
}

.form-card {
  max-width: 600px;
}

.scenario-form {
  padding: 20px 0;
}
</style>
