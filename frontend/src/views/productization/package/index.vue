<template>
  <div class="package-page">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span><strong>L2 定制包配置</strong> · 文件上传与版本管理</span>
          <el-button type="primary" size="small" @click="showUpload = true">上传新定制包</el-button>
        </div>
      </template>
      <el-table :data="packages" border stripe>
        <el-table-column label="包名称" min-width="200">
          <template #default="{ row }">
            <div>
              <strong>{{ row.name }}</strong>
              <div class="text-muted small">{{ row.description }}</div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="所属产品" width="130">
          <template #default="{ row }">
            <el-tag :type="row.productCode === 'dyeing' ? 'success' : 'primary'" size="small">
              {{ row.productCode === 'dyeing' ? '印染能效' : '智能排产' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="version" label="版本" width="90" />
        <el-table-column prop="fileName" label="文件名" width="200">
          <template #default="{ row }"><code>{{ row.fileName }}</code></template>
        </el-table-column>
        <el-table-column prop="uploadTime" label="上传时间" width="120" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'active' ? 'success' : 'info'" size="small">
              {{ row.status === 'active' ? '已启用' : '已停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.status !== 'active'" size="small" type="success" @click="togglePackage(row, 'active')">启用</el-button>
            <el-button v-else size="small" type="warning" @click="togglePackage(row, 'disabled')">停用</el-button>
            <el-button size="small" @click="rollback(row)">回退</el-button>
            <el-button size="small" @click="download(row)">下载</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 上传对话框 -->
    <el-dialog v-model="showUpload" title="上传定制包" width="400px">
      <el-form label-width="100px">
        <el-form-item label="选择产品">
          <el-select v-model="uploadProduct" style="width:100%">
            <el-option value="dyeing" label="印染能效优化" />
            <el-option value="scheduling" label="智能排产" />
          </el-select>
        </el-form-item>
        <el-form-item label="定制包文件">
          <el-upload ref="uploadRef" :auto-upload="false" :limit="1" accept=".zip">
            <el-button type="primary">选择文件</el-button>
            <template #tip><div class="el-upload__tip">支持上传策略配置、规则文件、扩展点定义</div></template>
          </el-upload>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showUpload = false">取消</el-button>
        <el-button type="primary" @click="doUpload">上传并部署</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { ElMessage } from "element-plus";

defineOptions({ name: "PackageConfig" });

const showUpload = ref(false);
const uploadProduct = ref("dyeing");
const uploadRef = ref<any>(null);

const packages = ref([
  { id: "pkg1", name: "印染能效优化策略包", productCode: "dyeing", version: "v2.3.1", fileName: "dyeing_optimizer_v2.3.1.zip", status: "active", uploadTime: "2025-03-10", description: "金工排产规则+PLM适配配置" },
  { id: "pkg2", name: "智能排产动态重排包", productCode: "scheduling", version: "v1.4.0", fileName: "scheduling_reschedule_v1.4.0.zip", status: "active", uploadTime: "2025-03-12", description: "紧急插单权重、贪心加速策略" },
]);

function togglePackage(pkg: any, newStatus: string) {
  pkg.status = newStatus;
  ElMessage.success(`已${newStatus === 'active' ? '启用' : '停用'}定制包: ${pkg.name}`);
}
function rollback(pkg: any) {
  ElMessage.info("版本回退操作已触发");
  setTimeout(() => ElMessage.success("回退完成，当前生效包已切换"), 1000);
}
function download(pkg: any) {
  ElMessage.info(`正在下载 ${pkg.fileName} (模拟)`);
}
function doUpload() {
  const newPkg = {
    id: "pkg_" + Date.now(),
    name: uploadProduct.value === "dyeing" ? "印染能效定制包" : "排产策略定制包",
    productCode: uploadProduct.value,
    version: "v1.0.0",
    fileName: "uploaded_package.zip",
    status: "disabled",
    uploadTime: new Date().toISOString().slice(0, 10),
    description: "通过Web上传的定制包"
  };
  packages.value.push(newPkg);
  ElMessage.success("定制包上传成功");
  showUpload.value = false;
}
</script>

<style scoped lang="scss">
.package-page { padding: 8px 0; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
.text-muted { font-size: 12px; color: #999; }
code { background: #f5f6fa; padding: 2px 6px; border-radius: 4px; font-size: 12px; }
</style>
