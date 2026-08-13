<template>
  <div class="xinlan-page">
    <div class="page-head">
      <div>
        <h2>鑫兰辅助排程</h2>
        <p>生产批次、数据诊断和排程建议预览</p>
      </div>
      <div class="page-actions">
        <el-button :loading="loading" @click="loadAll">重新求解</el-button>
        <el-button @click="openAlgorithmConfig">排程参数</el-button>
        <el-button
          type="primary"
          :loading="saving"
          :disabled="!suggestion?.can_schedule || !diagnostics.ready"
          @click="savePlan"
        >
          保存草稿
        </el-button>
      </div>
    </div>

    <el-row :gutter="16">
      <el-col v-for="item in overviewCards" :key="item.label" :xs="12" :sm="12" :lg="6">
        <el-card shadow="never" class="metric-card">
          <div class="metric-label">{{ item.label }}</div>
          <div class="metric-value">{{ item.value }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="panel config-panel">
      <template #header>
        <div class="panel-title">
          <span>当前排程策略</span>
          <div class="panel-actions">
            <el-tag type="info" effect="plain">{{ algorithmConfig.config_version || "加载中" }}</el-tag>
            <el-button size="small" @click="openAlgorithmConfig">调整参数</el-button>
          </div>
        </div>
      </template>
      <el-descriptions :column="descriptionColumns" border size="small">
        <el-descriptions-item label="名称">{{ algorithmConfig.config_name || "-" }}</el-descriptions-item>
        <el-descriptions-item label="延期权重">{{ algorithmConfig.values?.tardiness_weight ?? "-" }}</el-descriptions-item>
        <el-descriptions-item label="优先级影响">{{ algorithmConfig.values?.priority_weight ?? "-" }}</el-descriptions-item>
        <el-descriptions-item label="求解时限">{{ algorithmConfig.values?.solver_time_limit_seconds ?? "-" }} 秒</el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card shadow="never" class="panel">
      <template #header>
        <div class="panel-title">
          <span>数据诊断</span>
          <el-tag :type="diagnostics.ready ? 'success' : 'danger'" effect="plain">
            {{ diagnostics.ready ? "数据就绪" : "数据不完整" }}
          </el-tag>
        </div>
      </template>
      <el-table v-if="diagnosticIssues.length > 0" :data="diagnosticIssues" border>
        <el-table-column prop="level" label="级别" width="100" />
        <el-table-column prop="section_label" label="数据项" width="180" />
        <el-table-column prop="message" label="说明" />
      </el-table>
      <el-alert v-else type="success" title="模拟数据通过排程前检查" :closable="false" show-icon />
    </el-card>

    <el-card shadow="never" class="panel">
      <template #header>
        <div class="panel-title">
          <span>源数据检查</span>
          <div class="panel-actions">
            <el-tag type="info" effect="plain">样例 {{ previewSampleSize }} 条</el-tag>
            <el-button size="small" :loading="previewLoading" @click="loadPreview">刷新</el-button>
          </div>
        </div>
      </template>
      <el-row :gutter="12" class="preview-summary">
        <el-col v-for="item in previewCards" :key="item.label" :xs="12" :sm="8" :lg="6">
          <div class="preview-card" :class="`preview-card-${item.status}`">
            <strong>{{ item.label }}</strong>
            <span>{{ item.value }}</span>
            <small>{{ item.hint }}</small>
          </div>
        </el-col>
      </el-row>
      <el-table :data="diagnostics.check_items || []" border>
        <el-table-column prop="section_label" label="数据项" min-width="170" />
        <el-table-column prop="required" label="必需" width="80">
          <template #default="scope">
            <el-tag :type="scope.row.required ? 'danger' : 'info'" effect="plain">
              {{ scope.row.required ? "是" : "否" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="count" label="记录数" width="100" align="right" />
        <el-table-column label="状态" width="100">
          <template #default="scope">
            <el-tag :type="checkTagType(scope.row.status)" effect="plain">
              {{ checkLabel(scope.row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="来源表" min-width="220">
          <template #default="scope">{{ previewTables[scope.row.section] || "-" }}</template>
        </el-table-column>
      </el-table>
      <el-collapse class="preview-collapse" accordion>
        <el-collapse-item v-for="(section, key) in previewSections" :key="key" :name="key">
          <template #title>
            <span>{{ section.label }}</span>
            <span class="collapse-count">{{ section.count }} 条</span>
          </template>
          <el-table :data="section.sample" border size="small">
            <el-table-column
              v-for="column in section.columns"
              :key="column"
              :prop="column"
              :label="column"
              min-width="130"
            />
            <el-table-column v-if="isEditableSource(key)" label="操作" width="90" fixed="right">
              <template #default="scope">
                <el-button link type="primary" @click="openSourceEditor(String(key), scope.row)">
                  编辑
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-collapse-item>
      </el-collapse>
    </el-card>

    <el-card v-if="activePlan" shadow="never" class="panel">
      <template #header>
        <div class="panel-title">
          <span>异常影响分析</span>
          <div class="panel-actions">
            <el-button
              size="small"
              type="primary"
              :loading="replanning"
              :disabled="!impactAnalysis?.replan_count"
              @click="replanImpactedTasks"
            >
              重新排程
            </el-button>
            <el-button size="small" type="warning" @click="openExceptionRegistration">登记异常</el-button>
            <el-button size="small" :loading="impactsLoading" @click="loadImpacts">刷新</el-button>
          </div>
        </div>
      </template>
      <el-alert
        v-if="impactAnalysis && impactAnalysis.impact_count === 0"
        title="当前方案未发现已登记异常影响"
        type="success"
        :closable="false"
        show-icon
      />
  <el-table v-else :data="impactAnalysis?.impacts || []" border>
        <el-table-column prop="batch_no" label="生产批次" min-width="150" />
        <el-table-column prop="operation_name" label="工序" min-width="120" />
        <el-table-column prop="impact_type" label="异常类型" width="110" />
        <el-table-column prop="severity" label="级别" width="80" />
        <el-table-column prop="message" label="影响说明" min-width="220" />
        <el-table-column prop="recommendation" label="处理建议" width="120" />
        <el-table-column label="处理" width="100" fixed="right">
          <template #default="scope">
            <el-button link type="success" @click="resolveImpact(scope.row)">处理</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card shadow="never" class="panel">
      <template #header>
        <div class="panel-title">
          <span>已保存方案</span>
          <span class="plan-count">共 {{ savedPlans.length }} 个方案</span>
        </div>
      </template>
      <el-empty
        v-if="!savedPlans.length && !plansLoading"
        description="暂未保存排程方案"
        :image-size="72"
      />
      <el-table v-else :data="savedPlans" border :loading="plansLoading">
        <el-table-column prop="plan_no" label="方案编号" min-width="220" />
        <el-table-column label="来源方案" min-width="200">
          <template #default="scope">{{ scope.row.baseline_plan_no || "初始方案" }}</template>
        </el-table-column>
        <el-table-column prop="status" label="方案状态" width="120">
          <template #default="scope">
            <el-tag :type="scope.row.status === 'CONFIRMED' ? 'success' : 'info'" effect="plain">
              {{ scope.row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="当前" width="80">
          <template #default="scope">
            <el-tag v-if="scope.row.is_active" type="success" effect="dark">当前</el-tag>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column prop="solver_status" label="求解状态" width="120">
          <template #default="scope">
            <el-tag :type="statusType(scope.row.solver_status)" effect="plain">
              {{ scope.row.solver_status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="task_count" label="任务数" width="90" align="right" />
        <el-table-column label="生成时间" min-width="180">
          <template #default="scope">{{ formatDateTime(scope.row.created_time) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="scope">
            <el-button link type="primary" @click="openPlan(scope.row.id)">查看</el-button>
            <el-button
              v-if="scope.row.status === 'DRAFT' && !scope.row.is_active"
              link
              type="danger"
              @click="cancelPlan(scope.row)"
            >
              取消
            </el-button>
            <el-button
              v-if="scope.row.status === 'CONFIRMED' && !scope.row.is_active"
              link
              type="success"
              @click="activatePlan(scope.row)"
            >
              设为当前
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card v-if="activePlan?.plan.baseline_plan_id" shadow="never" class="panel">
      <template #header>
        <div class="panel-title">
          <span>重排方案对比</span>
          <div class="panel-actions">
            <el-button size="small" @click="openPlan(activePlan.plan.baseline_plan_id)">查看原方案</el-button>
            <el-button v-if="activePlan.plan.status === 'DRAFT'" size="small" type="primary" @click="confirmPlan">
              确认新方案
            </el-button>
          </div>
        </div>
      </template>
      <el-skeleton v-if="comparisonLoading" :rows="4" animated />
      <template v-else-if="planComparison">
        <el-descriptions :column="descriptionColumns" border>
          <el-descriptions-item label="原方案">{{ planComparison.baseline_plan_no }}</el-descriptions-item>
          <el-descriptions-item label="新方案">{{ planComparison.plan_no }}</el-descriptions-item>
          <el-descriptions-item label="调整任务">{{ planComparison.changed_count }}</el-descriptions-item>
          <el-descriptions-item label="未变化">{{ planComparison.counts?.UNCHANGED || 0 }}</el-descriptions-item>
        </el-descriptions>
        <el-table :data="planComparison.items || []" border class="comparison-table" :row-class-name="comparisonRowClass">
          <el-table-column prop="batch_no" label="生产批次" min-width="145" />
          <el-table-column prop="operation_name" label="工序" min-width="110" />
          <el-table-column label="变化" width="90">
            <template #default="scope">
              <el-tag :type="comparisonTagType(scope.row.change_type)" effect="plain">
                {{ comparisonLabel(scope.row.change_type) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="baseline_resource_code" label="原设备" min-width="120" />
          <el-table-column prop="current_resource_code" label="新设备" min-width="120" />
          <el-table-column label="原开始" min-width="165">
            <template #default="scope">{{ formatDateTime(scope.row.baseline_start) }}</template>
          </el-table-column>
          <el-table-column label="新开始" min-width="165">
            <template #default="scope">{{ formatDateTime(scope.row.current_start) }}</template>
          </el-table-column>
          <el-table-column label="原结束" min-width="165">
            <template #default="scope">{{ formatDateTime(scope.row.baseline_end) }}</template>
          </el-table-column>
          <el-table-column label="新结束" min-width="165">
            <template #default="scope">{{ formatDateTime(scope.row.current_end) }}</template>
          </el-table-column>
          <el-table-column prop="baseline_delay_minutes" label="原延期(分)" width="105" align="right" />
          <el-table-column prop="current_delay_minutes" label="新延期(分)" width="105" align="right" />
          <el-table-column label="固定" width="75">
            <template #default="scope">{{ scope.row.is_fixed ? "是" : "否" }}</template>
          </el-table-column>
        </el-table>
      </template>
    </el-card>

    <el-card v-if="activePlan" shadow="never" class="panel">
      <template #header>
        <div class="panel-title">
          <span>操作审计</span>
          <div class="panel-actions">
            <el-button size="small" :icon="Download" :loading="exportingAudit" @click="exportAudit">
              导出
            </el-button>
            <el-button size="small" :loading="auditLoading" @click="loadAudit()">刷新</el-button>
          </div>
        </div>
      </template>
      <el-form :inline="true" :model="auditFilters" size="small" class="audit-filters" @submit.prevent>
        <el-form-item label="操作类型">
          <el-select v-model="auditFilters.change_type" clearable placeholder="全部类型" class="audit-type-select">
            <el-option
              v-for="option in auditTypeOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="任务编号">
          <el-input v-model="auditFilters.task_no" clearable placeholder="输入任务编号" />
        </el-form-item>
        <el-form-item label="操作人">
          <el-input v-model="auditFilters.operator_name" clearable placeholder="输入姓名" />
        </el-form-item>
        <el-form-item label="操作时间">
          <el-date-picker
            v-model="auditFilters.occurred_range"
            type="datetimerange"
            range-separator="至"
            start-placeholder="开始时间"
            end-placeholder="结束时间"
            class="audit-date-range"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="auditLoading" @click="applyAuditFilters">查询</el-button>
          <el-button @click="resetAuditFilters">重置</el-button>
        </el-form-item>
      </el-form>
      <el-empty v-if="!auditLoading && !planAudit.length" description="暂无操作记录" :image-size="64" />
      <el-table v-else :data="planAudit" border :loading="auditLoading">
        <el-table-column type="expand">
          <template #default="scope">
            <div class="audit-detail">
              <div><strong>变更前</strong><pre>{{ formatAuditJson(scope.row.before_json) }}</pre></div>
              <div><strong>变更后</strong><pre>{{ formatAuditJson(scope.row.after_json) }}</pre></div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作类型" min-width="170">
          <template #default="scope">
            <el-tag :type="auditTagType(scope.row.change_type)" effect="plain">
              {{ auditTypeLabel(scope.row.change_type) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="task_no" label="关联任务" min-width="190">
          <template #default="scope">{{ scope.row.task_no || "方案级操作" }}</template>
        </el-table-column>
        <el-table-column prop="operator_name" label="操作人" width="120">
          <template #default="scope">{{ scope.row.operator_name || "系统" }}</template>
        </el-table-column>
        <el-table-column label="操作时间" min-width="175">
          <template #default="scope">{{ formatDateTime(scope.row.occurred_at) }}</template>
        </el-table-column>
        <el-table-column prop="reason" label="原因" min-width="220" />
      </el-table>
      <div v-if="auditTotal" class="audit-pagination">
        <el-pagination
          v-model:current-page="auditPage"
          v-model:page-size="auditPageSize"
          :page-sizes="[10, 20, 50]"
          :total="auditTotal"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="loadAudit()"
          @size-change="handleAuditPageSizeChange"
        />
      </div>
    </el-card>

    <el-card shadow="never" class="panel schedule-panel">
      <template #header>
        <div class="panel-title">
          <span>{{ activePlan ? `已保存方案：${activePlan.plan.plan_no}` : "排程建议预览" }}</span>
          <div class="panel-actions">
            <el-button
              v-if="activePlan"
              size="small"
              :icon="Download"
              :loading="exportingPlan"
              @click="exportPlan"
            >
              导出方案
            </el-button>
            <el-button
              v-if="activePlan && activePlan.plan.status === 'DRAFT'"
              type="primary"
              size="small"
              @click="confirmPlan"
            >
              确认方案
            </el-button>
            <el-tag :type="solverStatusType" effect="dark">
              {{ currentSolverStatus || "未求解" }}
            </el-tag>
          </div>
        </div>
      </template>

      <el-descriptions :column="descriptionColumns" border>
        <el-descriptions-item label="来源">
          {{ activePlan ? "已保存草稿" : "临时预览" }}
        </el-descriptions-item>
        <el-descriptions-item label="任务数">{{ scheduleTasks.length }}</el-descriptions-item>
        <el-descriptions-item label="固定任务">{{ lockedTaskCount }}</el-descriptions-item>
        <el-descriptions-item label="设备数">{{ ganttRows.length }}</el-descriptions-item>
        <el-descriptions-item label="求解耗时">{{ solverDuration }}</el-descriptions-item>
      </el-descriptions>

      <div v-if="ganttRows.length" class="gantt-wrap">
        <div class="gantt" :style="{ minWidth: `${ganttMinWidth}px` }">
          <div class="gantt-head">
            <div class="resource-head">设备 / 时间</div>
            <div class="timeline-head">
              <div
                v-for="tick in timelineTicks"
                :key="tick.timestamp"
                class="time-tick"
                :style="{ left: `${tick.position}%` }"
              >
                {{ tick.label }}
              </div>
            </div>
          </div>

          <div v-for="row in ganttRows" :key="row.resourceCode" class="gantt-row">
            <div class="resource-cell">
              <strong>{{ row.resourceCode }}</strong>
              <span>{{ row.tasks.length }} 个任务</span>
            </div>
            <div class="timeline-lane">
              <span
                v-for="tick in timelineTicks"
                :key="tick.timestamp"
                class="grid-line"
                :style="{ left: `${tick.position}%` }"
              />
              <el-tooltip
                v-for="task in row.tasks"
                :key="task.task_no"
                placement="top"
                :show-after="250"
              >
                <template #content>
                  <div class="task-tooltip">
                    <strong>{{ task.batch_no }} · {{ task.operation_name }}</strong>
                    <span>
                      {{ formatDateTime(task.planned_start) }} -
                      {{ formatDateTime(task.planned_end) }}
                    </span>
                    <span>
                      {{ task.duration_minutes }} 分钟 · {{ task.planned_quantity }}
                      {{ task.quantity_unit }}
                    </span>
                  </div>
                </template>
                <div
                  class="task-bar"
                  :class="batchClass(task.batch_no)"
                  :style="taskBarStyle(task)"
                >
                  <strong>{{ task.batch_no }}</strong>
                  <span>{{ task.operation_name }}</span>
                </div>
              </el-tooltip>
            </div>
          </div>
        </div>
      </div>
      <el-empty v-else-if="!loading" description="暂无可排程任务" />

      <el-table :data="scheduleTasks" border class="task-table">
        <el-table-column prop="batch_no" label="生产批次" min-width="150" />
        <el-table-column prop="operation_name" label="工序" min-width="120" />
        <el-table-column prop="resource_code" label="设备" min-width="150" />
        <el-table-column label="开始时间" min-width="170">
          <template #default="scope">{{ formatDateTime(scope.row.planned_start) }}</template>
        </el-table-column>
        <el-table-column label="结束时间" min-width="170">
          <template #default="scope">{{ formatDateTime(scope.row.planned_end) }}</template>
        </el-table-column>
        <el-table-column prop="duration_minutes" label="时长（分钟）" width="120" align="right" />
        <el-table-column label="实际开始" min-width="170">
          <template #default="scope">{{ formatDateTime(scope.row.actual_started_at) }}</template>
        </el-table-column>
        <el-table-column label="实际结束" min-width="170">
          <template #default="scope">{{ formatDateTime(scope.row.actual_finished_at) }}</template>
        </el-table-column>
        <el-table-column label="完成量" width="100" align="right">
          <template #default="scope">{{ scope.row.completed_quantity || 0 }}</template>
        </el-table-column>
        <el-table-column label="执行状态" width="110">
          <template #default="scope">
            <el-tag :type="executionStatusType(scope.row.execution_status)" effect="plain">
              {{ scope.row.execution_display_status || scope.row.execution_status || "PLANNED" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="锁定状态" width="110">
          <template #default="scope">
            <el-tag :type="scope.row.lock_state === 'LOCKED' ? 'warning' : 'info'" effect="plain">
              {{ scope.row.lock_state || "UNLOCKED" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="250" fixed="right">
          <template #default="scope">
            <el-button
              v-if="['PLANNED', 'LOCKED', 'PAUSED'].includes(taskDisplayStatus(scope.row))"
              link
              type="success"
              :disabled="!activePlan"
              @click="recordExecution(scope.row, 'start')"
            >
              {{ taskDisplayStatus(scope.row) === "PAUSED" ? "继续" : "开始" }}
            </el-button>
            <el-button
              v-if="taskDisplayStatus(scope.row) === 'RUNNING'"
              link
              type="warning"
              @click="recordExecution(scope.row, 'pause')"
            >
              暂停
            </el-button>
            <el-button
              v-if="['RUNNING', 'PAUSED'].includes(taskDisplayStatus(scope.row))"
              link
              type="success"
              @click="openCompletion(scope.row)"
            >
              完成
            </el-button>
            <el-button
              link
              type="primary"
              :disabled="!activePlan || scope.row.lock_state !== 'UNLOCKED'"
              @click="openAdjustment(scope.row)"
            >
              调整
            </el-button>
            <el-button
              link
              type="primary"
              :disabled="
                !activePlan ||
                scope.row.execution_status === 'RUNNING' ||
                taskDisplayStatus(scope.row) === 'PAUSED' ||
                scope.row.execution_status === 'DONE'
              "
              @click="toggleTaskLock(scope.row)"
            >
              {{ scope.row.lock_state === "LOCKED" ? "解除锁定" : "锁定" }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="sourceEditorVisible" :title="sourceEditorTitle" width="560px" destroy-on-close>
      <el-alert
        title="仅修改 xinlan_auxiliary_schedule 中的模拟数据，保存后将自动重新校验"
        type="info"
        :closable="false"
        show-icon
        class="source-editor-alert"
      />
      <el-form label-width="110px">
        <template v-if="sourceEditorDomain === 'production_batches'">
          <el-form-item label="批次号"><el-input :model-value="sourceEditorRow.batch_no" disabled /></el-form-item>
          <el-form-item label="数量"><el-input-number v-model="sourceEditorForm.quantity" :min="0.0001" :precision="4" /></el-form-item>
          <el-form-item label="状态">
            <el-select v-model="sourceEditorForm.status" style="width: 100%">
              <el-option v-for="item in batchStatusOptions" :key="item" :label="item" :value="item" />
            </el-select>
          </el-form-item>
          <el-form-item label="物料齐套时间">
            <el-date-picker v-model="sourceEditorForm.material_ready_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ssZ" style="width: 100%" />
          </el-form-item>
        </template>
        <template v-else-if="sourceEditorDomain === 'machines'">
          <el-form-item label="设备"><el-input :model-value="`${sourceEditorRow.machine_code} ${sourceEditorRow.machine_name || ''}`" disabled /></el-form-item>
          <el-form-item label="状态">
            <el-select v-model="sourceEditorForm.status" style="width: 100%">
              <el-option v-for="item in machineStatusOptions" :key="item" :label="item" :value="item" />
            </el-select>
          </el-form-item>
          <el-form-item label="排程优先级"><el-input-number v-model="sourceEditorForm.priority_no" :min="1" /></el-form-item>
          <el-form-item label="批容量"><el-input-number v-model="sourceEditorForm.batch_capacity" :min="0.0001" :precision="4" /></el-form-item>
        </template>
        <template v-else>
          <el-form-item label="资源"><el-input :model-value="sourceEditorRow.resource_code" disabled /></el-form-item>
          <el-form-item label="日历类型">
            <el-select v-model="sourceEditorForm.calendar_type" style="width: 100%">
              <el-option v-for="item in calendarTypeOptions" :key="item" :label="item" :value="item" />
            </el-select>
          </el-form-item>
          <el-form-item label="开始时间"><el-date-picker v-model="sourceEditorForm.start_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ssZ" style="width: 100%" /></el-form-item>
          <el-form-item label="结束时间"><el-date-picker v-model="sourceEditorForm.end_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ssZ" style="width: 100%" /></el-form-item>
          <el-form-item label="班次"><el-input v-model="sourceEditorForm.shift_name" maxlength="64" /></el-form-item>
          <el-form-item label="原因"><el-input v-model="sourceEditorForm.reason" maxlength="255" /></el-form-item>
          <el-form-item label="状态">
            <el-select v-model="sourceEditorForm.status" style="width: 100%">
              <el-option label="ACTIVE" value="ACTIVE" /><el-option label="INACTIVE" value="INACTIVE" />
            </el-select>
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="sourceEditorVisible = false">取消</el-button>
        <el-button type="primary" :loading="sourceSaving" @click="saveSourceData">保存并重新校验</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="algorithmConfigVisible" title="排程参数版本" width="620px" destroy-on-close>
      <el-alert title="保存会创建新的参数版本并立即用于后续求解，历史方案保持原配置不变" type="info" :closable="false" show-icon class="source-editor-alert" />
      <el-form label-width="130px">
        <el-form-item label="版本名称"><el-input v-model="algorithmConfigForm.config_name" maxlength="128" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="algorithmConfigForm.description" maxlength="2000" /></el-form-item>
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="延期权重"><el-input-number v-model="algorithmConfigForm.tardiness_weight" :min="1" :max="100000" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="优先级影响"><el-input-number v-model="algorithmConfigForm.priority_weight" :min="1" :max="1000" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="完工周期权重"><el-input-number v-model="algorithmConfigForm.makespan_weight" :min="0" :max="10000" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="设备偏好权重"><el-input-number v-model="algorithmConfigForm.resource_rank_weight" :min="0" :max="10000" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="求解时限(秒)"><el-input-number v-model="algorithmConfigForm.solver_time_limit_seconds" :min="1" :max="60" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="求解线程数"><el-input-number v-model="algorithmConfigForm.solver_workers" :min="1" :max="32" /></el-form-item></el-col>
        </el-row>
        <el-form-item label="随机种子"><el-input-number v-model="algorithmConfigForm.random_seed" :min="0" :max="2147483647" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="algorithmConfigVisible = false">取消</el-button><el-button type="primary" :loading="algorithmConfigSaving" @click="saveAlgorithmConfig">保存并重新求解</el-button></template>
    </el-dialog>

    <el-dialog v-model="adjustmentVisible" title="调整排程任务" width="520px" destroy-on-close>
      <el-form label-width="92px">
        <el-form-item label="生产批次">
          <span>{{ adjustmentTask?.batch_no }} · {{ adjustmentTask?.operation_name }}</span>
        </el-form-item>
        <el-form-item label="设备" required>
          <el-select
            v-model="adjustmentForm.resource_id"
            placeholder="选择可用设备"
            class="form-control"
          >
            <el-option
              v-for="machine in adjustmentMachines"
              :key="machine.id"
              :label="`${machine.machine_code} · ${machine.machine_name}`"
              :value="machine.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="开始时间" required>
          <el-date-picker
            v-model="adjustmentForm.planned_start"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            format="YYYY-MM-DD HH:mm"
            placeholder="选择开始时间"
            class="form-control"
          />
        </el-form-item>
        <el-form-item label="调整原因" required>
          <el-input
            v-model="adjustmentForm.reason"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="adjustmentVisible = false">取消</el-button>
        <el-button type="primary" :loading="adjusting" @click="submitAdjustment">
          保存调整
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="completionVisible" title="完成任务报工" width="440px" destroy-on-close>
      <el-form label-width="88px">
        <el-form-item label="任务">
          <span>{{ completionTask?.batch_no }} · {{ completionTask?.operation_name }}</span>
        </el-form-item>
        <el-form-item label="合格数量" required>
          <el-input-number
            v-model="completionQuantity"
            :min="0.0001"
            :max="completionTask?.planned_quantity || 0"
            :precision="2"
            class="form-control"
          />
          <span class="quantity-unit">{{ completionTask?.quantity_unit }}</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="completionVisible = false">取消</el-button>
        <el-button type="success" :loading="executing" @click="submitCompletion">
          确认完成
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="exceptionVisible" title="登记排程异常" width="520px" destroy-on-close>
      <el-form label-width="96px">
        <el-form-item label="关联任务" required>
          <el-select v-model="exceptionForm.task_id" class="form-control" placeholder="选择受影响任务">
            <el-option
              v-for="task in scheduleTasks"
              :key="task.id"
              :label="`${task.batch_no} · ${task.operation_name} · ${task.resource_code || '未分配设备'}`"
              :value="task.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="异常类型" required>
          <el-radio-group v-model="exceptionForm.exception_type">
            <el-radio-button value="equipment_fault">设备故障</el-radio-button>
            <el-radio-button value="material_shortage">物料短缺</el-radio-button>
            <el-radio-button value="delivery_risk">交期风险</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="exceptionForm.exception_type === 'equipment_fault'" label="故障级别">
          <el-select v-model="exceptionForm.severity" class="form-control">
            <el-option label="低" value="LOW" />
            <el-option label="中" value="MEDIUM" />
            <el-option label="高" value="HIGH" />
            <el-option label="严重" value="CRITICAL" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="exceptionForm.exception_type === 'equipment_fault'" label="预计恢复" required>
          <el-date-picker v-model="exceptionForm.expected_recover_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" format="YYYY-MM-DD HH:mm" class="form-control" />
        </el-form-item>
        <el-form-item v-if="exceptionForm.exception_type === 'material_shortage'" label="短缺数量" required>
          <el-input-number v-model="exceptionForm.shortage_qty" :min="0.0001" :precision="2" class="form-control" />
        </el-form-item>
        <el-form-item v-if="exceptionForm.exception_type === 'delivery_risk'" label="要求交期" required>
          <el-date-picker v-model="exceptionForm.due_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" format="YYYY-MM-DD HH:mm" class="form-control" />
        </el-form-item>
        <el-form-item label="异常说明" required>
          <el-input v-model="exceptionForm.reason" type="textarea" :rows="3" maxlength="500" show-word-limit />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="exceptionVisible = false">取消</el-button>
        <el-button type="warning" :loading="registeringException" @click="submitExceptionRegistration">登记并分析</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resolutionVisible" title="确认异常已处理" width="440px" destroy-on-close>
      <el-form label-width="96px">
        <el-form-item label="异常类型">
          <span>{{ resolutionImpact?.impact_type }}</span>
        </el-form-item>
        <el-form-item v-if="resolutionImpact?.source_type === 'delivery_risk'" label="确认交期" required>
          <el-date-picker
            v-model="resolutionDueAt"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            format="YYYY-MM-DD HH:mm"
            class="form-control"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="resolutionVisible = false">取消</el-button>
        <el-button type="success" :loading="resolving" @click="submitResolution">确认处理</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { Download } from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  activateXinlanSchedulePlan,
  adjustXinlanScheduleTask,
  cancelXinlanSchedulePlan,
  confirmXinlanSchedulePlan,
  exportXinlanSchedulePlan,
  exportXinlanSchedulePlanAudit,
  generateXinlanSchedulePlan,
  getXinlanDiagnostics,
  getXinlanActiveAlgorithmConfig,
  getXinlanOverview,
  getXinlanSchedulePlan,
  getXinlanSchedulePlanAudit,
  getXinlanSchedulePlanComparison,
  getXinlanSchedulePlans,
  getXinlanSchedulePlanImpactAnalysis,
  getXinlanScheduleInputPreview,
  getXinlanScheduleTaskAdjustmentOptions,
  getXinlanSuggestionPreview,
  recordXinlanScheduleTaskExecution,
  registerXinlanScheduleException,
  replanXinlanSchedulePlan,
  resolveXinlanScheduleException,
  setXinlanScheduleTaskLock,
  saveXinlanAlgorithmConfig,
  updateXinlanSourceData,
  type XinlanPlanAuditQuery,
} from "@/api/module_xinlan";
import download from "@/plugins/download";

defineOptions({ name: "XinlanDashboard" });

interface ScheduleTask {
  id: number;
  task_no: string;
  batch_no: string;
  operation_name: string;
  resource_id: number;
  resource_code: string;
  planned_start: string;
  planned_end: string;
  duration_minutes: number;
  planned_quantity: number;
  quantity_unit: string;
  execution_status?: "PLANNED" | "LOCKED" | "RUNNING" | "DONE";
  execution_display_status?: "PLANNED" | "LOCKED" | "RUNNING" | "PAUSED" | "DONE";
  lock_state?: "UNLOCKED" | "LOCKED" | "STARTED";
  actual_started_at?: string;
  actual_finished_at?: string;
  completed_quantity?: number;
}

interface SavedPlan {
  id: number;
  plan_no: string;
  solver_status: string;
  task_count: number;
  created_time: string;
  status: string;
  is_active?: boolean;
  baseline_plan_id?: number;
  baseline_plan_no?: string;
}

interface SavedPlanDetail {
  plan: Record<string, any>;
  tasks: ScheduleTask[];
  metrics: Array<Record<string, any>>;
}

const loading = ref(false);
const overview = ref<Record<string, any>>({});
const diagnostics = ref<Record<string, any>>({});
const preview = ref<Record<string, any>>({});
const previewLoading = ref(false);
const previewSampleSize = ref(8);
const algorithmConfig = ref<Record<string, any>>({});
const algorithmConfigVisible = ref(false);
const algorithmConfigSaving = ref(false);
const algorithmConfigForm = ref<Record<string, any>>({});
const sourceEditorVisible = ref(false);
const sourceSaving = ref(false);
const sourceEditorDomain = ref("");
const sourceEditorRow = ref<Record<string, any>>({});
const sourceEditorForm = ref<Record<string, any>>({});
const batchStatusOptions = ["READY", "RELEASED", "HOLD", "COMPLETED", "CANCELLED"];
const machineStatusOptions = ["AVAILABLE", "MAINTENANCE", "DOWN", "INACTIVE"];
const calendarTypeOptions = ["WORK", "OVERTIME", "MAINTENANCE", "DOWNTIME"];
const suggestion = ref<Record<string, any> | null>(null);
const savedPlans = ref<SavedPlan[]>([]);
const activePlan = ref<SavedPlanDetail | null>(null);
const planComparison = ref<Record<string, any> | null>(null);
const comparisonLoading = ref(false);
const planAudit = ref<Array<Record<string, any>>>([]);
const auditLoading = ref(false);
const exportingPlan = ref(false);
const exportingAudit = ref(false);
const auditPage = ref(1);
const auditPageSize = ref(20);
const auditTotal = ref(0);
const auditFilters = ref({
  change_type: "",
  task_no: "",
  operator_name: "",
  occurred_range: [] as Date[] | null,
});
const auditTypeOptions = [
  { value: "PLAN_GENERATED", label: "草稿方案生成" },
  { value: "PLAN_REPLANNED", label: "异常重排生成" },
  { value: "PLAN_CONFIRMED", label: "方案确认" },
  { value: "PLAN_CANCELLED", label: "方案取消" },
  { value: "PLAN_REACTIVATED", label: "方案重新启用" },
  { value: "MANUAL_TASK_ADJUSTMENT", label: "任务人工调整" },
  { value: "TASK_LOCKED", label: "任务锁定" },
  { value: "TASK_UNLOCKED", label: "任务解锁" },
  { value: "TASK_STARTED", label: "任务开始" },
  { value: "TASK_PAUSED", label: "任务暂停" },
  { value: "TASK_COMPLETED", label: "任务完成" },
  { value: "EXCEPTION_REGISTERED", label: "异常登记" },
  { value: "EXCEPTION_RESOLVED", label: "异常处理" },
];
const saving = ref(false);
const plansLoading = ref(false);
const impactsLoading = ref(false);
const replanning = ref(false);
const impactAnalysis = ref<Record<string, any> | null>(null);
const descriptionColumns = ref(window.innerWidth < 768 ? 1 : 4);
const adjustmentVisible = ref(false);
const adjusting = ref(false);
const adjustmentTask = ref<ScheduleTask | null>(null);
const adjustmentMachines = ref<Array<{ id: number; machine_code: string; machine_name: string }>>(
  []
);
const adjustmentForm = ref({
  resource_id: undefined as number | undefined,
  planned_start: "",
  reason: "",
});
const completionVisible = ref(false);
const completionTask = ref<ScheduleTask | null>(null);
const completionQuantity = ref<number>(0);
const executing = ref(false);
const exceptionVisible = ref(false);
const registeringException = ref(false);
const resolutionVisible = ref(false);
const resolving = ref(false);
const resolutionImpact = ref<Record<string, any> | null>(null);
const resolutionDueAt = ref("");
const exceptionForm = ref({
  task_id: undefined as number | undefined,
  exception_type: "equipment_fault" as "equipment_fault" | "material_shortage" | "delivery_risk",
  severity: "MEDIUM" as "LOW" | "MEDIUM" | "HIGH" | "CRITICAL",
  expected_recover_at: "",
  shortage_qty: undefined as number | undefined,
  due_at: "",
  reason: "",
});

const overviewCards = computed(() => [
  { label: "销售订单", value: overview.value.sales_orders ?? 0 },
  { label: "生产订单", value: overview.value.production_orders ?? 0 },
  { label: "设备", value: overview.value.machines ?? 0 },
  { label: "本次排程任务", value: scheduleTasks.value.length },
]);

const diagnosticIssues = computed(() => [
  ...(diagnostics.value.errors || []).map((item: any) => ({
    ...item,
    level: item.level || "错误",
    section_label: item.section_label || item.section,
  })),
  ...(diagnostics.value.warnings || []).map((item: any) => ({
    ...item,
    level: item.level || "警告",
    section_label: item.section_label || item.section,
  })),
]);
const previewTables = computed(() => preview.value.source_tables || {});
const previewSections = computed(() => {
  const sections = preview.value.sections || {};
  return Object.fromEntries(
    Object.entries(sections).map(([key, value]: [string, any]) => [
      key,
      {
        label: diagnostics.value.section_labels?.[key] || value.name || key,
        count: value.count || 0,
        sample: value.sample || [],
        columns: value.sample?.[0] ? Object.keys(value.sample[0]) : [],
      },
    ])
  );
});
const previewCards = computed(() =>
  (diagnostics.value.check_items || []).slice(0, 8).map((item: any) => ({
    label: item.section_label,
    value: item.count ?? 0,
    status: item.status || "pass",
    hint: item.required ? "必需" : "可选",
  }))
);
const sourceEditorTitle = computed(() => {
  const labels: Record<string, string> = {
    production_batches: "编辑生产批次",
    machines: "编辑设备状态",
    resource_calendars: "编辑设备日历",
  };
  return labels[sourceEditorDomain.value] || "编辑模拟源数据";
});
const scheduleTasks = computed<ScheduleTask[]>(
  () => activePlan.value?.tasks || suggestion.value?.tasks || []
);
const lockedTaskCount = computed(() => {
  if (activePlan.value) {
    return scheduleTasks.value.filter((task) => task.lock_state === "LOCKED").length;
  }
  return suggestion.value?.locked_task_count || 0;
});
const currentSolverStatus = computed(
  () => activePlan.value?.plan.solver_status || suggestion.value?.solver_status
);
const solverStatusType = computed(() => {
  return statusType(currentSolverStatus.value);
});
const solverDuration = computed(() => {
  if (activePlan.value) {
    const metric = activePlan.value.metrics.find((item) => item.metric_code === "SOLVER_TIME");
    return metric ? `${(Number(metric.metric_value) * 1000).toFixed(0)} ms` : "-";
  }
  const seconds = suggestion.value?.wall_time_seconds;
  return typeof seconds === "number" ? `${(seconds * 1000).toFixed(0)} ms` : "-";
});

function statusType(status?: string) {
  if (["OPTIMAL", "FEASIBLE"].includes(status || "")) return "success";
  if (status) return "danger";
  return "info";
}

function executionStatusType(status?: string) {
  if (status === "DONE") return "success";
  if (status === "RUNNING") return "primary";
  if (status === "PAUSED" || status === "LOCKED") return "warning";
  return "info";
}

function checkLabel(status: string) {
  return { pass: "正常", warning: "警告", error: "缺失" }[status] || status;
}

function checkTagType(status: string) {
  if (status === "pass") return "success";
  if (status === "warning") return "warning";
  return "danger";
}

function comparisonLabel(changeType: string) {
  return { ADDED: "新增", REMOVED: "移除", ADJUSTED: "已调整", UNCHANGED: "未变化" }[changeType] || changeType;
}

function comparisonTagType(changeType: string) {
  if (changeType === "ADDED") return "success";
  if (changeType === "REMOVED") return "danger";
  if (changeType === "ADJUSTED") return "warning";
  return "info";
}

function comparisonRowClass({ row }: { row: Record<string, any> }) {
  return row.change_type === "UNCHANGED" ? "" : "comparison-row-changed";
}

function auditTypeLabel(changeType: string) {
  return auditTypeOptions.find((option) => option.value === changeType)?.label || changeType;
}

function auditTagType(changeType: string) {
  if (["PLAN_CONFIRMED", "PLAN_REACTIVATED", "TASK_COMPLETED"].includes(changeType)) return "success";
  if (["PLAN_CANCELLED", "EXCEPTION_REGISTERED"].includes(changeType)) return "danger";
  if (["TASK_PAUSED", "TASK_LOCKED", "MANUAL_TASK_ADJUSTMENT"].includes(changeType)) return "warning";
  return "info";
}

function taskDisplayStatus(task: ScheduleTask) {
  return task.execution_display_status || task.execution_status || "PLANNED";
}
const timelineStart = computed(() => {
  const values = scheduleTasks.value
    .map((task) => Date.parse(task.planned_start))
    .filter(Number.isFinite);
  return values.length ? Math.min(...values) : 0;
});
const timelineEnd = computed(() => {
  const values = scheduleTasks.value
    .map((task) => Date.parse(task.planned_end))
    .filter(Number.isFinite);
  return values.length ? Math.max(...values) : 0;
});
const timelineSpan = computed(() => Math.max(timelineEnd.value - timelineStart.value, 1));
const ganttMinWidth = computed(() => Math.max(900, 220 + (timelineSpan.value / 3_600_000) * 72));
const timelineTicks = computed(() => {
  if (!timelineStart.value || !timelineEnd.value) return [];
  const tickCount = 6;
  return Array.from({ length: tickCount + 1 }, (_, index) => {
    const timestamp = timelineStart.value + (timelineSpan.value * index) / tickCount;
    return {
      timestamp,
      position: (index / tickCount) * 100,
      label: new Intl.DateTimeFormat("zh-CN", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      }).format(timestamp),
    };
  });
});
const ganttRows = computed(() => {
  const groups = new Map<string, ScheduleTask[]>();
  scheduleTasks.value.forEach((task) => {
    const resourceCode = task.resource_code || "未分配设备";
    groups.set(resourceCode, [...(groups.get(resourceCode) || []), task]);
  });
  return [...groups.entries()]
    .map(([resourceCode, tasks]) => ({
      resourceCode,
      tasks: tasks.sort((a, b) => Date.parse(a.planned_start) - Date.parse(b.planned_start)),
    }))
    .sort((a, b) => a.resourceCode.localeCompare(b.resourceCode));
});

function formatDateTime(value?: string) {
  if (!value) return "-";
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
}

function formatAuditJson(value: unknown) {
  if (!value) return "-";
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

function taskBarStyle(task: ScheduleTask) {
  const start = Date.parse(task.planned_start);
  const end = Date.parse(task.planned_end);
  return {
    left: `${((start - timelineStart.value) / timelineSpan.value) * 100}%`,
    width: `${Math.max(((end - start) / timelineSpan.value) * 100, 2)}%`,
  };
}

function batchClass(batchNo: string) {
  const value = [...batchNo].reduce((sum, character) => sum + character.charCodeAt(0), 0);
  return `batch-color-${value % 4}`;
}

function updateResponsiveState() {
  descriptionColumns.value = window.innerWidth < 768 ? 1 : window.innerWidth < 1100 ? 2 : 4;
}

function isEditableSource(domain: string | number) {
  return ["production_batches", "machines", "resource_calendars"].includes(String(domain));
}

function openAlgorithmConfig() {
  const values = algorithmConfig.value.values || {};
  algorithmConfigForm.value = {
    config_name: `${algorithmConfig.value.config_name || "排程参数"} 调整版`,
    description: algorithmConfig.value.description || "",
    ...values,
  };
  algorithmConfigVisible.value = true;
}

async function saveAlgorithmConfig() {
  if (!algorithmConfigForm.value.config_name?.trim()) {
    ElMessage.warning("请填写版本名称");
    return;
  }
  algorithmConfigSaving.value = true;
  try {
    const response = await saveXinlanAlgorithmConfig(algorithmConfigForm.value);
    algorithmConfig.value = response.data.data || {};
    algorithmConfigVisible.value = false;
    const suggestionRes = await getXinlanSuggestionPreview();
    suggestion.value = suggestionRes.data.data || {};
    activePlan.value = null;
    ElMessage.success("新参数版本已生效并完成重新求解");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "排程参数保存失败");
    console.error(error);
  } finally {
    algorithmConfigSaving.value = false;
  }
}

function openSourceEditor(domain: string, row: Record<string, any>) {
  sourceEditorDomain.value = domain;
  sourceEditorRow.value = row;
  const fields: Record<string, string[]> = {
    production_batches: ["quantity", "status", "material_ready_at"],
    machines: ["status", "priority_no", "batch_capacity"],
    resource_calendars: [
      "calendar_type",
      "start_at",
      "end_at",
      "shift_name",
      "reason",
      "status",
    ],
  };
  sourceEditorForm.value = Object.fromEntries(
    fields[domain].map((field) => [field, row[field] ?? null])
  );
  sourceEditorVisible.value = true;
}

async function saveSourceData() {
  if (!sourceEditorDomain.value || !sourceEditorRow.value.id) return;
  if (
    sourceEditorDomain.value === "resource_calendars" &&
    Date.parse(sourceEditorForm.value.end_at) <= Date.parse(sourceEditorForm.value.start_at)
  ) {
    ElMessage.warning("结束时间必须晚于开始时间");
    return;
  }
  sourceSaving.value = true;
  try {
    const response = await updateXinlanSourceData(
      sourceEditorDomain.value as "production_batches" | "machines" | "resource_calendars",
      sourceEditorRow.value.id,
      { version: sourceEditorRow.value.version, ...sourceEditorForm.value }
    );
    diagnostics.value = response.data.data?.diagnostics || diagnostics.value;
    sourceEditorVisible.value = false;
    await Promise.all([loadPreview(), loadSuggestionAfterSourceUpdate()]);
    ElMessage.success("模拟源数据已保存并重新校验");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "源数据保存失败，请刷新后重试");
    console.error(error);
  } finally {
    sourceSaving.value = false;
  }
}

async function loadSuggestionAfterSourceUpdate() {
  const response = await getXinlanSuggestionPreview();
  suggestion.value = response.data.data || {};
  activePlan.value = null;
}

async function loadAll() {
  loading.value = true;
  try {
    const [overviewRes, diagnosticsRes, suggestionRes, previewRes, configRes] = await Promise.all([
      getXinlanOverview(),
      getXinlanDiagnostics(),
      getXinlanSuggestionPreview(),
      getXinlanScheduleInputPreview(previewSampleSize.value),
      getXinlanActiveAlgorithmConfig(),
    ]);
    overview.value = overviewRes.data.data || {};
    diagnostics.value = diagnosticsRes.data.data || {};
    suggestion.value = suggestionRes.data.data || {};
    preview.value = previewRes.data.data || {};
    algorithmConfig.value = configRes.data.data || {};
    activePlan.value = null;
    await loadPlans();
  } catch (error) {
    ElMessage.error("排程数据加载失败，请检查后端服务和数据库连接");
    console.error(error);
  } finally {
    loading.value = false;
  }
}

async function loadPlans() {
  plansLoading.value = true;
  try {
    const response = await getXinlanSchedulePlans();
    savedPlans.value = response.data.data?.items || [];
  } finally {
    plansLoading.value = false;
  }
}

async function loadPreview() {
  previewLoading.value = true;
  try {
    const response = await getXinlanScheduleInputPreview(previewSampleSize.value);
    preview.value = response.data.data || {};
  } catch (error) {
    ElMessage.error("源数据预览加载失败");
    console.error(error);
  } finally {
    previewLoading.value = false;
  }
}

async function savePlan() {
  if (!diagnostics.value.ready) {
    ElMessage.warning("源数据未通过检查，不能保存草稿");
    return;
  }
  saving.value = true;
  try {
    const response = await generateXinlanSchedulePlan();
    activePlan.value = response.data.data || null;
    await loadPlans();
    ElMessage.success("排程方案已保存为草稿");
  } catch (error) {
    ElMessage.error("保存方案失败，请重新求解后再试");
    console.error(error);
  } finally {
    saving.value = false;
  }
}

async function openPlan(planId: number) {
  try {
    const response = await getXinlanSchedulePlan(planId);
    activePlan.value = response.data.data || null;
    await Promise.all([loadImpacts(), loadComparison(), loadAudit(true)]);
  } catch (error) {
    ElMessage.error("方案详情加载失败");
    console.error(error);
  }
}

async function loadImpacts() {
  if (!activePlan.value) return;
  impactsLoading.value = true;
  try {
    const response = await getXinlanSchedulePlanImpactAnalysis(activePlan.value.plan.id);
    impactAnalysis.value = response.data.data || null;
  } catch (error) {
    ElMessage.error("异常影响分析加载失败");
    console.error(error);
  } finally {
    impactsLoading.value = false;
  }
}

async function loadAudit(resetPage = false) {
  if (!activePlan.value) {
    planAudit.value = [];
    auditTotal.value = 0;
    return;
  }
  if (resetPage) auditPage.value = 1;
  auditLoading.value = true;
  try {
    const response = await getXinlanSchedulePlanAudit(activePlan.value.plan.id, {
      ...buildAuditFilterQuery(),
      page_no: auditPage.value,
      page_size: auditPageSize.value,
    });
    const data = response.data.data;
    planAudit.value = data?.items || [];
    auditTotal.value = data?.total || 0;
  } catch (error) {
    ElMessage.error("操作审计加载失败");
    console.error(error);
  } finally {
    auditLoading.value = false;
  }
}

function buildAuditFilterQuery(): XinlanPlanAuditQuery {
  const [occurredFrom, occurredTo] = auditFilters.value.occurred_range || [];
  return {
    change_type: auditFilters.value.change_type || undefined,
    task_no: auditFilters.value.task_no.trim() || undefined,
    operator_name: auditFilters.value.operator_name.trim() || undefined,
    occurred_from: occurredFrom?.toISOString(),
    occurred_to: occurredTo?.toISOString(),
  };
}

async function exportAudit() {
  if (!activePlan.value) return;
  exportingAudit.value = true;
  try {
    const response = await exportXinlanSchedulePlanAudit(
      activePlan.value.plan.id,
      buildAuditFilterQuery()
    );
    const planNo = String(activePlan.value.plan.plan_no || activePlan.value.plan.id).replace(
      /[\\/:*?"<>|]/g,
      "_"
    );
    const date = new Date().toLocaleDateString("zh-CN").replaceAll("/", "-");
    download.saveAs(response.data, `鑫兰排程操作审计_${planNo}_${date}.xlsx`);
    ElMessage.success("审计记录导出成功");
  } catch (error) {
    ElMessage.error("审计记录导出失败");
    console.error(error);
  } finally {
    exportingAudit.value = false;
  }
}

async function exportPlan() {
  if (!activePlan.value) return;
  exportingPlan.value = true;
  try {
    const response = await exportXinlanSchedulePlan(activePlan.value.plan.id);
    const planNo = String(activePlan.value.plan.plan_no || activePlan.value.plan.id).replace(
      /[\\/:*?"<>|]/g,
      "_"
    );
    const date = new Date().toLocaleDateString("zh-CN").replaceAll("/", "-");
    download.saveAs(response.data, `鑫兰排程方案_${planNo}_${date}.xlsx`);
    ElMessage.success("排程方案导出成功");
  } catch (error) {
    ElMessage.error("排程方案导出失败");
    console.error(error);
  } finally {
    exportingPlan.value = false;
  }
}

function applyAuditFilters() {
  loadAudit(true);
}

function resetAuditFilters() {
  auditFilters.value = {
    change_type: "",
    task_no: "",
    operator_name: "",
    occurred_range: [],
  };
  loadAudit(true);
}

function handleAuditPageSizeChange() {
  loadAudit(true);
}

async function cancelPlan(plan: SavedPlan) {
  try {
    await ElMessageBox.confirm(`确认取消草稿“${plan.plan_no}”？`, "取消方案", {
      type: "warning",
      confirmButtonText: "确认取消",
      cancelButtonText: "返回",
    });
    const response = await cancelXinlanSchedulePlan(plan.id, "用户未采用该重排草稿");
    if (activePlan.value?.plan.id === plan.id) activePlan.value = response.data.data || null;
    await Promise.all([loadPlans(), loadAudit(true)]);
    ElMessage.success("草稿已取消并记录审计");
  } catch (error: any) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error?.response?.data?.detail || "取消方案失败");
  }
}

async function activatePlan(plan: SavedPlan) {
  try {
    await ElMessageBox.confirm(`确认将“${plan.plan_no}”重新设为当前方案？`, "切换当前方案", {
      type: "warning",
      confirmButtonText: "确认切换",
      cancelButtonText: "返回",
    });
    const response = await activateXinlanSchedulePlan(plan.id, "用户重新启用历史确认方案");
    activePlan.value = response.data.data || null;
    await Promise.all([loadPlans(), loadImpacts(), loadComparison(), loadAudit(true)]);
    ElMessage.success("历史方案已重新设为当前方案");
  } catch (error: any) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error?.response?.data?.detail || "切换方案失败");
  }
}

async function loadComparison() {
  if (!activePlan.value?.plan.baseline_plan_id) {
    planComparison.value = null;
    return;
  }
  comparisonLoading.value = true;
  try {
    const response = await getXinlanSchedulePlanComparison(activePlan.value.plan.id);
    planComparison.value = response.data.data || null;
  } catch (error) {
    planComparison.value = null;
    ElMessage.error("方案对比加载失败");
    console.error(error);
  } finally {
    comparisonLoading.value = false;
  }
}

async function replanImpactedTasks() {
  if (!activePlan.value || !impactAnalysis.value?.replan_count) return;
  replanning.value = true;
  try {
    const response = await replanXinlanSchedulePlan(activePlan.value.plan.id);
    activePlan.value = response.data.data || null;
    await Promise.all([loadPlans(), loadImpacts(), loadComparison(), loadAudit(true)]);
    ElMessage.success("受影响任务已重新求解并保存为新草稿");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "重新排程失败");
    console.error(error);
  } finally {
    replanning.value = false;
  }
}

function openExceptionRegistration() {
  if (!activePlan.value || !scheduleTasks.value.length) return;
  const task = scheduleTasks.value[0];
  exceptionForm.value = {
    task_id: task.id,
    exception_type: "equipment_fault",
    severity: "MEDIUM",
    expected_recover_at: toDatePickerValue(task.planned_end),
    shortage_qty: undefined,
    due_at: toDatePickerValue(task.planned_start),
    reason: "",
  };
  exceptionVisible.value = true;
}

async function submitExceptionRegistration() {
  if (!activePlan.value || !exceptionForm.value.task_id || !exceptionForm.value.reason.trim()) {
    ElMessage.warning("请完整填写异常信息");
    return;
  }
  const form = exceptionForm.value;
  if (form.exception_type === "equipment_fault" && !form.expected_recover_at) {
    ElMessage.warning("请选择预计恢复时间");
    return;
  }
  if (form.exception_type === "material_shortage" && !form.shortage_qty) {
    ElMessage.warning("请填写短缺数量");
    return;
  }
  if (form.exception_type === "delivery_risk" && !form.due_at) {
    ElMessage.warning("请选择要求交期");
    return;
  }
  registeringException.value = true;
  try {
    const response = await registerXinlanScheduleException(activePlan.value.plan.id, form.task_id, {
      exception_type: form.exception_type,
      severity: form.severity,
      expected_recover_at: form.expected_recover_at || undefined,
      shortage_qty: form.shortage_qty,
      due_at: form.due_at || undefined,
      reason: form.reason.trim(),
    });
    impactAnalysis.value = response.data.data || null;
    await loadAudit(true);
    exceptionVisible.value = false;
    ElMessage.success("异常已登记，影响分析已更新");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "异常登记失败");
    console.error(error);
  } finally {
    registeringException.value = false;
  }
}

function resolveImpact(impact: Record<string, any>) {
  resolutionImpact.value = impact;
  resolutionDueAt.value = impact.source_type === "delivery_risk" ? toDatePickerValue(impact.planned_end) : "";
  resolutionVisible.value = true;
}

async function submitResolution() {
  if (!activePlan.value || !resolutionImpact.value) return;
  if (resolutionImpact.value.source_type === "delivery_risk" && !resolutionDueAt.value) {
    ElMessage.warning("请选择确认交期");
    return;
  }
  resolving.value = true;
  try {
    const response = await resolveXinlanScheduleException(
      activePlan.value.plan.id,
      resolutionImpact.value.task_id,
      {
        exception_type: resolutionImpact.value.source_type,
        exception_id: resolutionImpact.value.exception_id || undefined,
        due_at: resolutionDueAt.value || undefined,
      }
    );
    impactAnalysis.value = response.data.data || null;
    await loadAudit(true);
    resolutionVisible.value = false;
    ElMessage.success("异常已处理，影响分析已更新");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "异常处理失败");
    console.error(error);
  } finally {
    resolving.value = false;
  }
}

async function confirmPlan() {
  if (!activePlan.value) return;
  try {
    const response = await confirmXinlanSchedulePlan(activePlan.value.plan.id);
    activePlan.value = response.data.data || null;
    await Promise.all([loadPlans(), loadAudit(true)]);
    ElMessage.success("方案已确认并设为当前有效方案");
  } catch (error) {
    ElMessage.error("方案确认失败");
    console.error(error);
  }
}

async function toggleTaskLock(task: any) {
  if (!activePlan.value) return;
  const locked = task.lock_state !== "LOCKED";
  try {
    const response = await setXinlanScheduleTaskLock(activePlan.value.plan.id, task.id, locked);
    activePlan.value = response.data.data || null;
    await loadAudit(true);
    ElMessage.success(locked ? "任务已锁定" : "任务已解除锁定");
  } catch (error) {
    ElMessage.error(locked ? "任务锁定失败" : "解除锁定失败");
    console.error(error);
  }
}

async function recordExecution(task: ScheduleTask, action: "start" | "pause") {
  if (!activePlan.value) return;
  executing.value = true;
  try {
    const response = await recordXinlanScheduleTaskExecution(
      activePlan.value.plan.id,
      task.id,
      action
    );
    activePlan.value = response.data.data || null;
    ElMessage.success(action === "start" ? "任务已开始并锁定" : "任务已暂停");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "执行反馈提交失败");
    console.error(error);
  } finally {
    executing.value = false;
  }
}

function openCompletion(task: ScheduleTask) {
  completionTask.value = task;
  completionQuantity.value = Number(task.planned_quantity);
  completionVisible.value = true;
}

async function submitCompletion() {
  if (!activePlan.value || !completionTask.value || completionQuantity.value <= 0) {
    ElMessage.warning("请填写有效的合格数量");
    return;
  }
  executing.value = true;
  try {
    const response = await recordXinlanScheduleTaskExecution(
      activePlan.value.plan.id,
      completionTask.value.id,
      "complete",
      completionQuantity.value
    );
    activePlan.value = response.data.data || null;
    completionVisible.value = false;
    ElMessage.success("任务已完成，报工数据已记录");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "完成报工失败");
    console.error(error);
  } finally {
    executing.value = false;
  }
}

function toDatePickerValue(value: string) {
  const date = new Date(value);
  const offset = date.getTimezoneOffset() * 60_000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 19);
}

async function openAdjustment(task: any) {
  if (!activePlan.value || task.lock_state !== "UNLOCKED") return;
  try {
    const response = await getXinlanScheduleTaskAdjustmentOptions(
      activePlan.value.plan.id,
      task.id
    );
    const machines = response.data.data?.machines || [];
    adjustmentTask.value = task;
    adjustmentMachines.value = machines;
    adjustmentForm.value = {
      resource_id: machines.some((machine: { id: number }) => machine.id === task.resource_id)
        ? task.resource_id
        : machines[0]?.id,
      planned_start: toDatePickerValue(task.planned_start),
      reason: "",
    };
    adjustmentVisible.value = true;
  } catch (error) {
    ElMessage.error("可调整设备加载失败");
    console.error(error);
  }
}

async function submitAdjustment() {
  if (
    !activePlan.value ||
    !adjustmentTask.value ||
    !adjustmentForm.value.resource_id ||
    !adjustmentForm.value.planned_start ||
    !adjustmentForm.value.reason.trim()
  ) {
    ElMessage.warning("请完整填写调整信息和原因");
    return;
  }
  adjusting.value = true;
  try {
    const response = await adjustXinlanScheduleTask(
      activePlan.value.plan.id,
      adjustmentTask.value.id,
      {
        resource_id: adjustmentForm.value.resource_id,
        planned_start: adjustmentForm.value.planned_start,
        reason: adjustmentForm.value.reason.trim(),
      }
    );
    activePlan.value = response.data.data || null;
    await loadAudit(true);
    adjustmentVisible.value = false;
    ElMessage.success("排程任务已调整并记录审计");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "任务调整失败");
    console.error(error);
  } finally {
    adjusting.value = false;
  }
}

onMounted(() => {
  updateResponsiveState();
  window.addEventListener("resize", updateResponsiveState);
  loadAll();
});
onBeforeUnmount(() => window.removeEventListener("resize", updateResponsiveState));
</script>

<style scoped>
.xinlan-page {
  padding: 16px;
  color: #1f2937;
}

.page-head,
.panel-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.panel-actions {
  display: flex;
  gap: 8px;
}

.page-head {
  margin-bottom: 16px;
}

.page-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.page-head h2 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
}

.page-head p {
  margin: 6px 0 0;
  color: #667085;
}

.panel-title {
  font-weight: 600;
}

.plan-count {
  color: #909399;
  font-size: 12px;
  font-weight: 400;
}

.metric-card {
  margin-bottom: 16px;
}

.metric-label {
  color: #667085;
  font-size: 13px;
}

.metric-value {
  margin-top: 8px;
  font-size: 28px;
  font-weight: 700;
}

.panel {
  margin-top: 16px;
}

.preview-summary {
  margin-bottom: 12px;
}

.preview-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-height: 76px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid #e4e7ed;
  border-left-width: 4px;
  border-radius: 4px;
  background: #fff;
}

.preview-card strong {
  overflow: hidden;
  color: #303133;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.preview-card span {
  font-size: 22px;
  font-weight: 700;
  line-height: 26px;
}

.preview-card small,
.collapse-count {
  color: #909399;
  font-size: 12px;
}

.preview-card-pass {
  border-left-color: #67c23a;
}

.preview-card-warning {
  border-left-color: #e6a23c;
}

.preview-card-error {
  border-left-color: #f56c6c;
}

.preview-collapse {
  margin-top: 12px;
}

.collapse-count {
  margin-left: 8px;
}

.comparison-table {
  margin-top: 16px;
}

.audit-detail {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  padding: 12px 20px;
}

.audit-filters {
  padding: 12px 12px 0;
  margin-bottom: 12px;
  background: #f8fafc;
  border: 1px solid #e4e7ed;
}

.audit-filters :deep(.el-form-item) {
  margin-right: 12px;
  margin-bottom: 12px;
}

.audit-filters :deep(.el-input) {
  width: 160px;
}

.audit-type-select {
  width: 180px;
}

.audit-date-range {
  width: 350px;
}

.audit-pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
  overflow-x: auto;
}

.audit-detail pre {
  max-height: 260px;
  margin: 8px 0 0;
  padding: 10px;
  overflow: auto;
  background: #f5f7fa;
  border: 1px solid #e4e7ed;
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-all;
}

:deep(.comparison-row-changed td.el-table__cell) {
  background: #fff8e6;
}

@media (max-width: 768px) {
  .audit-filters :deep(.el-form-item) {
    display: flex;
    margin-right: 0;
  }

  .audit-filters :deep(.el-form-item__content),
  .audit-filters :deep(.el-input),
  .audit-type-select,
  .audit-date-range {
    width: 100%;
  }

  .audit-detail {
    grid-template-columns: 1fr;
  }
}

.form-control {
  width: 100%;
}

.quantity-unit {
  margin-left: 8px;
  color: #667085;
}

.gantt-wrap {
  margin-top: 20px;
  overflow-x: auto;
  border: 1px solid #dcdfe6;
}

.source-editor-alert {
  margin-bottom: 18px;
}

.gantt {
  --resource-width: 190px;
  background: #fff;
}

.gantt-head,
.gantt-row {
  display: grid;
  grid-template-columns: var(--resource-width) minmax(0, 1fr);
}

.gantt-head {
  height: 54px;
  border-bottom: 1px solid #dcdfe6;
  background: #f5f7fa;
}

.resource-head,
.resource-cell {
  padding: 0 14px;
  border-right: 1px solid #dcdfe6;
}

.resource-head {
  display: flex;
  align-items: center;
  color: #606266;
  font-size: 13px;
  font-weight: 600;
}

.timeline-head,
.timeline-lane {
  position: relative;
}

.time-tick {
  position: absolute;
  top: 10px;
  width: 80px;
  color: #606266;
  font-size: 12px;
  line-height: 18px;
  transform: translateX(-50%);
  text-align: center;
}

.time-tick:first-child {
  transform: none;
  text-align: left;
}

.time-tick:last-child {
  transform: translateX(-100%);
  text-align: right;
}

.gantt-row {
  min-height: 72px;
  border-bottom: 1px solid #ebeef5;
}

.gantt-row:last-child {
  border-bottom: 0;
}

.resource-cell {
  display: flex;
  flex-direction: column;
  justify-content: center;
  min-width: 0;
}

.resource-cell strong {
  overflow: hidden;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.resource-cell span {
  margin-top: 5px;
  color: #909399;
  font-size: 12px;
}

.timeline-lane {
  min-height: 72px;
  overflow: hidden;
  background: #fafafa;
}

.grid-line {
  position: absolute;
  top: 0;
  bottom: 0;
  border-left: 1px dashed #dcdfe6;
}

.task-bar {
  position: absolute;
  top: 13px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  box-sizing: border-box;
  height: 46px;
  min-width: 34px;
  padding: 5px 8px;
  overflow: hidden;
  border-left: 3px solid rgba(0, 0, 0, 0.22);
  border-radius: 4px;
  color: #fff;
  cursor: default;
}

.task-bar strong,
.task-bar span {
  overflow: hidden;
  font-size: 12px;
  line-height: 16px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-bar span {
  opacity: 0.86;
}

.batch-color-0 {
  background: #247ba0;
}

.batch-color-1 {
  background: #d95d39;
}

.batch-color-2 {
  background: #3b7a57;
}

.batch-color-3 {
  background: #795da3;
}

.task-tooltip {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-width: 320px;
}

.task-table {
  margin-top: 20px;
}

@media (max-width: 767px) {
  .xinlan-page {
    padding: 12px;
  }

  .page-head {
    align-items: flex-start;
  }

  .page-head p {
    max-width: 220px;
  }

  .gantt {
    --resource-width: 150px;
  }
}
</style>
