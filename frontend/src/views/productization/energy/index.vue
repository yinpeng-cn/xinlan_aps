<template>
  <div class="energy-page">
    <el-card shadow="never">
      <template #header>
        <el-tabs v-model="activeTab">
          <el-tab-pane label="产线监控" name="dashboard" />
          <el-tab-pane label="新工艺发现" name="discovery" />
          <el-tab-pane label="智能推荐" name="recommend" />
          <el-tab-pane label="工艺库" name="library" />
          <el-tab-pane label="实测反馈" name="feedback" />
          <el-tab-pane label="设置" name="settings" />
        </el-tabs>
      </template>

      <!-- 产线监控 -->
      <div v-if="activeTab === 'dashboard'">
        <el-row :gutter="16">
          <el-col :span="6">
            <el-card shadow="never">
              <div class="stat-item">
                <div class="stat-label">今日总能耗</div>
                <div class="stat-value">2,847 kWh</div>
              </div>
            </el-card>
          </el-col>
          <el-col :span="6">
            <el-card shadow="never">
              <div class="stat-item">
                <div class="stat-label">最优单耗</div>
                <div class="stat-value">{{ optimalProcess?.energy || 0.78 }}</div>
                <div class="stat-sub">{{ optimalProcess?.code || 'PRM-18-002' }}</div>
              </div>
            </el-card>
          </el-col>
          <el-col :span="6">
            <el-card shadow="never">
              <div class="stat-item">
                <div class="stat-label">工艺库数量</div>
                <div class="stat-value">{{ processes.length }}</div>
              </div>
            </el-card>
          </el-col>
          <el-col :span="6">
            <el-card shadow="never">
              <div class="stat-item">
                <div class="stat-label">稳定合格率</div>
                <div class="stat-value" style="color:#137333">99.2%</div>
              </div>
            </el-card>
          </el-col>
        </el-row>
        <el-card shadow="never" style="margin-top:16px">
          <template #header><span>🔥 烫光机温度实时监控</span></template>
          <div ref="chartRef" style="height:200px"></div>
          <div class="temp-controls">
            <span>实时温度: <strong style="color:#1a73e8;font-size:18px">{{ currentTemp.toFixed(1) }}</strong>°C</span>
            <span>波动σ: <strong :class="tempStd < 2 ? 'text-success' : 'text-danger'">{{ tempStd.toFixed(1) }}°C</strong></span>
            <el-button size="small" @click="toggleTempSim">{{ tempRunning ? '暂停' : '恢复' }}监控</el-button>
          </div>
        </el-card>
      </div>

      <!-- 新工艺发现 -->
      <div v-if="activeTab === 'discovery'">
        <p class="text-muted">🔍 自动识别未入库参数组合（相似度 &lt; 75%）</p>
        <el-button type="warning" @click="simulateNewProcess">模拟新工艺检测</el-button>
        <div v-if="pendingProcesses.length === 0" class="empty-state">
          <el-empty description="暂无待确认新工艺" />
        </div>
        <div v-for="p in pendingProcesses" :key="p.id" class="pending-item">
          <span>{{ p.proposedCode }} | 相似度 {{ p.similarity }}%</span>
          <el-button size="small" type="primary" @click="confirmProcess(p.id)">确认录入</el-button>
        </div>
      </div>

      <!-- 智能推荐 -->
      <div v-if="activeTab === 'recommend'">
        <el-form inline>
          <el-form-item label="白坯布规格">
            <el-select v-model="recSpec" style="width:150px">
              <el-option value="18mm" label="18mm" />
              <el-option value="20mm" label="20mm" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="doRecommend">生成 Top3 推荐</el-button>
          </el-form-item>
        </el-form>
        <div v-if="recResults.length > 0">
          <el-card v-for="r in recResults" :key="r.code" shadow="never" style="margin-bottom:8px">
            <div class="rec-item">
              <div><strong>{{ r.code }}</strong><div class="text-muted small">单耗 {{ r.energy }} kWh/kg | 合格率 {{ r.quality }}%</div></div>
              <el-button size="small" type="success" @click="adoptProcess(r.code)">采纳</el-button>
            </div>
          </el-card>
        </div>
      </div>

      <!-- 工艺库 -->
      <div v-if="activeTab === 'library'">
        <el-table :data="processes" border stripe>
          <el-table-column prop="code" label="工艺编号" width="150">
            <template #default="{ row }"><el-tag size="small" effect="plain">{{ row.code }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="spec" label="规格" width="100" />
          <el-table-column label="参数" width="200">
            <template #default="{ row }">{{ row.params.tempering }}°C / {{ row.params.speed }}m/min</template>
          </el-table-column>
          <el-table-column prop="energy" label="单耗" width="100" />
          <el-table-column label="状态" width="120">
            <template #default="{ row }">
              <el-tag v-if="row.optimal" type="warning">★ 最优</el-tag>
              <el-tag v-else type="primary">Active</el-tag>
            </template>
          </el-table-column>
        </el-table>
        <el-button style="margin-top:12px" @click="ElMessage.info('导出模拟')">导出数据</el-button>
      </div>

      <!-- 实测反馈 -->
      <div v-if="activeTab === 'feedback'" style="max-width:500px">
        <el-form label-width="100px">
          <el-form-item label="工艺">
            <el-select v-model="fbProcessId" style="width:100%">
              <el-option v-for="p in processes" :key="p.id" :value="p.id" :label="p.code" />
            </el-select>
          </el-form-item>
          <el-form-item label="实际能耗">
            <el-input-number v-model="fbEnergy" :step="0.01" style="width:100%" />
          </el-form-item>
          <el-form-item label="产量(kg)">
            <el-input-number v-model="fbOutput" :step="0.01" style="width:100%" />
          </el-form-item>
          <el-form-item>
            <el-button type="success" @click="submitFeedback">提交实测数据</el-button>
          </el-form-item>
        </el-form>
        <div v-if="fbResult" :class="fbResult.success ? 'alert-success' : 'alert-info'" class="feedback-result">
          {{ fbResult.msg }}
        </div>
      </div>

      <!-- 设置 -->
      <div v-if="activeTab === 'settings'" style="max-width:400px">
        <el-form label-width="120px">
          <el-form-item label="相似度阈值">
            <el-input-number v-model="similarityThreshold" :step="0.05" :min="0.5" :max="1" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="ElMessage.success('定制包配置已保存')">保存配置</el-button>
          </el-form-item>
        </el-form>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { ElMessage } from "element-plus";

defineOptions({ name: "EnergyProduct" });

const activeTab = ref("dashboard");
const currentTemp = ref(142.3);
const tempRunning = ref(true);
let tempInterval: any = null;

interface Process {
  id: number; code: string; spec: string;
  params: { tempering: number; speed: number; times: number };
  energy: number; quality: number; optimal: boolean;
}

const processes = ref<Process[]>([
  { id: 1, code: "PRM-18-001", spec: "18mm", params: { tempering: 140, speed: 18, times: 3 }, energy: 0.85, quality: 98.5, optimal: false },
  { id: 2, code: "PRM-18-002", spec: "18mm", params: { tempering: 142, speed: 20, times: 3 }, energy: 0.78, quality: 97.2, optimal: true },
  { id: 3, code: "PRM-20-001", spec: "20mm", params: { tempering: 150, speed: 19, times: 4 }, energy: 0.92, quality: 96.8, optimal: true },
]);

const optimalProcess = computed(() => processes.value.find(p => p.optimal) || processes.value[0]);
const tempStd = computed(() => {
  const recent = tempHistory.slice(-10);
  const avg = recent.reduce((a, b) => a + b, 0) / recent.length;
  return Math.sqrt(recent.reduce((sq, n) => sq + Math.pow(n - avg, 2), 0) / recent.length);
});

const tempHistory = ref<number[]>([]);
for (let i = 0; i < 20; i++) tempHistory.value.push(140 + Math.random() * 4);

function startTempSimulation() {
  tempInterval = setInterval(() => {
    const last = tempHistory.value[tempHistory.value.length - 1] || 142;
    let newVal = last + (Math.random() - 0.5) * 1.2;
    newVal = Math.min(144, Math.max(139, newVal));
    tempHistory.value.push(newVal);
    if (tempHistory.value.length > 20) tempHistory.value.shift();
    currentTemp.value = newVal;
  }, 2000);
}

function toggleTempSim() {
  if (tempInterval) { clearInterval(tempInterval); tempInterval = null; tempRunning.value = false; }
  else { startTempSimulation(); tempRunning.value = true; }
}

const pendingProcesses = ref<any[]>([]);
function simulateNewProcess() {
  const newProc = { id: Date.now(), spec: "18mm", params: { tempering: 148, speed: 19, times: 3 }, similarity: (60 + Math.random() * 14).toFixed(1), proposedCode: `PRM-${Math.floor(Math.random()*100)}` };
  pendingProcesses.value.push(newProc);
  ElMessage.warning(`检测到新工艺相似度 ${newProc.similarity}%`);
}
function confirmProcess(id: number) {
  const idx = pendingProcesses.value.findIndex((p: any) => p.id === id);
  if (idx >= 0) {
    const p = pendingProcesses.value[idx];
    processes.value.push({ id: Date.now(), code: p.proposedCode, spec: p.spec, params: p.params, energy: parseFloat((Math.random() * 0.3 + 0.7).toFixed(2)), quality: 98, optimal: false });
    pendingProcesses.value.splice(idx, 1);
    ElMessage.success(`工艺 ${p.proposedCode} 已录入`);
  }
}

const recSpec = ref("18mm");
const recResults = ref<any[]>([]);
function doRecommend() {
  const candidates = processes.value.filter(p => p.spec === recSpec.value).sort((a, b) => a.energy - b.energy).slice(0, 3);
  recResults.value = candidates;
  if (candidates.length === 0) ElMessage.warning("暂无数据");
}
function adoptProcess(code: string) { ElMessage.success(`已采纳工艺 ${code}，参数下发至PLC`); }

const fbProcessId = ref(1);
const fbEnergy = ref(0);
const fbOutput = ref(0);
const fbResult = ref<{ success: boolean; msg: string } | null>(null);
function submitFeedback() {
  if (!fbEnergy.value || !fbOutput.value) { ElMessage.error("请完整填写"); return; }
  const weight = fbEnergy.value / fbOutput.value;
  const target = processes.value.find(p => p.id === fbProcessId.value);
  if (!target) return;
  const currentMin = Math.min(...processes.value.filter(p => p.spec === target.spec).map(p => p.energy));
  if (weight < currentMin) {
    target.energy = parseFloat(weight.toFixed(2));
    target.optimal = true;
    processes.value.forEach(p => { if (p.spec === target.spec && p.id !== target.id) p.optimal = false; });
    fbResult.value = { success: true, msg: `🎉 进化成功！新单耗 ${weight.toFixed(2)} kWh/kg` };
    ElMessage.success("工艺进化成功");
  } else {
    fbResult.value = { success: false, msg: `实测单耗 ${weight.toFixed(2)}，未超越最优(${currentMin.toFixed(2)})` };
  }
}

const similarityThreshold = ref(0.75);
const chartRef = ref<HTMLElement | null>(null);

onMounted(() => { startTempSimulation(); });
onUnmounted(() => { if (tempInterval) clearInterval(tempInterval); });
</script>

<style scoped lang="scss">
.energy-page { padding: 8px 0; }
.stat-item { text-align: center; padding: 8px 0; }
.stat-label { font-size: 12px; color: #999; margin-bottom: 4px; }
.stat-value { font-size: 24px; font-weight: 700; }
.stat-sub { font-size: 12px; color: #999; }
.temp-controls { display: flex; gap: 16px; align-items: center; margin-top: 12px; flex-wrap: wrap; font-size: 14px; }
.text-success { color: #137333; }
.text-danger { color: #dc2626; }
.empty-state { padding: 40px 0; }
.pending-item { display: flex; justify-content: space-between; align-items: center; padding: 12px 16px; border: 1px solid #e8eaed; border-radius: 8px; margin-bottom: 8px; }
.rec-item { display: flex; justify-content: space-between; align-items: center; }
.feedback-result { padding: 12px; border-radius: 8px; margin-top: 12px; }
.alert-success { background: #e6f4ea; color: #137333; }
.alert-info { background: #e8f0fe; color: #1a73e8; }
</style>
