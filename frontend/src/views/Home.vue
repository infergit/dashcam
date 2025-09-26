<template>
  <div class="home">
    <div class="video-section">
      <div class="video-header">
        <div class="event-info" v-if="selectedEvent">
          <h3>{{ getEventTitle(selectedEvent) }}</h3>
          <span class="event-time">{{ formatDateTime(selectedEvent.timestamp) }}</span>
        </div>
        <div class="video-actions">
          <el-button
            type="primary"
            icon="Download"
            @click="showExportDialog = true"
            :disabled="!selectedEvent"
          >
            导出视频
          </el-button>
        </div>
      </div>
      <MultiViewPlayer :event="selectedEvent" />
    </div>
    <div class="control-section">
      <ScannerStatus @scan-completed="onScanCompleted" />
      <EventList ref="eventListRef" @select-event="onEventSelect" />
    </div>

    <!-- 导出对话框 -->
    <ExportDialog
      v-model="showExportDialog"
      :event="selectedEvent"
    />
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import MultiViewPlayer from '../components/MultiViewPlayer.vue'
import EventList from '../components/EventList.vue'
import ExportDialog from '../components/ExportDialog.vue'
import ScannerStatus from '../components/ScannerStatus.vue'
import type { Event } from '../services/api'

type EventListExpose = {
  loadEvents: () => void
}

const selectedEvent = ref<Event | null>(null)
const showExportDialog = ref(false)
const eventListRef = ref<EventListExpose | null>(null)

const onEventSelect = (event: Event) => {
  selectedEvent.value = event
}

const onScanCompleted = () => {
  // 扫描完成后刷新事件列表
  eventListRef.value?.loadEvents()
}

// 获取事件标题
const getEventTitle = (event: Event) => {
  const typeLabels: Record<string, string> = {
    collision: '碰撞事件',
    emergency_brake: '紧急制动',
    manual: '手动保存',
    sentry: '哨兵模式'
  }
  return typeLabels[event.event_type] || event.event_type
}

// 格式化日期时间
const formatDateTime = (timestamp?: string) => {
  if (!timestamp) return '-'
  return new Date(timestamp).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  })
}
</script>

<style scoped>
.home {
  display: flex;
  height: 100%;
}

.video-section {
  flex: 2;
  padding: 16px;
  display: flex;
  flex-direction: column;
}

.video-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  padding-bottom: 16px;
  border-bottom: 1px solid #e0e0e0;
}

.event-info h3 {
  margin: 0 0 4px 0;
  font-size: 18px;
}

.event-time {
  font-size: 14px;
  color: #666;
  font-family: monospace;
}

.video-actions {
  flex-shrink: 0;
}

.control-section {
  flex: 1;
  border-left: 1px solid #e0e0e0;
  padding: 16px;
}
</style>