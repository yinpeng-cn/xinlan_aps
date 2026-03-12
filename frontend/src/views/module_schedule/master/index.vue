<!-- 基础数据 -->
<template>
  <div class="app-container">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>基础数据管理</span>
          <el-button type="primary" @click="handleAdd">新增</el-button>
        </div>
      </template>

      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <!-- 订单 Tab -->
        <el-tab-pane label="订单" name="orders">
          <!-- 搜索区 -->
          <el-form :inline="true" :model="orderSearch" class="search-form">
            <el-form-item label="订单号">
              <el-input v-model="orderSearch.no" placeholder="请输入订单号" clearable />
            </el-form-item>
            <el-form-item label="产品">
              <el-input v-model="orderSearch.product" placeholder="请输入产品" clearable />
            </el-form-item>
            <el-form-item label="客户">
              <el-input v-model="orderSearch.customer" placeholder="请输入客户" clearable />
            </el-form-item>
            <el-form-item label="状态">
              <el-select v-model="orderSearch.status" placeholder="全部状态" clearable style="width:120px">
                <el-option label="待排" value="待排" />
                <el-option label="已排程" value="已排程" />
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="searchOrders">搜索</el-button>
              <el-button @click="resetOrders">重置</el-button>
            </el-form-item>
          </el-form>

          <el-table :data="pagedOrders" v-loading="loading.orders">
            <el-table-column prop="no" label="订单号" min-width="120" />
            <el-table-column prop="customer" label="客户" min-width="100" />
            <el-table-column prop="product" label="产品" min-width="120" />
            <el-table-column prop="qty" label="数量" width="80" />
            <el-table-column prop="deliveryDate" label="交期" min-width="100" />
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <span :class="getOrderStatusClass(row.status)">{{ row.status }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="120" fixed="right">
              <template #default="{ row }">
                <el-button type="primary" link size="small" @click="editOrder(row)">编辑</el-button>
                <el-button type="danger" link size="small" @click="deleteOrder(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>

          <!-- 分页 -->
          <div class="pagination-wrap">
            <el-pagination
              v-model:current-page="pagination.orders.page"
              v-model:page-size="pagination.orders.limit"
              :page-sizes="[10, 20, 50]"
              :total="filteredOrders.length"
              layout="total, sizes, prev, pager, next, jumper"
              @size-change="(s) => onSizeChange('orders', s)"
              @current-change="(p) => onPageChange('orders', p)"
            />
          </div>
        </el-tab-pane>

        <!-- 设备 Tab -->
        <el-tab-pane label="设备" name="equipments">
          <!-- 搜索区 -->
          <el-form :inline="true" :model="equipSearch" class="search-form">
            <el-form-item label="编码">
              <el-input v-model="equipSearch.code" placeholder="请输入编码" clearable />
            </el-form-item>
            <el-form-item label="名称">
              <el-input v-model="equipSearch.name" placeholder="请输入名称" clearable />
            </el-form-item>
            <el-form-item label="车间">
              <el-input v-model="equipSearch.workshop" placeholder="请输入车间" clearable />
            </el-form-item>
            <el-form-item label="状态">
              <el-select v-model="equipSearch.status" placeholder="全部状态" clearable style="width:120px">
                <el-option label="正常" value="正常" />
                <el-option label="故障" value="故障" />
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="searchEquips">搜索</el-button>
              <el-button @click="resetEquips">重置</el-button>
            </el-form-item>
          </el-form>

          <el-table :data="pagedEquips" v-loading="loading.equipments">
            <el-table-column prop="code" label="编码" min-width="100" />
            <el-table-column prop="name" label="名称" min-width="120" />
            <el-table-column prop="type" label="类型" min-width="100" />
            <el-table-column prop="workshop" label="车间" min-width="100" />
            <el-table-column prop="fixedProduct" label="固定产品" min-width="100">
              <template #default="{ row }">
                <el-tag v-if="row.fixedProduct" size="small" type="warning">
                  <el-icon><Lock /></el-icon> {{ row.fixedProduct }}
                </el-tag>
                <span v-else class="text-gray">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="status" label="设备状态" width="100">
              <template #default="{ row }">
                <span :class="getEquipStatusClass(row.status)">{{ row.status }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="120" fixed="right">
              <template #default="{ row }">
                <el-button type="primary" link size="small" @click="editEquip(row)">编辑</el-button>
                <el-button type="danger" link size="small" @click="deleteEquip(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>

          <!-- 分页 -->
          <div class="pagination-wrap">
            <el-pagination
              v-model:current-page="pagination.equipments.page"
              v-model:page-size="pagination.equipments.limit"
              :page-sizes="[10, 20, 50]"
              :total="filteredEquips.length"
              layout="total, sizes, prev, pager, next, jumper"
              @size-change="(s) => onSizeChange('equipments', s)"
              @current-change="(p) => onPageChange('equipments', p)"
            />
          </div>
        </el-tab-pane>

        <!-- 物料 Tab -->
        <el-tab-pane label="物料" name="materials">
          <!-- 搜索区 -->
          <el-form :inline="true" :model="materialSearch" class="search-form">
            <el-form-item label="编码">
              <el-input v-model="materialSearch.code" placeholder="请输入编码" clearable />
            </el-form-item>
            <el-form-item label="名称">
              <el-input v-model="materialSearch.name" placeholder="请输入名称" clearable />
            </el-form-item>
            <el-form-item label="库存状态">
              <el-select v-model="materialSearch.stockStatus" placeholder="全部" clearable style="width:120px">
                <el-option label="充足" value="sufficient" />
                <el-option label="不足" value="shortage" />
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="searchMaterials">搜索</el-button>
              <el-button @click="resetMaterials">重置</el-button>
            </el-form-item>
          </el-form>

          <el-table :data="pagedMaterials" v-loading="loading.materials">
            <el-table-column prop="code" label="编码" min-width="100" />
            <el-table-column prop="name" label="名称" min-width="150" />
            <el-table-column prop="current" label="当前库存" width="100">
              <template #default="{ row }">
                <span :class="getStockClass(row)">{{ row.current }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="safety" label="安全库存" width="100" />
            <el-table-column prop="inTransit" label="在途" width="80" />
            <el-table-column label="缺口" width="80">
              <template #default="{ row }">
                <span v-if="getShortage(row) > 0" class="text-danger">{{ getShortage(row) }}</span>
                <span v-else class="text-success">0</span>
              </template>
            </el-table-column>
            <el-table-column prop="etaDate" label="预计到货" min-width="100" />
            <el-table-column label="操作" width="120" fixed="right">
              <template #default="{ row }">
                <el-button type="primary" link size="small" @click="editMaterial(row)">编辑</el-button>
                <el-button type="danger" link size="small" @click="deleteMaterial(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>

          <!-- 分页 -->
          <div class="pagination-wrap">
            <el-pagination
              v-model:current-page="pagination.materials.page"
              v-model:page-size="pagination.materials.limit"
              :page-sizes="[10, 20, 50]"
              :total="filteredMaterials.length"
              layout="total, sizes, prev, pager, next, jumper"
              @size-change="(s) => onSizeChange('materials', s)"
              @current-change="(p) => onPageChange('materials', p)"
            />
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { Lock } from "@element-plus/icons-vue";
import { getMasterOrders, getMasterEquipments, getMasterMaterials } from "@/api/module_schedule";

defineOptions({
  name: "ScheduleMaster",
  inheritAttrs: false,
});

const activeTab = ref("orders");

// 加载状态
const loading = reactive({
  orders: false,
  equipments: false,
  materials: false,
});

// 原始数据
const orders = ref<any[]>([]);
const equipments = ref<any[]>([]);
const materials = ref<any[]>([]);

// 搜索条件
const orderSearch = reactive({ no: "", product: "", customer: "", status: "" });
const equipSearch = reactive({ code: "", name: "", workshop: "", status: "" });
const materialSearch = reactive({ code: "", name: "", stockStatus: "" });

// 分页配置
const pagination = reactive({
  orders: { page: 1, limit: 10 },
  equipments: { page: 1, limit: 10 },
  materials: { page: 1, limit: 10 },
});

// 订单筛选
const filteredOrders = computed(() => {
  return orders.value.filter((o) => {
    if (orderSearch.no && !o.no?.includes(orderSearch.no)) return false;
    if (orderSearch.product && !o.product?.includes(orderSearch.product)) return false;
    if (orderSearch.customer && !o.customer?.includes(orderSearch.customer)) return false;
    if (orderSearch.status && o.status !== orderSearch.status) return false;
    return true;
  });
});

// 订单分页
const pagedOrders = computed(() => {
  const start = (pagination.orders.page - 1) * pagination.orders.limit;
  const end = start + pagination.orders.limit;
  return filteredOrders.value.slice(start, end);
});

// 设备筛选
const filteredEquips = computed(() => {
  return equipments.value.filter((e) => {
    if (equipSearch.code && !e.code?.includes(equipSearch.code)) return false;
    if (equipSearch.name && !e.name?.includes(equipSearch.name)) return false;
    if (equipSearch.workshop && !e.workshop?.includes(equipSearch.workshop)) return false;
    if (equipSearch.status && e.status !== equipSearch.status) return false;
    return true;
  });
});

// 设备分页
const pagedEquips = computed(() => {
  const start = (pagination.equipments.page - 1) * pagination.equipments.limit;
  const end = start + pagination.equipments.limit;
  return filteredEquips.value.slice(start, end);
});

// 物料筛选
const filteredMaterials = computed(() => {
  return materials.value.filter((m) => {
    if (materialSearch.code && !m.code?.includes(materialSearch.code)) return false;
    if (materialSearch.name && !m.name?.includes(materialSearch.name)) return false;
    if (materialSearch.stockStatus) {
      const shortage = (m.safety || 0) - (m.current || 0);
      if (materialSearch.stockStatus === "sufficient" && shortage > 0) return false;
      if (materialSearch.stockStatus === "shortage" && shortage <= 0) return false;
    }
    return true;
  });
});

// 物料分页
const pagedMaterials = computed(() => {
  const start = (pagination.materials.page - 1) * pagination.materials.limit;
  const end = start + pagination.materials.limit;
  return filteredMaterials.value.slice(start, end);
});

// 状态样式
const getOrderStatusClass = (status: string) => {
  if (status === "已排程") return "status-scheduled";
  if (status === "待排") return "status-pending";
  return "";
};

const getEquipStatusClass = (status: string) => {
  if (status === "正常") return "status-normal";
  if (status === "故障") return "status-fault";
  return "";
};

const getStockClass = (row: any) => {
  const shortage = (row.safety || 0) - (row.current || 0);
  if (shortage > 0) return "text-danger";
  return "text-success";
};

const getShortage = (row: any) => {
  return Math.max(0, (row.safety || 0) - (row.current || 0));
};

// 数据获取
const fetchOrders = async () => {
  loading.orders = true;
  try {
    const res = await getMasterOrders();
    if (res.data?.data) orders.value = res.data.data;
  } finally {
    loading.orders = false;
  }
};

const fetchEquipments = async () => {
  loading.equipments = true;
  try {
    const res = await getMasterEquipments();
    if (res.data?.data) equipments.value = res.data.data;
  } finally {
    loading.equipments = false;
  }
};

const fetchMaterials = async () => {
  loading.materials = true;
  try {
    const res = await getMasterMaterials();
    if (res.data?.data) materials.value = res.data.data;
  } finally {
    loading.materials = false;
  }
};

const onTabChange = (tab: string) => {
  if (tab === "orders" && orders.value.length === 0) fetchOrders();
  if (tab === "equipments" && equipments.value.length === 0) fetchEquipments();
  if (tab === "materials" && materials.value.length === 0) fetchMaterials();
};

// 搜索/重置
const searchOrders = () => { pagination.orders.page = 1; };
const resetOrders = () => {
  orderSearch.no = "";
  orderSearch.product = "";
  orderSearch.customer = "";
  orderSearch.status = "";
  pagination.orders.page = 1;
};

const searchEquips = () => { pagination.equipments.page = 1; };
const resetEquips = () => {
  equipSearch.code = "";
  equipSearch.name = "";
  equipSearch.workshop = "";
  equipSearch.status = "";
  pagination.equipments.page = 1;
};

const searchMaterials = () => { pagination.materials.page = 1; };
const resetMaterials = () => {
  materialSearch.code = "";
  materialSearch.name = "";
  materialSearch.stockStatus = "";
  pagination.materials.page = 1;
};

// 分页事件
const onSizeChange = (type: 'orders' | 'equipments' | 'materials', size: number) => {
  pagination[type].limit = size;
  pagination[type].page = 1;
};

const onPageChange = (type: 'orders' | 'equipments' | 'materials', page: number) => {
  pagination[type].page = page;
};

// 操作
const handleAdd = () => {
  ElMessage.info("新增功能待实现");
};

const editOrder = (row: any) => {
  ElMessage.info(`编辑订单: ${row.no}`);
};

const deleteOrder = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除订单 ${row.no}?`, "提示", { type: "warning" });
    ElMessage.success("删除成功");
  } catch {}
};

const editEquip = (row: any) => {
  ElMessage.info(`编辑设备: ${row.name}`);
};

const deleteEquip = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除设备 ${row.name}?`, "提示", { type: "warning" });
    ElMessage.success("删除成功");
  } catch {}
};

const editMaterial = (row: any) => {
  ElMessage.info(`编辑物料: ${row.name}`);
};

const deleteMaterial = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除物料 ${row.name}?`, "提示", { type: "warning" });
    ElMessage.success("删除成功");
  } catch {}
};

onMounted(() => {
  fetchOrders();
});
</script>

<style scoped lang="scss">
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.search-form {
  margin-bottom: 16px;
  padding: 16px;
  background: #f8f9fb;
  border-radius: 8px;
}

.pagination-wrap {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

// 订单状态颜色
.status-scheduled {
  color: #67c23a;
  font-weight: 600;
}
.status-pending {
  color: #e6a23c;
  font-weight: 600;
}

// 设备状态颜色
.status-normal {
  color: #67c23a;
  font-weight: 600;
}
.status-fault {
  color: #f56c6c;
  font-weight: 600;
}

// 通用文字颜色
.text-success {
  color: #67c23a;
  font-weight: 600;
}
.text-danger {
  color: #f56c6c;
  font-weight: 600;
}
.text-gray {
  color: #909399;
}
</style>
