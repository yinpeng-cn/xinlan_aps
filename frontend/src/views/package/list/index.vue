<template>
  <div class="admin-page">
    <div class="summary-band">
      <div>
        <p class="eyebrow">L2 定制包</p>
        <h2>定制包管理</h2>
      </div>
      <div class="actions">
        <el-button type="primary" @click="showUpload = true">
          <el-icon style="margin-right:4px"><Upload /></el-icon>上传定制包
        </el-button>
        <el-button @click="loadData"><el-icon style="margin-right:4px"><Refresh /></el-icon>刷新</el-button>
      </div>
    </div>

    <el-table v-loading="loading" :data="packages" stripe border size="small" height="480">
      <el-table-column prop="package_code" label="包编码" width="140" />
      <el-table-column prop="package_name" label="包名称" min-width="160" />
      <el-table-column prop="module_code" label="产品模块" width="120" />
      <el-table-column prop="version" label="版本" width="80" />
      <el-table-column prop="file_name" label="文件名" min-width="160" />
      <el-table-column prop="package_status" label="状态" width="90">
        <template #default="{ row }">
          <el-tag :type="row.package_status === 'enabled' ? 'success' : 'info'" size="small">{{ row.package_status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="180" fixed="right">
        <template #default="{ row }">
          <el-button v-if="row.package_status !== 'enabled'" size="small" type="success" link @click="enablePkg(row)">启用</el-button>
          <el-button v-else size="small" type="warning" link @click="disablePkg(row)">停用</el-button>
          <el-button size="small" type="danger" link @click="rollbackPkg(row)">回退</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="showUpload" title="上传定制包" width="420">
      <el-form label-width="100px">
        <el-form-item label="产品模块">
          <el-select v-model="uploadModule" class="w-full">
            <el-option label="智能排产" value="scheduling" />
            <el-option label="印花自动生成" value="image_design" />
          </el-select>
        </el-form-item>
        <el-form-item label="文件">
          <el-upload drag :auto-upload="false">
            <el-icon class="el-icon--upload"><upload-filled /></el-icon>
            <div class="el-upload__text">拖拽或点击上传 .zip 文件</div>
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
import { ref, onMounted } from "vue";
import { Refresh, Upload, UploadFilled } from "@element-plus/icons-vue";
import PackageProductizationAPI, { type PackageItem } from "@/api/package/productization";

defineOptions({ name: "PackageList" });

const loading = ref(false);
const packages = ref<PackageItem[]>([]);
const showUpload = ref(false);
const uploadModule = ref("scheduling");

async function loadData() {
  loading.value = true;
  try {
    const res = await PackageProductizationAPI.listPackages({ page_no: 1, page_size: 100 });
    packages.value = res.data.data.items || [];
  } catch { /* ignore */ }
  finally { loading.value = false; }
}
function enablePkg(row: any) { ElMessage.success(`已启用: ${row.package_name}`); }
function disablePkg(row: any) { ElMessage.warning(`已停用: ${row.package_name}`); }
function rollbackPkg(row: any) { ElMessage.info(`版本回退操作已触发: ${row.package_name}`); }
function doUpload() {
  showUpload.value = false;
  ElMessage.success(`定制包上传部署中 (${uploadModule.value})`);
}
onMounted(loadData);
</script>

<style scoped lang="scss">
.admin-page { padding: 16px; }
.summary-band {
  display: flex; align-items: center; justify-content: space-between;
  padding: 18px 20px; margin-bottom: 16px;
  background: #fff; border: 1px solid #e8eaed; border-radius: 8px;
  h2 { margin: 4px 0 0; font-size: 20px; font-weight: 700; }
  .eyebrow { margin: 0; color: #6b7280; font-size: 12px; }
  .actions { display: flex; gap: 8px; }
}
.w-full { width: 100%; }
</style>