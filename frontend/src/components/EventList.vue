<template>
  <div class="event-list">
    <div class="filters">
      <h3>事件筛选</h3>

      <!-- 事件类型筛选 -->
      <div class="filter-group">
        <label>事件类型:</label>
        <el-select v-model="filters.eventType" @change="loadEvents" clearable placeholder="全部">
          <el-option
            v-for="type in eventTypes"
            :key="type"
            :label="getEventTypeLabel(type)"
            :value="type"
          />
        </el-select>
      </div>

      <!-- 日期筛选 -->
      <div class="filter-group">
        <label>日期范围:</label>
        <el-date-picker
          v-model="filters.dateRange"
          type="datetimerange"
          @change="loadEvents"
          format="YYYY-MM-DD HH:mm"
          value-format="YYYY-MM-DD HH:mm:ss"
          range-separator="至"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
        />
      </div>
    </div>

    <!-- 事件列表 -->
    <div class="events">
      <h3>事件列表 ({{ events.length }})</h3>
      <div class="event-items" v-loading="loading">
        <div
          v-for="event in events"
          :key="event.id"
          :class="['event-item', { active: selectedEvent?.id === event.id }]"
          @click="selectEvent(event)"
        >
          <div class="event-header">
            <span class="event-type" :class="`type-${event.event_type}`">
              {{ getEventTypeLabel(event.event_type) }}
            </span>
            <span class="event-time">
              {{ formatDateTime(event.timestamp) }}
            </span>
          </div>

          <div class="event-details" v-if="event.address">
            <el-icon><LocationInformation /></el-icon>
            <span class="address">{{ event.address }}</span>
          </div>

          <div class="event-videos">
            <span class="video-count">
              视频: {{ getVideoCount(event) }}个视角
            </span>
            <span class="duration">{{ event.duration }}s</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { LocationInformation } from '@element-plus/icons-vue'
import { eventApi } from '../services/api'
import type { Event } from '../services/api'

const emit = defineEmits(['select-event'])

// 状态管理
const loading = ref(false)
const events = ref<Event[]>([])
const eventTypes = ref<string[]>([])
const selectedEvent = ref<Event | null>(null)

// 筛选条件
const filters = reactive({
  eventType: null as string | null,
  dateRange: [] as string[]
})

// 事件类型标签映射
const eventTypeLabels: Record<string, string> = {
  collision: '碰撞事件',
  emergency_brake: '紧急制动',
  manual: '手动保存',
  sentry: '哨兵模式'
}

// 获取事件类型标签
const getEventTypeLabel = (type: string) => {
  return eventTypeLabels[type] || type
}

// 格式化日期时间
const formatDateTime = (timestamp: string) => {
  return new Date(timestamp).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  })
}

// 计算视频数量
const getVideoCount = (event: Event) => {
  let count = 0
  if (event.front_video) count++
  if (event.back_video) count++
  if (event.left_video) count++
  if (event.right_video) count++
  return count
}

// 选择事件
const selectEvent = (event: Event) => {
  selectedEvent.value = event
  emit('select-event', event)
}

// 加载事件列表
const loadEvents = async () => {
  loading.value = true
  try {
    const params: Record<string, string> = {}
    if (filters.eventType) {
      params.event_type = filters.eventType
    }
    if (filters.dateRange && filters.dateRange.length === 2) {
      params.start_date = filters.dateRange[0]
      params.end_date = filters.dateRange[1]
    }

    events.value = await eventApi.getEvents(params)
  } catch (error) {
    console.error('加载事件失败:', error)
  } finally {
    loading.value = false
  }
}

// 加载事件类型
const loadEventTypes = async () => {
  try {
    eventTypes.value = await eventApi.getEventTypes()
  } catch (error) {
    console.error('加载事件类型失败:', error)
  }
}

onMounted(() => {
  loadEvents()
  loadEventTypes()
})

// 暴露方法给父组件
defineExpose({
  loadEvents
})
</script>

<style scoped>
.event-list {
  height: 100%;
  display: flex;
  flex-direction: column;
}

.filters {
  padding: 16px;
  border-bottom: 1px solid #e0e0e0;
  margin-bottom: 16px;
}

.filters h3 {
  margin: 0 0 16px 0;
  font-size: 16px;
}

.filter-group {
  margin-bottom: 16px;
}

.filter-group label {
  display: block;
  margin-bottom: 8px;
  font-weight: 500;
  font-size: 14px;
}

.events {
  flex: 1;
  padding: 0 16px;
  overflow-y: auto;
}

.events h3 {
  margin: 0 0 16px 0;
  font-size: 16px;
}

.event-items {
  max-height: calc(100vh - 400px);
  overflow-y: auto;
}

.event-item {
  padding: 12px;
  border: 1px solid #e0e0e0;
  border-radius: 8px;
  margin-bottom: 8px;
  cursor: pointer;
  transition: all 0.2s;
}

.event-item:hover {
  border-color: #409eff;
  box-shadow: 0 2px 8px rgba(64, 158, 255, 0.1);
}

.event-item.active {
  border-color: #409eff;
  background-color: #f0f8ff;
}

.event-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.event-type {
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 12px;
  font-weight: 500;
}

.type-collision {
  background-color: #fee;
  color: #d32f2f;
}

.type-emergency_brake {
  background-color: #fff8e1;
  color: #f57c00;
}

.type-manual {
  background-color: #e8f5e8;
  color: #388e3c;
}

.type-sentry {
  background-color: #e3f2fd;
  color: #1976d2;
}

.event-time {
  font-size: 12px;
  color: #666;
  font-family: monospace;
}

.event-details {
  display: flex;
  align-items: center;
  margin-bottom: 8px;
  font-size: 12px;
  color: #666;
}

.event-details .el-icon {
  margin-right: 4px;
}

.address {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.event-videos {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: #999;
}
</style>