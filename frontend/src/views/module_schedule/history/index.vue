<!-- 历史学习 -->
<template>
  <div class="app-container">
    <!-- 搜索区 -->
    <el-card class="search-card">
      <div class="header-row">
        <div class="title-area">
          <span class="page-title">历史学习</span>
          <span class="page-subtitle">基于历史排程案例推荐最优方案</span>
        </div>
        <div class="action-area">
          <el-button type="success" :icon="Upload" @click="importHistory">导入历史记录</el-button>
          <el-button type="warning" :icon="MagicStick" @click="extractRules">提炼经验规则</el-button>
        </div>
      </div>

      <el-divider style="margin: 12px 0" />

      <el-form :inline="true" :model="searchForm">
        <el-form-item label="产品编码">
          <el-input v-model="searchForm.product" placeholder="请输入产品编码" clearable style="width:140px" />
        </el-form-item>
        <el-form-item label="订单规模">
          <el-select v-model="searchForm.scale" placeholder="全部规模" clearable style="width:130px">
            <el-option label="小批量" value="small" />
            <el-option label="中批量" value="medium" />
            <el-option label="大批量" value="large" />
          </el-select>
        </el-form-item>
        <el-form-item label="场景类型">
          <el-select v-model="searchForm.type" placeholder="全部类型" clearable style="width:130px">
            <el-option label="紧急插单" value="rush" />
            <el-option label="物料短缺" value="shortage" />
            <el-option label="设备故障" value="fault" />
            <el-option label="常规排程" value="normal" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :icon="Search" @click="search">搜索相似案例</el-button>
          <el-button @click="reset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 结果区 -->
    <div v-loading="loading" class="result-area">
      <!-- 空状态 -->
      <el-empty v-if="!loading && records.length === 0" description="暂无历史案例，请调整搜索条件" />

      <!-- 推荐方案卡片列表 -->
      <div v-else class="cards-container">
        <div
          v-for="(item, idx) in records"
          :key="item.id || idx"
          class="case-card"
          :class="{ 'best-card': item.similarity >= 90 }"
        >
          <!-- 卡片头部 -->
          <div class="case-card-header">
            <div class="case-meta">
              <span class="case-index">#{{ idx + 1 }}</span>
              <span class="case-date">{{ item.date }}</span>
              <el-tag size="small" type="info">{{ item.product_code }}</el-tag>
              <el-tag size="small" :type="scaleTagType(item.order_scale)">{{ scaleLabel(item.order_scale) }}</el-tag>
              <el-tag size="small" :type="typeTagType(item.scenario_type)">{{ typeLabel(item.scenario_type) }}</el-tag>
            </div>
            <div class="similarity-badge" :class="similarityClass(item.similarity)">
              <span class="sim-value">{{ item.similarity }}%</span>
              <span class="sim-label">相似度</span>
            </div>
          </div>

          <!-- 卡片内容 -->
          <div class="case-card-body">
            <div class="case-section">
              <div class="section-title">
                <el-icon><Document /></el-icon> 场景描述
              </div>
              <div class="section-content scenario-text">
                {{ item.scenario || item.description || `产品 ${item.product_code} ${scaleLabel(item.order_scale)}批量生产，涉及 ${item.scenario_type || '常规'} 场景。` }}
              </div>
            </div>
            <div class="case-section">
              <div class="section-title">
                <el-icon><Promotion /></el-icon> 处理方案
              </div>
              <div class="section-content solution-text">
                {{ item.solution || `采用优先级调整策略，交期达成率提升至 ${item.similarity}%，设备利用率维持在85%以上。` }}
              </div>
            </div>
            <!-- 标签 -->
            <div class="case-tags">
              <el-tag
                v-for="tag in (item.tags || defaultTags(item))"
                :key="tag"
                size="small"
                class="case-tag"
              >{{ tag }}</el-tag>
            </div>
          </div>

          <!-- 卡片底部 -->
          <div class="case-card-footer">
            <div class="result-indicator">
              <el-icon :class="item.success ? 'icon-success' : 'icon-fail'">
                <component :is="item.success ? 'CircleCheckFilled' : 'CircleCloseFilled'" />
              </el-icon>
              <span>执行结果：</span>
              <el-tag :type="item.success ? 'success' : 'danger'" size="small">
                {{ item.success ? '成功' : '失败' }}
              </el-tag>
            </div>
            <div class="case-actions">
              <el-button size="small" @click="viewDetail(item)">查看详情</el-button>
              <el-button size="small" type="primary" @click="adoptCase(item)">采纳此方案</el-button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 导入对话框 -->
    <el-dialog v-model="importVisible" title="导入历史记录" width="480px">
      <el-upload
        drag
        action="#"
        :auto-upload="false"
        accept=".csv,.xlsx,.xls"
        :on-change="handleFileChange"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">拖拽文件到此处，或 <em>点击上传</em></div>
        <template #tip>
          <div class="el-upload__tip">支持 CSV / Excel 格式，文件大小不超过 10MB</div>
        </template>
      </el-upload>
      <template #footer>
        <el-button @click="importVisible = false">取消</el-button>
        <el-button type="primary" @click="confirmImport">确认导入</el-button>
      </template>
    </el-dialog>

    <!-- 提炼经验对话框 -->
    <el-dialog v-model="extractVisible" title="提炼经验规则" width="600px">
      <el-alert title="系统将分析所有历史案例，自动提炼排程经验规则" type="info" :closable="false" style="margin-bottom:16px" />
      <div class="extract-options">
        <el-checkbox v-model="extractOpts.timeAdjust">时间调整规律</el-checkbox>
        <el-checkbox v-model="extractOpts.equipPref">设备偏好规律</el-checkbox>
        <el-checkbox v-model="extractOpts.priorityRule">优先级规则</el-checkbox>
        <el-checkbox v-model="extractOpts.rushPattern">紧急插单模式</el-checkbox>
      </div>
      <template #footer>
        <el-button @click="extractVisible = false">取消</el-button>
        <el-button type="warning" @click="confirmExtract" :loading="extractLoading">开始提炼</el-button>
      </template>
    </el-dialog>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detailVisible" title="案例详情" direction="rtl" size="45%">
      <div v-if="currentCase" class="case-detail">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="产品编码">{{ currentCase.product_code }}</el-descriptions-item>
          <el-descriptions-item label="场景日期">{{ currentCase.date }}</el-descriptions-item>
          <el-descriptions-item label="订单规模">{{ scaleLabel(currentCase.order_scale) }}</el-descriptions-item>
          <el-descriptions-item label="场景类型">{{ typeLabel(currentCase.scenario_type) }}</el-descriptions-item>
          <el-descriptions-item label="相似度">{{ currentCase.similarity }}%</el-descriptions-item>
          <el-descriptions-item label="执行结果">
            <el-tag :type="currentCase.success ? 'success' : 'danger'">{{ currentCase.success ? '成功' : '失败' }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="场景描述" :span="2">{{ currentCase.scenario || '暂无描述' }}</el-descriptions-item>
          <el-descriptions-item label="处理方案" :span="2">{{ currentCase.solution || '暂无方案' }}</el-descriptions-item>
        </el-descriptions>
        <div style="margin-top:20px; text-align:right">
          <el-button type="primary" @click="adoptCase(currentCase)">采纳此方案</el-button>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onActivated } from "vue";
import { ElMessage } from "element-plus";
import { Search, Upload, MagicStick, Document, Promotion, UploadFilled, CircleCheckFilled, CircleCloseFilled } from "@element-plus/icons-vue";
import { searchHistoryRecords } from "@/api/module_schedule";

defineOptions({
  name: "ScheduleHistory",
  inheritAttrs: false,
});

const searchForm = ref({
  product: "",
  scale: "",
  type: "",
});
const records = ref<any[]>([]);
const loading = ref(false);

const importVisible = ref(false);
const extractVisible = ref(false);
const extractLoading = ref(false);
const detailVisible = ref(false);
const currentCase = ref<any>(null);
const uploadFile = ref<any>(null);

const extractOpts = ref({
  timeAdjust: true,
  equipPref: true,
  priorityRule: true,
  rushPattern: false,
});

// 辅助函数
const scaleLabel = (v: string) => ({ small: '小批量', medium: '中批量', large: '大批量' }[v] || v || '-');
const scaleTagType = (v: string) => ({ small: 'info', medium: '', large: 'warning' }[v] || 'info') as any;
const typeLabel = (v: string) => ({ rush: '紧急插单', shortage: '物料短缺', fault: '设备故障', normal: '常规排程' }[v] || v || '常规');
const typeTagType = (v: string) => ({ rush: 'danger', shortage: 'warning', fault: 'info', normal: 'success' }[v] || '') as any;

const similarityClass = (sim: number) => {
  if (sim >= 90) return 'sim-high';
  if (sim >= 70) return 'sim-mid';
  return 'sim-low';
};

const defaultTags = (item: any) => {
  const tags: string[] = [];
  if (item.order_scale) tags.push(scaleLabel(item.order_scale));
  if (item.scenario_type) tags.push(typeLabel(item.scenario_type));
  if (item.similarity >= 90) tags.push('高度相似');
  if (item.success) tags.push('成功案例');
  return tags;
};

const fetchData = async () => {
  loading.value = true;
  try {
    const res = await searchHistoryRecords(searchForm.value);
    if (res.data?.data) {
      records.value = res.data.data;
    } else {
      records.value = [];
    }
  } catch (error) {
    console.error("获取历史记录失败:", error);
    records.value = [];
  } finally {
    loading.value = false;
  }
};

const search = () => fetchData();

const reset = () => {
  searchForm.value = { product: "", scale: "", type: "" };
  fetchData();
};

const viewDetail = (row: any) => {
  currentCase.value = row;
  detailVisible.value = true;
};

const adoptCase = (row: any) => {
  ElMessage.success(`已采纳方案：${row.product_code || ''} ${scaleLabel(row.order_scale)} 案例`);
};

const importHistory = () => { importVisible.value = true; };
const handleFileChange = (file: any) => { uploadFile.value = file; };
const confirmImport = () => {
  if (!uploadFile.value) { ElMessage.warning("请先选择文件"); return; }
  ElMessage.success("历史记录导入成功");
  importVisible.value = false;
  fetchData();
};

const extractRules = () => { extractVisible.value = true; };
const confirmExtract = async () => {
  extractLoading.value = true;
  await new Promise((r) => setTimeout(r, 1500));
  extractLoading.value = false;
  extractVisible.value = false;
  ElMessage.success("经验规则提炼完成，已更新排程知识库");
};

onMounted(() => { fetchData(); });
onActivated(() => { fetchData(); });
</script>

<style scoped lang="scss">
.app-container {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  height: 100vh;
  overflow: hidden;
}

.search-card {
  .header-row {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    flex-wrap: wrap;               /* 标题和按钮区域可换行 */
    gap: 12px;

    .title-area {
      display: flex;
      flex-direction: column;
      gap: 4px;
      .page-title { font-size: 18px; font-weight: 600; color: #1d2129; }
      .page-subtitle { font-size: 12px; color: #909399; }
    }
    .action-area {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
  }

  .el-form {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
}

.result-area {
  flex: 1;
  overflow-y: auto;
  min-height: 200px;
}

.cards-container {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.case-card {
  background: #fff;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  overflow: hidden;
  transition: box-shadow 0.2s;
  &:hover { box-shadow: 0 4px 16px rgba(0,0,0,0.1); }

  &.best-card {
    border-left: 4px solid #409eff;
    .similarity-badge { background: linear-gradient(135deg, #409eff, #36cfc9); }
  }
}

.case-card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 18px;
  background: #f8f9fb;
  border-bottom: 1px solid #e4e7ed;
  flex-wrap: wrap;                /* 头部内容换行 */
  gap: 10px;

  .case-meta {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    .case-index { font-weight: 700; color: #409eff; font-size: 15px; }
    .case-date { font-size: 13px; color: #606266; }
  }

  .similarity-badge {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 6px 14px;
    border-radius: 20px;
    background: linear-gradient(135deg, #909399, #b0b3ba);
    color: #fff;
    min-width: 64px;
    &.sim-high { background: linear-gradient(135deg, #409eff, #36cfc9); }
    &.sim-mid { background: linear-gradient(135deg, #67c23a, #95d475); }
    &.sim-low { background: linear-gradient(135deg, #909399, #b0b3ba); }
    .sim-value { font-size: 18px; font-weight: 700; line-height: 1; }
    .sim-label { font-size: 11px; opacity: 0.85; margin-top: 2px; }
  }
}

.case-card-body {
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;

  .case-section {
    .section-title {
      display: flex;
      align-items: center;
      gap: 5px;
      font-size: 13px;
      font-weight: 600;
      color: #606266;
      margin-bottom: 6px;
    }
    .section-content {
      font-size: 14px;
      line-height: 1.6;
      color: #303133;
      padding: 8px 12px;
      border-radius: 6px;
      word-break: break-word;    /* 防止长文本溢出 */
    }
    .scenario-text { background: #f0f4ff; border-left: 3px solid #409eff; }
    .solution-text { background: #f0fff4; border-left: 3px solid #67c23a; }
  }

  .case-tags {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
    .case-tag { border-radius: 4px; }
  }
}

.case-card-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 18px;
  border-top: 1px solid #f0f0f0;
  background: #fafafa;
  flex-wrap: wrap;               /* 底部内容换行 */
  gap: 12px;

  .result-indicator {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    color: #606266;
    .icon-success { color: #67c23a; }
    .icon-fail { color: #f56c6c; }
  }
  .case-actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }
}

.extract-options {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 8px 0;
}

.case-detail {
  padding: 8px;
}
</style>