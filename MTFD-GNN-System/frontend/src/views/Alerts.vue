<template>
  <el-card>
    <template #header>
      <div style="display: flex; justify-content: space-between; align-items: center">
        <span style="font-weight: bold">警示通知</span>
        <el-button type="danger" size="small" :disabled="selectedAlertIds.length === 0" @click="confirmDeleteAlerts">
          删除选中 ({{ selectedAlertIds.length }})
        </el-button>
      </div>
    </template>

    <el-table :data="alerts" border stripe @selection-change="onAlertSelectionChange">
      <el-table-column type="selection" width="45" />
      <el-table-column prop="id" label="编号" width="70" />
      <el-table-column label="通知标题">
        <template #default="{ row }">
          <el-badge is-dot :hidden="row.is_read" style="margin-right: 8px" />
          {{ row.title }}
        </template>
      </el-table-column>
      <el-table-column label="类型" width="80">
        <template #default="{ row }">
          <el-tag :type="row.target_type === 'system' ? 'warning' : 'info'" size="small">
            {{ row.target_type === 'product' ? '商品' : row.target_type === 'user' ? '用户' : '系统' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="关联对象" width="100">
        <template #default="{ row }">
          <span v-if="row.target_id">{{ row.target_type === 'product' ? 'P#' : 'U#' }}{{ row.target_id }}</span>
          <span v-else style="color: #909399">-</span>
        </template>
      </el-table-column>
      <el-table-column label="欺诈占比" width="90">
        <template #default="{ row }">
          <span v-if="row.fraud_ratio != null" style="color: #F56C6C; font-weight: bold">{{ (row.fraud_ratio * 100).toFixed(1) }}%</span>
          <span v-else style="color: #909399">-</span>
        </template>
      </el-table-column>
      <el-table-column label="时间" width="150">
        <template #default="{ row }">{{ row.created_at?.replace('T', ' ').slice(0, 16) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="80">
        <template #default="{ row }">
          <el-button v-if="!row.is_read" type="primary" link size="small" @click="markRead(row)">已读</el-button>
          <span v-else style="color: #909399; font-size: 12px">已读</span>
        </template>
      </el-table-column>
    </el-table>

    <!-- 展开通知详情 -->
    <el-empty v-if="alerts.length === 0" description="暂无警示通知" />
  </el-card>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'

const alerts = ref([])
const selectedAlertIds = ref([])

async function loadAlerts() {
  const res = await api.getAlerts()
  alerts.value = res.data
}

async function markRead(row) {
  await api.markRead(row.id)
  row.is_read = true
}

function onAlertSelectionChange(rows) {
  selectedAlertIds.value = rows.map(r => r.id)
}

async function confirmDeleteAlerts() {
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selectedAlertIds.value.length} 条通知？`, '确认删除', { type: 'warning' })
    const res = await api.deleteAlerts(selectedAlertIds.value)
    ElMessage.success(res.data.msg)
    selectedAlertIds.value = []
    loadAlerts()
  } catch {}
}

onMounted(loadAlerts)
</script>
