<template>
  <el-dialog
    v-model="visible"
    title="导出视频"
    width="600px"
    :close-on-click-modal="false"
  >
    <div class="export-form">
      <!-- 导出类型选择 -->
      <div class="form-group">
        <label>导出类型:</label>
        <el-radio-group v-model="form.viewType">
          <el-radio label="single">单视角</el-radio>
          <el-radio label="multi">多视角合成</el-radio>
        </el-radio-group>
      </div>

      <!-- 视角选择 -->
      <div class="form-group">
        <label>选择视角:</label>
        <el-checkbox-group v-model="form.views">
          <el-checkbox label="front" :disabled="!hasVideo('front')">前方</el-checkbox>
          <el-checkbox label="back" :disabled="!hasVideo('back')">后方</el-checkbox>
          <el-checkbox label="left" :disabled="!hasVideo('left')">左侧</el-checkbox>
          <el-checkbox label="right" :disabled="!hasVideo('right')">右侧</el-checkbox>
        </el-checkbox-group>
        <div class="tip" v-if="form.viewType === 'single'">
          单视角模式只会导出第一个选中的视角
        </div>
      </div>

      <!-- 时间范围 -->
      <div class="form-group">
        <label>时间范围 (可选):</label>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-input
              v-model="form.startTime"
              placeholder="开始时间 (秒)"
              type="number"
              :min="0"
            >
              <template #prepend>开始</template>
            </el-input>
          </el-col>
          <el-col :span="12">
            <el-input
              v-model="form.duration"
              placeholder="持续时间 (秒)"
              type="number"
              :min="1"
            >
              <template #prepend>时长</template>
            </el-input>
          </el-col>
        </el-row>
      </div>

      <!-- 播放速度 -->
      <div class="form-group">
        <label>播放速度:</label>
        <el-select v-model="form.speed">
          <el-option label="0.25x" :value="0.25" />
          <el-option label="0.5x" :value="0.5" />
          <el-option label="1x (原速)" :value="1" />
          <el-option label="1.5x" :value="1.5" />
          <el-option label="2x" :value="2" />
        </el-select>
      </div>

      <!-- 导出进度 -->
      <div class="export-progress" v-if="exportTask">
        <el-alert
          :title="getStatusText()"
          :type="getStatusType()"
          show-icon
          :closable="false"
        />
        <el-progress
          v-if="exportTask.status === 'processing'"
          :percentage="exportTask.progress || 0"
          :status="progressStatus"
        />
        <div class="download-section" v-if="exportTask.status === 'completed'">
          <el-button type="success" @click="downloadExport" icon="Download">
            下载导出的视频
          </el-button>
        </div>
      </div>
    </div>

    <template #footer>
      <div class="dialog-footer">
        <el-button @click="close" :disabled="exportTask?.status === 'processing'">
          {{ exportTask?.status === 'completed' ? '完成' : '取消' }}
        </el-button>
        <el-button
          type="primary"
          @click="startExport"
          :loading="exportTask?.status === 'processing'"
          :disabled="!canExport()"
        >
          {{ exportTask?.status === 'processing' ? '导出中...' : '开始导出' }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, computed, watch } from 'vue'
import { exportApi } from '../services/api'
import type { Event } from '../services/api'

type CameraView = 'front' | 'back' | 'left' | 'right'

type ExportTaskStatusState = {
  task_id: string
  status: 'pending' | 'processing' | 'completed' | 'failed'
  progress?: number
  download_url?: string
  error?: string
}

type ExportStatusResponse = Partial<ExportTaskStatusState>

interface Props {
  modelValue: boolean
  event: Event | null
}

const props = defineProps<Props>()
const emit = defineEmits(['update:modelValue'])

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
})

const availableViews: CameraView[] = ['front', 'back', 'left', 'right']

// 表单数据
const form = reactive({
  viewType: 'multi' as 'single' | 'multi',
  views: [...availableViews] as CameraView[],
  startTime: '' as string,
  duration: '' as string,
  speed: 1
})

// 导出任务状态
const exportTask = ref<ExportTaskStatusState | null>(null)
let taskCheckInterval: ReturnType<typeof setInterval> | null = null

const progressStatus = computed(() =>
  exportTask.value?.status === 'failed' ? 'exception' : undefined
)

// 检查视频是否存在
const hasVideo = (view: CameraView) => {
  if (!props.event) return false
  const key = `${view}_video` as keyof Event
  return Boolean(props.event[key])
}

// 检查是否可以导出
const canExport = () => {
  return form.views.length > 0 && !!props.event
}

// 获取状态文本
const getStatusText = () => {
  if (!exportTask.value) return ''

  switch (exportTask.value.status) {
    case 'processing':
      return '正在导出视频，请稍候...'
    case 'completed':
      return '视频导出完成！'
    case 'failed':
      return `导出失败: ${exportTask.value.error}`
    default:
      return '未知状态'
  }
}

// 获取状态类型
const getStatusType = () => {
  if (!exportTask.value) return 'info'

  switch (exportTask.value.status) {
    case 'processing':
      return 'info'
    case 'completed':
      return 'success'
    case 'failed':
      return 'error'
    default:
      return 'info'
  }
}

// 开始导出
const startExport = async () => {
  if (!props.event) {
    return
  }

  try {
    const startTimeNumber = form.startTime !== '' ? Number(form.startTime) : undefined
    const durationNumber = form.duration !== '' ? Number(form.duration) : undefined

    const response = await exportApi.createExportTask({
      event_id: props.event.id,
      view_type: form.viewType,
      views: form.views,
      start_time: startTimeNumber,
      duration: durationNumber,
      speed: form.speed
    })

    exportTask.value = {
      task_id: response.task_id,
      status: 'processing',
      progress: 0
    }

    // 开始轮询任务状态
    startTaskPolling(response.task_id)

  } catch (error) {
    console.error('创建导出任务失败:', error)
    const message = error instanceof Error ? error.message : '未知错误'
    exportTask.value = {
      task_id: props.event?.id ? `event-${props.event.id}` : 'unknown',
      status: 'failed',
      error: message
    }
  }
}

// 轮询任务状态
const startTaskPolling = (taskId: string) => {
  if (taskCheckInterval) {
    clearInterval(taskCheckInterval)
  }

  taskCheckInterval = setInterval(async () => {
    try {
      const status = await exportApi.getExportStatus(taskId) as ExportStatusResponse

      exportTask.value = {
        task_id: taskId,
        status: (status.status || exportTask.value?.status || 'processing') as ExportTaskStatusState['status'],
        progress: status.progress ?? exportTask.value?.progress,
        download_url: status.download_url ?? exportTask.value?.download_url,
        error: status.error ?? exportTask.value?.error
      }

      if (exportTask.value.status === 'completed' || exportTask.value.status === 'failed') {
        if (taskCheckInterval) {
          clearInterval(taskCheckInterval)
        }
      }
    } catch (error) {
      console.error('获取任务状态失败:', error)
      if (taskCheckInterval) {
        clearInterval(taskCheckInterval)
        taskCheckInterval = null
      }
    }
  }, 2000)
}

// 下载导出的视频
const downloadExport = async () => {
  if (!exportTask.value?.task_id) return

  try {
    const response = await fetch(`/api/export/${exportTask.value.task_id}/download`)
    const blob = await response.blob()
    const url = window.URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  const fileName = props.event ? `event_${props.event.id}_export.mp4` : 'event_export.mp4'
  a.download = fileName
    document.body.appendChild(a)
    a.click()
    window.URL.revokeObjectURL(url)
    document.body.removeChild(a)
  } catch (error) {
    console.error('下载失败:', error)
  }
}

// 关闭对话框
const close = () => {
  if (taskCheckInterval) {
    clearInterval(taskCheckInterval)
    taskCheckInterval = null
  }
  exportTask.value = null
  visible.value = false
}

// 监听事件变化，重置表单
watch(() => props.event, (newEvent) => {
  if (newEvent) {
    // 自动选择所有可用的视角
    form.views = availableViews.filter(view => hasVideo(view))
  }
})
</script>

<style scoped>
.export-form {
  padding: 16px 0;
}

.form-group {
  margin-bottom: 24px;
}

.form-group label {
  display: block;
  margin-bottom: 8px;
  font-weight: 500;
  font-size: 14px;
}

.tip {
  margin-top: 8px;
  font-size: 12px;
  color: #666;
}

.export-progress {
  margin-top: 24px;
  padding: 16px;
  background: #f9f9f9;
  border-radius: 8px;
}

.download-section {
  margin-top: 16px;
  text-align: center;
}

.dialog-footer {
  text-align: right;
}
</style>