<template>
  <div>
    <el-tabs v-model="activeTab">

      <!-- Tab 1: 评论数据 -->
      <el-tab-pane label="评论数据" name="reviews">
        <el-form :inline="true" style="margin-bottom: 15px">
          <el-form-item label="商品ID">
            <el-input v-model="filters.product_id" placeholder="商品ID" clearable style="width: 120px" />
          </el-form-item>
          <el-form-item label="用户ID">
            <el-input v-model="filters.reviewer_id" placeholder="用户ID" clearable style="width: 120px" />
          </el-form-item>
          <el-form-item label="检测结果">
            <el-select v-model="filters.label" placeholder="全部" clearable style="width: 100px">
              <el-option label="正常" :value="0" /><el-option label="欺诈" :value="1" />
            </el-select>
          </el-form-item>
          <el-form-item label="关键词">
            <el-input v-model="filters.keyword" placeholder="搜索评论" clearable style="width: 150px" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="loadReviews">搜索</el-button>
          </el-form-item>
        </el-form>

        <div style="margin-bottom: 10px">
          <el-button type="danger" :disabled="selectedReviewIds.length === 0" @click="confirmDeleteReviews">
            删除选中 ({{ selectedReviewIds.length }})
          </el-button>
        </div>

        <el-table :data="reviews" border stripe @row-click="showDetail"
                  @selection-change="onReviewSelectionChange" style="cursor: pointer">
          <el-table-column type="selection" width="45" />
          <el-table-column prop="id" label="ID" width="80" />
          <el-table-column label="用户" width="80">
            <template #default="{ row }">U#{{ row.reviewer_id }}</template>
          </el-table-column>
          <el-table-column label="商品" width="80">
            <template #default="{ row }">P#{{ row.product_id }}</template>
          </el-table-column>
          <el-table-column prop="rating" label="评分" width="70" />
          <el-table-column label="检测结果" width="90">
            <template #default="{ row }">
              <el-tag :type="row.label === 1 ? 'danger' : 'success'" size="small">
                {{ row.label === 1 ? '欺诈' : '正常' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="review_date" label="日期" width="110" />
          <el-table-column prop="review_text" label="评论内容" show-overflow-tooltip />
        </el-table>

        <el-pagination v-model:current-page="page" :page-size="20" :total="total"
          layout="total, prev, pager, next" @current-change="loadReviews"
          style="margin-top: 15px; justify-content: center" />
      </el-tab-pane>

      <!-- Tab 2: 导入数据 -->
      <el-tab-pane label="导入数据" name="import">
        <el-row :gutter="20">
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span style="font-weight: bold">CSV文件上传</span></template>
              <p style="color: #909399; font-size: 13px; margin-bottom: 15px">
                CSV格式：<code>reviewer_id,product_id,rating,review_text,review_date</code>
              </p>
              <el-upload :auto-upload="false" :on-change="handleFileChange" accept=".csv" :limit="1">
                <el-button type="primary" plain>选择CSV文件</el-button>
              </el-upload>
              <el-button type="primary" @click="uploadFile" :loading="uploading"
                         :disabled="!selectedFile" style="margin-top: 15px">开始导入</el-button>
              <div v-if="uploadResult" style="margin-top: 15px">
                <el-alert :title="uploadResult.msg" type="success" show-icon :closable="false" />
              </div>
            </el-card>
          </el-col>
          <el-col :span="12">
            <el-card shadow="hover">
              <template #header><span style="font-weight: bold">模拟实时数据流</span></template>
              <p style="color: #909399; font-size: 13px; margin-bottom: 15px">每2秒自动导入一条评论并实时检测</p>
              <div style="display: flex; gap: 10px; margin-bottom: 15px">
                <el-button type="success" @click="startSimulation" :disabled="simulating">开始模拟</el-button>
                <el-button type="danger" @click="stopSimulation" :disabled="!simulating">停止</el-button>
                <el-button @click="resetSimulation" :disabled="simulating">重置</el-button>
              </div>
              <div style="background: #f5f7fa; border-radius: 8px; padding: 15px; margin-bottom: 15px">
                <div style="display: flex; justify-content: space-between; margin-bottom: 8px">
                  <span style="color: #606266">已导入</span>
                  <span style="font-size: 22px; font-weight: bold; color: #409EFF">{{ simCount }}</span>
                </div>
                <div style="display: flex; justify-content: space-between; margin-bottom: 8px">
                  <span style="color: #606266">欺诈</span>
                  <span style="font-size: 22px; font-weight: bold; color: #F56C6C">{{ simFraud }}</span>
                </div>
                <div style="display: flex; justify-content: space-between">
                  <span style="color: #606266">系统总评论</span>
                  <span style="font-size: 22px; font-weight: bold; color: #303133">{{ simTotalReviews }}</span>
                </div>
              </div>
              <div v-if="simRecent.length > 0" style="max-height: 200px; overflow-y: auto">
                <div v-for="(item, idx) in simRecent" :key="idx"
                     style="padding: 6px 10px; margin-bottom: 4px; background: #fff; border-radius: 4px; font-size: 13px; border-left: 3px solid"
                     :style="{ borderColor: item.label === 1 ? '#F56C6C' : '#67C23A' }">
                  U#{{ item.reviewer_id }} → P#{{ item.product_id }}
                  <el-tag :type="item.label === 1 ? 'danger' : 'success'" size="small" style="margin-left: 8px">
                    {{ item.label === 1 ? '欺诈' : '正常' }}
                  </el-tag>
                  <span style="color: #C0C4CC; margin-left: 8px">★{{ item.rating }}</span>
                </div>
              </div>
            </el-card>
          </el-col>
        </el-row>
      </el-tab-pane>

      <!-- Tab 3: 全量检测 -->
      <el-tab-pane label="全量检测" name="offline">
        <el-card style="max-width: 650px">
          <template #header><span style="font-weight: bold">离线全量检测</span></template>
          <el-alert title="全量检测将对所有数据（原始+新增）重新构建图结构并运行完整模型推理" type="warning" :closable="false" show-icon style="margin-bottom: 20px" />

          <div v-if="newSinceOffline > 0" style="margin-bottom: 15px">
            <el-tag type="info" size="large">距上次离线检测已新增 {{ newSinceOffline }} 条评论</el-tag>
          </div>

          <el-button type="primary" @click="confirmOffline" :loading="offlineRunning" size="large">
            {{ offlineRunning ? '检测中，请耐心等待...' : '开始全量检测' }}
          </el-button>

          <div v-if="offlineResult" style="margin-top: 20px">
            <el-descriptions :column="2" border>
              <el-descriptions-item label="评论总数">{{ offlineResult.total }}</el-descriptions-item>
              <el-descriptions-item label="欺诈评论">{{ offlineResult.fraud }}</el-descriptions-item>
              <el-descriptions-item label="欺诈占比">{{ (offlineResult.fraud_ratio * 100).toFixed(1) }}%</el-descriptions-item>
              <el-descriptions-item label="新增警报">{{ offlineResult.alert_count }} 条</el-descriptions-item>
              <el-descriptions-item label="检测方式" :span="2">
                <el-tag :type="offlineResult.used_model ? 'success' : 'warning'" size="small">
                  {{ offlineResult.used_model ? '模型推理' : '真实标签+启发式规则' }}
                </el-tag>
              </el-descriptions-item>
            </el-descriptions>
          </div>

          <div style="margin-top: 30px">
            <h4 style="margin-bottom: 10px">历史检测记录</h4>
            <el-table :data="tasks" border size="small">
              <el-table-column prop="task_name" label="任务" />
              <el-table-column prop="total_reviews" label="总数" width="70" />
              <el-table-column prop="fraud_count" label="欺诈" width="70" />
              <el-table-column label="时间" width="160">
                <template #default="{ row }">{{ row.created_at?.replace('T', ' ').slice(0, 16) }}</template>
              </el-table-column>
            </el-table>
          </div>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <!-- 评论详情弹窗 -->
    <el-dialog v-model="dialogVisible" title="评论详情" width="600px">
      <div v-if="currentReview">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="评论ID">{{ currentReview.id }}</el-descriptions-item>
          <el-descriptions-item label="检测结果">
            <el-tag :type="currentReview.label === 1 ? 'danger' : 'success'">{{ currentReview.label === 1 ? '欺诈' : '正常' }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="用户">U#{{ currentReview.reviewer_id }}</el-descriptions-item>
          <el-descriptions-item label="商品">P#{{ currentReview.product_id }}</el-descriptions-item>
          <el-descriptions-item label="评分">{{ currentReview.rating }}</el-descriptions-item>
          <el-descriptions-item label="日期">{{ currentReview.review_date }}</el-descriptions-item>
          <el-descriptions-item label="评论内容" :span="2">{{ currentReview.review_text || '无' }}</el-descriptions-item>
        </el-descriptions>
        <div v-if="currentReview.user_other_reviews?.length" style="margin-top: 20px">
          <h4>该用户的其他评论</h4>
          <el-table :data="currentReview.user_other_reviews" border size="small" style="margin-top: 8px">
            <el-table-column prop="id" label="ID" width="70" />
            <el-table-column label="商品" width="80"><template #default="{ row }">P#{{ row.product_id }}</template></el-table-column>
            <el-table-column prop="rating" label="评分" width="60" />
            <el-table-column label="结果" width="70">
              <template #default="{ row }">
                <el-tag :type="row.label === 1 ? 'danger' : 'success'" size="small">{{ row.label === 1 ? '欺诈' : '正常' }}</el-tag>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../api'

const activeTab = ref('reviews')

// ===== Tab1 评论列表 =====
const reviews = ref([])
const page = ref(1)
const total = ref(0)
const filters = ref({ product_id: '', reviewer_id: '', label: null, keyword: '' })
const dialogVisible = ref(false)
const currentReview = ref(null)
const selectedReviewIds = ref([])

async function loadReviews() {
  const params = { page: page.value, per_page: 20 }
  if (filters.value.product_id) params.product_id = filters.value.product_id
  if (filters.value.reviewer_id) params.reviewer_id = filters.value.reviewer_id
  if (filters.value.label !== null && filters.value.label !== '') params.label = filters.value.label
  if (filters.value.keyword) params.keyword = filters.value.keyword
  const res = await api.getReviews(params)
  reviews.value = res.data.items
  total.value = res.data.total
}

async function showDetail(row) {
  const res = await api.getReview(row.id)
  currentReview.value = res.data
  dialogVisible.value = true
}

function onReviewSelectionChange(rows) {
  selectedReviewIds.value = rows.map(r => r.id)
}

async function confirmDeleteReviews() {
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selectedReviewIds.value.length} 条评论？删除后不可恢复。`, '确认删除', { type: 'warning' })
    const res = await api.deleteReviews(selectedReviewIds.value)
    ElMessage.success(res.data.msg)
    selectedReviewIds.value = []
    loadReviews()
  } catch {}
}

// ===== Tab2 CSV上传 =====
const selectedFile = ref(null)
const uploading = ref(false)
const uploadResult = ref(null)

function handleFileChange(file) { selectedFile.value = file.raw }

async function uploadFile() {
  if (!selectedFile.value) return
  uploading.value = true
  try {
    const res = await api.uploadCsv(selectedFile.value)
    uploadResult.value = res.data
    ElMessage.success(res.data.msg)
    loadReviews()
    loadDetectionStats()
  } catch (e) {
    ElMessage.error('导入失败: ' + (e.response?.data?.msg || e.message))
  } finally { uploading.value = false }
}

// ===== Tab2 模拟 =====
const simulating = ref(false)
const simCount = ref(0)
const simFraud = ref(0)
const simTotalReviews = ref(0)
const simRecent = ref([])
let simTimer = null

function startSimulation() {
  simulating.value = true
  simTimer = setInterval(async () => {
    try {
      const res = await api.simulateNext()
      simCount.value++
      simFraud.value += res.data.fraud
      simTotalReviews.value = res.data.total_reviews
      simRecent.value.unshift(res.data.review)
      if (simRecent.value.length > 20) simRecent.value.pop()
    } catch { stopSimulation(); ElMessage.error('模拟出错') }
  }, 2000)
}

function stopSimulation() {
  simulating.value = false
  if (simTimer) { clearInterval(simTimer); simTimer = null }
  loadReviews()
  loadDetectionStats()
}

async function resetSimulation() {
  await api.simulateReset()
  simCount.value = 0; simFraud.value = 0; simRecent.value = []
  ElMessage.success('模拟已重置')
}

// ===== Tab3 离线检测 =====
const offlineRunning = ref(false)
const offlineResult = ref(null)
const tasks = ref([])
const newSinceOffline = ref(0)

async function confirmOffline() {
  try {
    await ElMessageBox.confirm(
      '全量检测将对所有数据重新构建图结构并运行模型推理，过程可能需要数分钟，期间请勿关闭页面。是否继续？',
      '确认全量检测', { type: 'warning', confirmButtonText: '开始检测', cancelButtonText: '取消' }
    )
    runOffline()
  } catch {}
}

async function runOffline() {
  offlineRunning.value = true
  try {
    const res = await api.runOffline({})
    offlineResult.value = res.data
    ElMessage.success(res.data.msg)
    newSinceOffline.value = 0
    loadReviews()
    loadTasks()
  } catch (e) {
    ElMessage.error('检测失败: ' + (e.response?.data?.msg || e.message))
  } finally { offlineRunning.value = false }
}

async function loadTasks() {
  const res = await api.getTasks()
  tasks.value = res.data
}

async function loadDetectionStats() {
  try {
    const res = await api.getDetectionStats()
    simTotalReviews.value = res.data.total_reviews
    newSinceOffline.value = res.data.new_since_offline
  } catch {}
}

onMounted(() => { loadReviews(); loadTasks(); loadDetectionStats() })
onUnmounted(() => { if (simTimer) clearInterval(simTimer) })
</script>
