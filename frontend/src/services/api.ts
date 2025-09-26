import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 10000
})

export interface Event {
  id: number
  timestamp: string
  event_type: string
  location_lat?: number
  location_lng?: number
  address?: string
  front_video?: string
  back_video?: string
  left_video?: string
  right_video?: string
  duration: number
  total_duration?: number
  segment_count?: number
  metadata?: string
}

export interface VideoFile {
  filename: string
  file_path: string
  file_size?: number
  camera_position: string
  camera_type: string
}

export interface VideoSegment {
  id: number
  segment_timestamp: string
  segment_datetime: string
  duration: number
  sequence_order: number
  video_files: Record<string, VideoFile>
}

export interface EventDetail extends Event {
  segments: VideoSegment[]
}

export const eventApi = {
  // 获取事件列表
  async getEvents(params: any = {}): Promise<Event[]> {
    const response = await api.get('/events', { params })
    return response.data
  },

  // 获取单个事件
  async getEvent(id: number): Promise<EventDetail> {
    const response = await api.get(`/events/${id}`)
    return response.data
  },

  // 获取事件类型
  async getEventTypes(): Promise<string[]> {
    const response = await api.get('/event-types')
    return response.data
  }
}

export const videoApi = {
  // 获取视频信息
  async getVideoInfo(eventId: number, camera: string) {
    const response = await api.get(`/events/${eventId}/videos/${camera}/info`)
    return response.data
  }
}

export const exportApi = {
  // 创建导出任务
  async createExportTask(params: {
    event_id: number
    view_type: string
    views: string[]
    start_time?: number
    duration?: number
    speed: number
  }) {
    const response = await api.post('/export', params)
    return response.data
  },

  // 获取导出任务状态
  async getExportStatus(taskId: string) {
    const response = await api.get(`/export/${taskId}/status`)
    return response.data
  },

  // 下载导出文件
  getDownloadUrl(taskId: string) {
    return `/api/export/${taskId}/download`
  }
}

export const scannerApi = {
  // 获取扫描状态
  async getStatus() {
    const response = await api.get('/scanner/status')
    return response.data
  },

  // 启动USB监控
  async startMonitoring() {
    const response = await api.post('/scanner/start-monitoring')
    return response.data
  },

  // 停止USB监控
  async stopMonitoring() {
    const response = await api.post('/scanner/stop-monitoring')
    return response.data
  },

  // 手动扫描
  async manualScan(path?: string) {
    const response = await api.post('/scanner/manual-scan', {
      path,
      auto_start_monitoring: true
    })
    return response.data
  },

  // 获取连接的设备
  async getConnectedDevices() {
    const response = await api.get('/scanner/devices')
    return response.data
  }
}

export default api