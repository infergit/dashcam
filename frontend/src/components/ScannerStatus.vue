<template>
  <div class="scanner-status">
    <!-- USB监控状态 -->
    <el-card class="status-card" :class="{ active: scannerStatus.is_monitoring }">
      <div class="status-header">
        <div class="status-indicator">
          <el-icon class="status-icon" :color="getStatusColor()">
            <component :is="getStatusIcon()" />
          </el-icon>
          <span class="status-text">{{ getStatusText() }}</span>
        </div>
        <div class="actions">
          <el-button
            v-if="!scannerStatus.is_monitoring"
            @click="startMonitoring"
            type="primary"
            size="small"
            :loading="loading"
          >
            启动监控
          </el-button>
          <el-button
            v-else
            @click="stopMonitoring"
            type="danger"
            size="small"
            :loading="loading"
          >
            停止监控
          </el-button>
          <el-button
            @click="manualScan"
            type="success"
            size="small"
            :loading="scannerStatus.scan_in_progress"
            :disabled="scannerStatus.scan_in_progress"
          >
            手动扫描
          </el-button>
        </div>
      </div>

      <!-- 扫描进度 -->
      <div class="scan-progress" v-if="scannerStatus.scan_in_progress">
        <el-progress :percentage="scanProgress" :status="progressStatus" />
        <p class="progress-text">正在扫描特斯拉行车记录仪文件...</p>
      </div>

      <!-- 最后扫描结果 -->
      <div class="last-scan" v-if="scannerStatus.last_scan_result && !scannerStatus.scan_in_progress">
        <el-divider content-position="left">最后扫描结果</el-divider>
        <div class="scan-summary">
          <el-row :gutter="16">
            <el-col :span="6">
              <el-statistic title="发现事件" :value="getLastScanStats().total_events" />
            </el-col>
            <el-col :span="6">
              <el-statistic title="已导入" :value="getLastScanStats().imported_events" />
            </el-col>
            <el-col :span="6">
              <el-statistic title="已跳过" :value="getLastScanStats().skipped_events" />
            </el-col>
            <el-col :span="6">
              <el-statistic title="错误" :value="getLastScanStats().errors" />
            </el-col>
          </el-row>
          <p class="scan-time">
            扫描时间: {{ formatScanTime(scannerStatus.last_scan_result.timestamp) }}
          </p>
        </div>
      </div>
    </el-card>

    <!-- 连接的设备 -->
    <el-card class="devices-card" v-if="connectedDevices.length > 0">
      <template #header>
        <div class="card-header">
          <span>已连接设备 ({{ teslaDeviceCount }}/{{ connectedDevices.length }})</span>
          <el-button @click="refreshDevices" type="text" size="small" :loading="loadingDevices">
            刷新
          </el-button>
        </div>
      </template>

      <div class="devices-list">
        <div
          v-for="device in connectedDevices"
          :key="device.mount_point"
          :class="['device-item', { 'tesla-device': device.is_tesla_dashcam }]"
        >
          <el-row align="middle">
            <el-col :span="16">
              <div class="device-info">
                <div class="device-name">
                  <el-icon v-if="device.is_tesla_dashcam" color="#67c23a">
                    <VideoCamera />
                  </el-icon>
                  <el-icon v-else color="#909399">
                    <Folder />
                  </el-icon>
                  <span>{{ device.name }}</span>
                  <el-tag v-if="device.is_tesla_dashcam" type="success" size="small">
                    特斯拉
                  </el-tag>
                </div>
                <div class="device-path">{{ device.mount_point }}</div>
                <div class="device-size">{{ device.size }}</div>
              </div>
            </el-col>
            <el-col :span="8" class="text-right">
              <el-button
                v-if="device.is_tesla_dashcam"
                @click="scanDevice(device)"
                type="primary"
                size="small"
                :loading="scannerStatus.scan_in_progress"
              >
                扫描此设备
              </el-button>
            </el-col>
          </el-row>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted } from 'vue'
import { VideoCamera, Folder, Loading } from '@element-plus/icons-vue'
import { scannerApi } from '../services/api'

interface ScanResultSummary {
  total_events?: number
  imported_events?: number
  skipped_events?: number
  errors?: unknown[] | number
}

interface LastScanResult {
  timestamp: string
  result?: ScanResultSummary
}

interface ScannerStatusState {
  is_monitoring: boolean
  scan_in_progress: boolean
  last_scan_result: LastScanResult | null
}

interface ConnectedDevice extends Record<string, unknown> {
  mount_point: string
  is_tesla_dashcam: boolean
  name: string
  size: string
}

const emit = defineEmits<{ 'scan-completed': [] }>()

// 状态数据
const scannerStatus = reactive<ScannerStatusState>({
  is_monitoring: false,
  scan_in_progress: false,
  last_scan_result: null
})

const connectedDevices = ref<ConnectedDevice[]>([])
const loading = ref(false)
const loadingDevices = ref(false)
const scanProgress = ref(0)
const progressStatus = ref<'active' | 'success' | 'exception'>('active')

// 计算属性
const teslaDeviceCount = computed(() =>
  connectedDevices.value.filter(device => device.is_tesla_dashcam).length
)

// 获取状态颜色
const getStatusColor = () => {
  if (scannerStatus.scan_in_progress) return '#409eff'
  return scannerStatus.is_monitoring ? '#67c23a' : '#909399'
}

// 获取状态图标
const getStatusIcon = () => {
  if (scannerStatus.scan_in_progress) return Loading
  return scannerStatus.is_monitoring ? VideoCamera : Folder
}

// 获取状态文本
const getStatusText = () => {
  if (scannerStatus.scan_in_progress) return '正在扫描中...'
  return scannerStatus.is_monitoring ? 'USB监控已启动' : 'USB监控已停止'
}

// 获取最后扫描统计
const getLastScanStats = () => {
  const result = scannerStatus.last_scan_result?.result ?? {}
  const errors = Array.isArray(result.errors)
    ? result.errors.length
    : typeof result.errors === 'number'
      ? result.errors
      : 0

  return {
    total_events: result.total_events ?? 0,
    imported_events: result.imported_events ?? 0,
    skipped_events: result.skipped_events ?? 0,
    errors
  }
}

// 格式化扫描时间
const formatScanTime = (timestamp?: string) => {
  if (!timestamp) return '-'
  return new Date(timestamp).toLocaleString('zh-CN')
}

// 启动监控
const startMonitoring = async () => {
  loading.value = true
  try {
    await scannerApi.startMonitoring()
    await updateStatus()
  } catch (error) {
    console.error('启动监控失败:', error)
  } finally {
    loading.value = false
  }
}

// 停止监控
const stopMonitoring = async () => {
  loading.value = true
  try {
    await scannerApi.stopMonitoring()
    await updateStatus()
  } catch (error) {
    console.error('停止监控失败:', error)
  } finally {
    loading.value = false
  }
}

// 手动扫描
const manualScan = async () => {
  try {
    await scannerApi.manualScan()
    startProgressMonitoring()
  } catch (error) {
    console.error('启动扫描失败:', error)
  }
}

// 扫描指定设备
const scanDevice = async (device: ConnectedDevice) => {
  try {
    await scannerApi.manualScan(device.mount_point)
    startProgressMonitoring()
  } catch (error) {
    console.error('扫描设备失败:', error)
  }
}

// 刷新设备列表
const refreshDevices = async () => {
  loadingDevices.value = true
  try {
    const response = await scannerApi.getConnectedDevices() as { devices?: ConnectedDevice[] }
    connectedDevices.value = response.devices ?? []
  } catch (error) {
    console.error('获取设备列表失败:', error)
    connectedDevices.value = []
  } finally {
    loadingDevices.value = false
  }
}

// 更新状态
const updateStatus = async () => {
  try {
    const status = await scannerApi.getStatus() as Partial<ScannerStatusState>
    Object.assign(scannerStatus, {
      is_monitoring: status.is_monitoring ?? false,
      scan_in_progress: status.scan_in_progress ?? false,
      last_scan_result: status.last_scan_result ?? null
    })
  } catch (error) {
    console.error('获取状态失败:', error)
  }
}

let progressInterval: ReturnType<typeof setInterval> | null = null

// 开始进度监控
const startProgressMonitoring = () => {
  scanProgress.value = 0
  progressStatus.value = 'active'

  if (progressInterval) {
    clearInterval(progressInterval)
  }

  progressInterval = setInterval(async () => {
    await updateStatus()

    if (!scannerStatus.scan_in_progress) {
      if (progressInterval) {
        clearInterval(progressInterval)
        progressInterval = null
      }
      scanProgress.value = 100
      progressStatus.value = 'success'

      // 扫描完成后刷新事件列表
      emit('scan-completed')
    } else {
      // 模拟进度增长
      scanProgress.value = Math.min(scanProgress.value + 5, 90)
    }
  }, 1000)
}

// 定期更新状态
let statusInterval: ReturnType<typeof setInterval> | null = null

onMounted(async () => {
  await updateStatus()
  await refreshDevices()

  // 每5秒更新一次状态
  statusInterval = setInterval(updateStatus, 5000)
})

onUnmounted(() => {
  if (statusInterval) {
    clearInterval(statusInterval)
    statusInterval = null
  }
  if (progressInterval) {
    clearInterval(progressInterval)
    progressInterval = null
  }
})
</script>

<style scoped>
.scanner-status {
  margin-bottom: 24px;
}

.status-card {
  margin-bottom: 16px;
}

.status-card.active {
  border-color: #67c23a;
}

.status-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.status-indicator {
  display: flex;
  align-items: center;
  gap: 8px;
}

.status-icon {
  font-size: 18px;
}

.status-text {
  font-weight: 500;
  font-size: 16px;
}

.actions {
  display: flex;
  gap: 8px;
}

.scan-progress {
  margin-top: 16px;
}

.progress-text {
  margin: 8px 0 0 0;
  font-size: 14px;
  color: #666;
}

.last-scan {
  margin-top: 16px;
}

.scan-summary {
  background: #f9f9f9;
  padding: 16px;
  border-radius: 8px;
}

.scan-time {
  margin: 16px 0 0 0;
  font-size: 12px;
  color: #999;
}

.devices-card {
  margin-top: 16px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.devices-list {
  max-height: 300px;
  overflow-y: auto;
}

.device-item {
  padding: 12px;
  border: 1px solid #e0e0e0;
  border-radius: 8px;
  margin-bottom: 8px;
}

.device-item.tesla-device {
  border-color: #67c23a;
  background-color: #f0f9f0;
}

.device-info {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.device-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 500;
}

.device-path {
  font-size: 12px;
  color: #666;
}

.device-size {
  font-size: 12px;
  color: #999;
}

.text-right {
  text-align: right;
}
</style>