<template>
  <div>
    <!-- 统计卡片 -->
    <el-row :gutter="20" style="margin-bottom: 20px">
      <el-col :span="6" v-for="card in statCards" :key="card.title">
        <el-card shadow="hover">
          <div style="display: flex; justify-content: space-between; align-items: center">
            <div>
              <div style="color: #909399; font-size: 13px">{{ card.title }}</div>
              <div style="font-size: 28px; font-weight: bold; margin-top: 8px; color: #303133">{{ card.value }}</div>
            </div>
            <el-icon :size="40" :style="{ color: card.color }"><component :is="card.icon" /></el-icon>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表行 -->
    <el-row :gutter="20" style="margin-bottom: 20px">
      <el-col :span="14">
        <el-card shadow="hover">
          <template #header><span style="font-weight: bold">商品欺诈评论占比（Top 20）</span></template>
          <div ref="fraudChartRef" style="height: 350px"></div>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card shadow="hover">
          <template #header><span style="font-weight: bold">用户风险等级分布</span></template>
          <div ref="riskChartRef" style="height: 350px"></div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 趋势图 -->
    <el-card shadow="hover">
      <template #header><span style="font-weight: bold">欺诈评论月度趋势</span></template>
      <div ref="trendChartRef" style="height: 300px"></div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted, markRaw } from 'vue'
import * as echarts from 'echarts'
import { ChatDotSquare, UserFilled, ShoppingBag, WarningFilled } from '@element-plus/icons-vue'
import api from '../api'

const statCards = ref([
  { title: '评论总数', value: '-', icon: markRaw(ChatDotSquare), color: '#409EFF' },
  { title: '用户总数', value: '-', icon: markRaw(UserFilled), color: '#67C23A' },
  { title: '商品总数', value: '-', icon: markRaw(ShoppingBag), color: '#E6A23C' },
  { title: '欺诈评论数', value: '-', icon: markRaw(WarningFilled), color: '#F56C6C' },
])

const fraudChartRef = ref(null)
const riskChartRef = ref(null)
const trendChartRef = ref(null)

onMounted(async () => {
  // 统计卡片
  const statsRes = await api.getStats()
  const s = statsRes.data
  statCards.value[0].value = s.total_reviews.toLocaleString()
  statCards.value[1].value = s.total_reviewers.toLocaleString()
  statCards.value[2].value = s.total_products.toLocaleString()
  statCards.value[3].value = s.fraud_reviews.toLocaleString()

  // 商品欺诈占比柱状图
  const fraudRes = await api.getFraudByProduct()
  const fraudData = fraudRes.data
  const fraudChart = echarts.init(fraudChartRef.value)
  fraudChart.setOption({
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { data: ['正常评论', '欺诈评论'] },
    grid: { left: 50, right: 20, bottom: 40, top: 40 },
    xAxis: {
      type: 'category',
      data: fraudData.map(d => '商品#' + d.product_id),
      axisLabel: { rotate: 45, fontSize: 10 }
    },
    yAxis: { type: 'value' },
    series: [
      { name: '正常评论', type: 'bar', stack: 'total', data: fraudData.map(d => d.normal), itemStyle: { color: '#91cc75' } },
      { name: '欺诈评论', type: 'bar', stack: 'total', data: fraudData.map(d => d.fraud), itemStyle: { color: '#ee6666' } },
    ]
  })

  // 风险等级饼图
  const riskRes = await api.getRiskDistribution()
  const riskChart = echarts.init(riskChartRef.value)
  const colorMap = { low: '#91cc75', medium: '#fac858', high: '#ee6666' }
  const nameMap = { low: '低风险', medium: '中风险', high: '高风险' }
  riskChart.setOption({
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { bottom: 10 },
    series: [{
      type: 'pie',
      radius: ['40%', '65%'],
      label: { show: true, formatter: '{b}\n{d}%' },
      data: riskRes.data.map(d => ({
        name: nameMap[d.level] || d.level,
        value: d.count,
        itemStyle: { color: colorMap[d.level] || '#5470c6' }
      }))
    }]
  })

  // 月度趋势折线图
  const trendRes = await api.getFraudTrend()
  const trendData = trendRes.data
  const trendChart = echarts.init(trendChartRef.value)
  trendChart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['评论总数', '欺诈评论'] },
    grid: { left: 60, right: 20, bottom: 30, top: 40 },
    xAxis: { type: 'category', data: trendData.map(d => d.month) },
    yAxis: { type: 'value' },
    series: [
      { name: '评论总数', type: 'line', data: trendData.map(d => d.total), smooth: true, itemStyle: { color: '#5470c6' } },
      { name: '欺诈评论', type: 'line', data: trendData.map(d => d.fraud), smooth: true, itemStyle: { color: '#ee6666' }, areaStyle: { opacity: 0.15 } },
    ]
  })

  // 窗口缩放自适应
  window.addEventListener('resize', () => {
    fraudChart.resize()
    riskChart.resize()
    trendChart.resize()
  })
})
</script>
