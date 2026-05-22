<template>
  <div class="admin-page">
    <div class="summary-band">
      <div>
        <p class="eyebrow">L2 定制包</p>
        <h2>扩展点管理</h2>
      </div>
      <div class="actions">
        <el-button @click="loadData"><el-icon style="margin-right:4px"><Refresh /></el-icon>刷新</el-button>
      </div>
    </div>

    <el-tabs v-model="activeTab">
      <el-tab-pane label="扩展点" name="points">
        <el-table :data="points" stripe border size="small" height="420">
          <el-table-column prop="point_code" label="扩展点编码" width="180" />
          <el-table-column prop="point_name" label="名称" min-width="160" />
          <el-table-column prop="module_code" label="所属模块" width="120" />
          <el-table-column prop="default_impl" label="默认实现" width="160" />
          <el-table-column prop="fallback_policy" label="兜底策略" width="100" />
          <el-table-column prop="point_status" label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.point_status === 'enabled' ? 'success' : 'info'" size="small">{{ row.point_status }}</el-tag>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
      <el-tab-pane label="扩展实现" name="impls">
        <el-table :data="implementations" stripe border size="small" height="420">
          <el-table-column prop="impl_code" label="实现编码" width="180" />
          <el-table-column prop="impl_name" label="实现名称" min-width="160" />
          <el-table-column prop="point_code" label="扩展点" width="160" />
          <el-table-column prop="package_code" label="所属包" width="140" />
          <el-table-column prop="impl_class" label="实现类" min-width="200" />
          <el-table-column prop="impl_status" label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.impl_status === 'enabled' ? 'success' : 'info'" size="small">{{ row.impl_status }}</el-tag>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { Refresh } from "@element-plus/icons-vue";
import PackageProductizationAPI from "@/api/package/productization";

defineOptions({ name: "ExtensionPoints" });

const activeTab = ref("points");
const points = ref<any[]>([]);
const implementations = ref<any[]>([]);

async function loadData() {
  try {
    const [ptRes, implRes] = await Promise.all([
      PackageProductizationAPI.listExtensionPoints({ page_no: 1, page_size: 100 }),
      PackageProductizationAPI.listExtensionImpls({ page_no: 1, page_size: 100 }),
    ]);
    points.value = ptRes.data.data.items || [];
    implementations.value = implRes.data.data.items || [];
  } catch { /* ignore */ }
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
</style>