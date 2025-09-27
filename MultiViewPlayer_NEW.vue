<template>
  <div class="multi-view-player">
    <div class="video-grid">
      <div
        class="video-container"
        v-for="view in views"
        :key="view.position"
        :class="{ 'unavailable': !isVideoAvailable(view.position) }"
      >
        <div class="video-header">
          <span class="view-label">{{ view.label }}</span>
          <span class="timestamp" v-if="globalTime > 0">
            {{ formatTime(globalTime) }}
          </span>
        </div>

        <div v-if="!isVideoAvailable(view.position)" class="no-video-overlay">
          <span>无视频</span>
        </div>

        <!-- 双缓冲无缝切换视频容器 -->
        <div class="video-wrapper" v-show="isVideoAvailable(view.position)">
          <!-- 主播放器 -->
          <video
            :ref="(el: any) => setVideoRef(el, view.position, 0)"
            class="video-player"
            :class="{ 'active': activeBufferIndex[view.position] === 0 }"
            preload="auto"
            playsinline
            webkit-playsinline
            :muted="view.position !== 'front'"
            @loadeddata="onVideoReady(view.position, 0)"
            @ended="onVideoEnded(view.position, 0)"
            @error="onVideoError(view.position, 0, $event)"
          ></video>

          <!-- 缓冲播放器 -->
          <video
            :ref="(el: any) => setVideoRef(el, view.position, 1)"
            class="video-player"
            :class="{ 'active': activeBufferIndex[view.position] === 1 }"
            preload="auto"
            playsinline
            webkit-playsinline
            :muted="view.position !== 'front'"
            @loadeddata="onVideoReady(view.position, 1)"
            @ended="onVideoEnded(view.position, 1)"
            @error="onVideoError(view.position, 1, $event)"
          ></video>
        </div>
      </div>
    </div>

    <!-- 播放控制栏 -->
    <div class="control-bar">
      <el-row :gutter="16" align="middle">
        <el-col :span="2">
          <el-button
            @click="togglePlay"
            type="primary"
            size="large"
            :disabled="!canPlay"
            class="play-button"
          >
            <el-icon v-if="!isPlaying">
              <VideoPlay />
            </el-icon>
            <el-icon v-else>
              <VideoPause />
            </el-icon>
          </el-button>
        </el-col>

        <el-col :span="14">
          <el-slider
            v-model="globalTime"
            :max="totalDuration"
            :format-tooltip="formatTime"
            @change="onSeekComplete"
            @input="onProgressInput"
            :disabled="!canPlay"
            class="progress-slider"
          />
        </el-col>

        <el-col :span="6">
          <span class="time-display">
            {{ formatTime(globalTime) }} / {{ formatTime(totalDuration) }}
          </span>
        </el-col>

        <el-col :span="2">
          <el-select
            v-model="playbackRate"
            @change="onPlaybackRateChange"
            size="small"
            style="width: 80px"
          >
            <el-option label="0.5x" :value="0.5" />
            <el-option label="1x" :value="1" />
            <el-option label="1.25x" :value="1.25" />
            <el-option label="1.5x" :value="1.5" />
            <el-option label="2x" :value="2" />
          </el-select>
        </el-col>
      </el-row>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, watch, nextTick, onMounted, onUnmounted, computed } from 'vue'
import { VideoPlay, VideoPause } from '@element-plus/icons-vue'
import { eventApi } from '../services/api'
import type { EventDetail, VideoSegment } from '../services/api'

// ===================== 调试日志控制 =====================
const DEBUG_LOGGING = true

const debugLog = (message: string, ...args: any[]) => {
  if (DEBUG_LOGGING) {
    console.log(`[MultiViewPlayer] ${message}`, ...args)
  }
}

// ===================== 类型定义 =====================
type CameraPosition = 'front' | 'back' | 'left' | 'right'

interface Props {
  event: any
}

interface ViewConfig {
  position: CameraPosition
  label: string
}

interface SegmentPlayState {
  segmentIndex: number
  readyCameras: Set<CameraPosition>   // 已准备好的摄像头
  endedCameras: Set<CameraPosition>   // 已结束的摄像头
  isReady: boolean                    // 是否所有摄像头都准备好
  isCompleted: boolean                // 是否所有摄像头都播放完成
}

// ===================== Props 和基础配置 =====================
const props = defineProps<Props>()
const CAMERAS: CameraPosition[] = ['front', 'back', 'left', 'right']

// 视图配置
const views = reactive<ViewConfig[]>([
  { position: 'front', label: '前方' },
  { position: 'back', label: '后方' },
  { position: 'left', label: '左侧' },
  { position: 'right', label: '右侧' }
])

// ===================== 响应式状态 =====================
// 视频引用
type VideoRefs = Record<CameraPosition, HTMLVideoElement[]>
const videoRefs = ref<VideoRefs>({
  front: [],
  back: [],
  left: [],
  right: []
})

// 活跃缓冲区索引
const activeBufferIndex = reactive<Record<CameraPosition, number>>({
  front: 0,
  back: 0,
  left: 0,
  right: 0
})

// 新的简化播放状态
const playState = reactive({
  isPlaying: false,
  canPlay: false,
  currentSegmentIndex: 0,
  totalSegments: 0
})

// 段播放状态管理
const primarySegmentState = reactive<SegmentPlayState>({
  segmentIndex: -1,
  readyCameras: new Set(),
  endedCameras: new Set(),
  isReady: false,
  isCompleted: false
})

const secondarySegmentState = reactive<SegmentPlayState>({
  segmentIndex: -1,
  readyCameras: new Set(),
  endedCameras: new Set(),
  isReady: false,
  isCompleted: false
})

// 缓冲区管理
const bufferState = reactive({
  primaryBuffer: 0,     // 当前播放缓冲区
  secondaryBuffer: 1,   // 预加载缓冲区
})

// 事件和段落数据
const eventDetail = ref<EventDetail | null>(null)
const segments = ref<VideoSegment[]>([])
const segmentStartTimes = ref<number[]>([])
const totalDuration = ref(0)
const globalTime = ref(0)
const playbackRate = ref(1)

// 时间更新定时器
let timeUpdateTimer: NodeJS.Timeout | null = null

// ===================== 计算属性 =====================
const canPlay = computed(() => playState.canPlay)
const isPlaying = computed(() => playState.isPlaying)

// 检查视频是否可用
const videoAvailabilityMap = computed(() => {
  const segment = segments.value[playState.currentSegmentIndex]
  if (!segment) return {}

  const availability: Record<CameraPosition, boolean> = {
    front: false,
    back: false,
    left: false,
    right: false
  }

  Object.keys(availability).forEach(cam => {
    availability[cam as CameraPosition] = !!segment.video_files[cam as CameraPosition]
  })

  return availability
})

const isVideoAvailable = (position: string): boolean => {
  return videoAvailabilityMap.value[position as CameraPosition] || false
}

// ===================== 核心方法 =====================
const setVideoRef = (el: any, position: string, bufferIndex: number) => {
  if (el && el instanceof HTMLVideoElement) {
    const cam = position as CameraPosition
    if (!videoRefs.value[cam]) {
      videoRefs.value[cam] = []
    }
    if (videoRefs.value[cam][bufferIndex] !== el) {
      videoRefs.value[cam][bufferIndex] = el
      debugLog(`设置视频引用: ${cam} buffer=${bufferIndex}`)
    }
  }
}

const formatTime = (seconds: number): string => {
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
}

// ===================== 新的段级别加载逻辑 =====================

// 获取段的可用摄像头
const getAvailableCamerasForSegment = (segmentIndex: number): CameraPosition[] => {
  const segment = segments.value[segmentIndex]
  if (!segment) return []

  return CAMERAS.filter(camera => !!segment.video_files[camera])
}

// 构建视频URL
const buildVideoUrl = (camera: CameraPosition, segmentIndex: number): string => {
  const segment = segments.value[segmentIndex]
  if (!segment?.video_files[camera]) return ''

  const videoFile = segment.video_files[camera]
  const url = `/api/videos/file/${videoFile.id}`
  debugLog(`构建视频URL: ${camera} 段${segmentIndex} -> ${url}`)
  return url
}

// 加载单个视频到指定缓冲区
const loadVideo = (video: HTMLVideoElement, camera: CameraPosition, segmentIndex: number, bufferIndex: number): Promise<boolean> => {
  return new Promise((resolve) => {
    const url = buildVideoUrl(camera, segmentIndex)
    if (!url) {
      resolve(false)
      return
    }

    const onLoaded = () => {
      video.removeEventListener('loadeddata', onLoaded)
      video.removeEventListener('error', onError)
      video.playbackRate = playbackRate.value
      debugLog(`视频加载成功: ${camera} 段${segmentIndex} buffer=${bufferIndex}`)
      resolve(true)
    }

    const onError = () => {
      video.removeEventListener('loadeddata', onLoaded)
      video.removeEventListener('error', onError)
      console.error(`视频加载失败: ${camera} 段${segmentIndex} buffer=${bufferIndex}`)
      resolve(false)
    }

    video.addEventListener('loadeddata', onLoaded, { once: true })
    video.addEventListener('error', onError, { once: true })

    video.src = url
  })
}

// 加载整个段到指定缓冲区
const loadSegmentToBuffer = async (segmentIndex: number, bufferIndex: number): Promise<CameraPosition[]> => {
  debugLog(`开始加载段${segmentIndex}到buffer=${bufferIndex}`)

  const availableCameras = getAvailableCamerasForSegment(segmentIndex)
  const loadedCameras: CameraPosition[] = []

  const loadPromises = availableCameras.map(async (camera) => {
    const video = videoRefs.value[camera]?.[bufferIndex]
    if (!video) return false

    const success = await loadVideo(video, camera, segmentIndex, bufferIndex)
    if (success) {
      loadedCameras.push(camera)
    }
    return success
  })

  await Promise.all(loadPromises)

  debugLog(`段${segmentIndex} buffer=${bufferIndex}加载完成, 成功加载: [${loadedCameras.join(', ')}]`)
  return loadedCameras
}

// ===================== 播放控制逻辑 =====================

// 视频准备就绪事件
const onVideoReady = (camera: CameraPosition, bufferIndex: number) => {
  const currentBuffer = bufferState.primaryBuffer
  const segmentState = bufferIndex === currentBuffer ? primarySegmentState : secondarySegmentState

  segmentState.readyCameras.add(camera)

  const availableCameras = getAvailableCamerasForSegment(segmentState.segmentIndex)
  const isSegmentReady = availableCameras.every(cam => segmentState.readyCameras.has(cam))

  if (isSegmentReady && !segmentState.isReady) {
    segmentState.isReady = true
    debugLog(`段${segmentState.segmentIndex} buffer=${bufferIndex} 所有视频准备就绪`)

    // 如果是主缓冲区，更新播放状态
    if (bufferIndex === currentBuffer) {
      playState.canPlay = true
      debugLog(`可以开始播放段${segmentState.segmentIndex}`)
    }
  }
}

// 视频结束事件
const onVideoEnded = (camera: CameraPosition, bufferIndex: number) => {
  const currentBuffer = bufferState.primaryBuffer
  if (bufferIndex !== currentBuffer) return // 只处理当前播放缓冲区的结束事件

  primarySegmentState.endedCameras.add(camera)

  const availableCameras = getAvailableCamerasForSegment(primarySegmentState.segmentIndex)
  const allEnded = availableCameras.every(cam => primarySegmentState.endedCameras.has(cam))

  debugLog(`视频结束: ${camera}, 已结束数量: ${primarySegmentState.endedCameras.size}/${availableCameras.length}`)

  if (allEnded) {
    debugLog(`段${primarySegmentState.segmentIndex}所有视频播放完成`)
    onSegmentCompleted()
  }
}

// 段播放完成处理
const onSegmentCompleted = async () => {
  const nextSegmentIndex = primarySegmentState.segmentIndex + 1

  if (nextSegmentIndex >= segments.value.length) {
    debugLog('所有段播放完成，停止播放')
    stopPlayback()
    return
  }

  // 检查次缓冲区是否准备好下一段
  if (secondarySegmentState.segmentIndex === nextSegmentIndex && secondarySegmentState.isReady) {
    debugLog(`切换到下一段: ${nextSegmentIndex}`)
    await switchToNextSegment()
  } else {
    // 次缓冲区没准备好，使用传统加载
    debugLog(`次缓冲区未准备好，直接加载段${nextSegmentIndex}`)
    await loadAndSwitchToSegment(nextSegmentIndex)
  }
}

// 切换到下一段（无缝切换）
const switchToNextSegment = async () => {
  // 交换缓冲区角色
  const oldPrimary = bufferState.primaryBuffer
  bufferState.primaryBuffer = bufferState.secondaryBuffer
  bufferState.secondaryBuffer = oldPrimary

  // 更新活跃缓冲区索引
  CAMERAS.forEach(camera => {
    activeBufferIndex[camera] = bufferState.primaryBuffer
  })

  // 交换段状态
  const tempState = { ...primarySegmentState }
  Object.assign(primarySegmentState, secondarySegmentState)
  Object.assign(secondarySegmentState, {
    segmentIndex: -1,
    readyCameras: new Set(),
    endedCameras: new Set(),
    isReady: false,
    isCompleted: false
  })

  playState.currentSegmentIndex = primarySegmentState.segmentIndex
  debugLog(`无缝切换完成到段${playState.currentSegmentIndex}`)

  // 开始预加载下一段
  const nextIndex = playState.currentSegmentIndex + 1
  if (nextIndex < segments.value.length) {
    preloadNextSegment(nextIndex)
  }
}

// 加载并切换到指定段
const loadAndSwitchToSegment = async (segmentIndex: number) => {
  try {
    playState.canPlay = false

    // 清理当前主缓冲区
    const currentBuffer = bufferState.primaryBuffer
    CAMERAS.forEach(camera => {
      const video = videoRefs.value[camera]?.[currentBuffer]
      if (video) {
        video.pause()
        video.removeAttribute('src')
        video.load()
      }
    })

    // 重置主段状态
    primarySegmentState.segmentIndex = segmentIndex
    primarySegmentState.readyCameras.clear()
    primarySegmentState.endedCameras.clear()
    primarySegmentState.isReady = false

    // 加载新段
    await loadSegmentToBuffer(segmentIndex, currentBuffer)

    playState.currentSegmentIndex = segmentIndex

    // 如果正在播放，继续播放
    if (playState.isPlaying) {
      await playCurrentSegment()
    }

  } catch (error) {
    console.error(`加载段${segmentIndex}失败:`, error)
  }
}

// 预加载下一段
const preloadNextSegment = async (nextSegmentIndex: number) => {
  if (nextSegmentIndex >= segments.value.length) return

  debugLog(`开始预加载段${nextSegmentIndex}到次缓冲区`)

  // 重置次段状态
  secondarySegmentState.segmentIndex = nextSegmentIndex
  secondarySegmentState.readyCameras.clear()
  secondarySegmentState.endedCameras.clear()
  secondarySegmentState.isReady = false

  try {
    await loadSegmentToBuffer(nextSegmentIndex, bufferState.secondaryBuffer)
  } catch (error) {
    console.error(`预加载段${nextSegmentIndex}失败:`, error)
  }
}

// ===================== 播放控制 =====================

// 播放当前段
const playCurrentSegment = async () => {
  if (!primarySegmentState.isReady) {
    console.warn('段未准备好，无法播放')
    return
  }

  const currentBuffer = bufferState.primaryBuffer
  const availableCameras = getAvailableCamerasForSegment(primarySegmentState.segmentIndex)

  debugLog(`开始播放段${primarySegmentState.segmentIndex}`)

  const playPromises = availableCameras.map(camera => {
    const video = videoRefs.value[camera]?.[currentBuffer]
    if (video) {
      video.currentTime = 0
      return video.play().catch(err => {
        console.error(`播放失败: ${camera}`, err)
      })
    }
    return Promise.resolve()
  })

  await Promise.all(playPromises)

  playState.isPlaying = true
  startTimeUpdate()

  // 预加载下一段
  const nextIndex = primarySegmentState.segmentIndex + 1
  if (nextIndex < segments.value.length && secondarySegmentState.segmentIndex !== nextIndex) {
    preloadNextSegment(nextIndex)
  }

  debugLog(`段${primarySegmentState.segmentIndex}播放开始`)
}

// 暂停当前段
const pauseCurrentSegment = async () => {
  const currentBuffer = bufferState.primaryBuffer
  const availableCameras = getAvailableCamerasForSegment(primarySegmentState.segmentIndex)

  const pausePromises = availableCameras.map(camera => {
    const video = videoRefs.value[camera]?.[currentBuffer]
    if (video) {
      video.pause()
    }
    return Promise.resolve()
  })

  await Promise.all(pausePromises)

  playState.isPlaying = false
  stopTimeUpdate()

  debugLog(`段${primarySegmentState.segmentIndex}播放暂停`)
}

// 切换播放/暂停
const togglePlay = async () => {
  if (playState.isPlaying) {
    await pauseCurrentSegment()
  } else {
    await playCurrentSegment()
  }
}

// 停止播放
const stopPlayback = () => {
  pauseCurrentSegment()

  // 重置状态
  playState.isPlaying = false
  playState.currentSegmentIndex = 0
  globalTime.value = 0

  // 重置段状态
  primarySegmentState.segmentIndex = 0
  primarySegmentState.readyCameras.clear()
  primarySegmentState.endedCameras.clear()
  primarySegmentState.isReady = false

  debugLog('播放停止')
}

// ===================== 时间更新 =====================

const startTimeUpdate = () => {
  if (timeUpdateTimer) {
    clearInterval(timeUpdateTimer)
  }

  timeUpdateTimer = setInterval(() => {
    updateGlobalTime()
  }, 100) // 每100ms更新一次
}

const stopTimeUpdate = () => {
  if (timeUpdateTimer) {
    clearInterval(timeUpdateTimer)
    timeUpdateTimer = null
  }
}

const updateGlobalTime = () => {
  if (!playState.isPlaying) return

  const currentBuffer = bufferState.primaryBuffer
  const availableCameras = getAvailableCamerasForSegment(primarySegmentState.segmentIndex)

  if (availableCameras.length === 0) return

  // 使用front摄像头作为时间参考，如果没有则使用第一个可用的
  const referenceCamera = availableCameras.includes('front') ? 'front' : availableCameras[0]
  const video = videoRefs.value[referenceCamera]?.[currentBuffer]

  if (video && video.readyState >= 2) {
    const segmentTime = video.currentTime
    const segmentStart = segmentStartTimes.value[primarySegmentState.segmentIndex] || 0
    globalTime.value = segmentStart + segmentTime
  }
}

// ===================== 事件处理 =====================

const onVideoError = (camera: CameraPosition, bufferIndex: number, event: Event) => {
  const video = event.target as HTMLVideoElement
  console.error(`视频错误: ${camera} buffer=${bufferIndex}`, video.error)
}

// 进度条相关
const onProgressInput = (value: number) => {
  // TODO: 实现拖拽逻辑
}

const onSeekComplete = (value: number) => {
  // TODO: 实现跳转逻辑
}

const onPlaybackRateChange = (rate: number) => {
  playbackRate.value = rate

  CAMERAS.forEach(camera => {
    videoRefs.value[camera]?.forEach(video => {
      if (video) {
        video.playbackRate = rate
      }
    })
  })

  debugLog(`播放速率更改: ${rate}x`)
}

// ===================== 初始化 =====================

const loadEventDetail = async () => {
  try {
    debugLog('开始加载事件:', props.event.id)

    // 获取事件详情
    eventDetail.value = await eventApi.getEvent(props.event.id)
    segments.value = eventDetail.value.segments || []

    if (segments.value.length === 0) {
      console.warn('没有视频段')
      return
    }

    debugLog(`加载了 ${segments.value.length} 个视频段`)

    // 计算段开始时间
    let accumTime = 0
    segmentStartTimes.value = []
    segments.value.forEach(segment => {
      segmentStartTimes.value.push(accumTime)
      accumTime += segment.duration
    })
    totalDuration.value = accumTime

    // 重置状态
    playState.currentSegmentIndex = 0
    playState.canPlay = false
    playState.isPlaying = false
    playState.totalSegments = segments.value.length

    globalTime.value = 0
    playbackRate.value = 1

    // 重置缓冲区
    bufferState.primaryBuffer = 0
    bufferState.secondaryBuffer = 1

    // 重置活跃缓冲区索引
    CAMERAS.forEach(camera => {
      activeBufferIndex[camera] = 0
    })

    await nextTick()

    // 加载第一段
    primarySegmentState.segmentIndex = 0
    primarySegmentState.readyCameras.clear()
    primarySegmentState.endedCameras.clear()
    primarySegmentState.isReady = false

    await loadSegmentToBuffer(0, 0)

    debugLog('初始化完成')

  } catch (error) {
    console.error('加载事件详情失败:', error)
  }
}

// ===================== 生命周期 =====================

watch(() => props.event, async (newEvent) => {
  if (newEvent) {
    debugLog('事件变更，重新加载:', newEvent)
    await loadEventDetail()
  }
}, { immediate: true })

onMounted(() => {
  debugLog('播放器组件已挂载')
})

onUnmounted(() => {
  stopTimeUpdate()
  debugLog('播放器组件即将卸载')
})
</script>

<style scoped>
.multi-view-player {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: #000;
}

.video-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 2px;
  flex: 1;
  min-height: 0;
}

.video-container {
  position: relative;
  background: #1a1a1a;
  border-radius: 4px;
  overflow: hidden;
}

.video-container.unavailable {
  opacity: 0.6;
}

.video-header {
  position: absolute;
  top: 8px;
  left: 8px;
  right: 8px;
  z-index: 10;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.view-label {
  background: rgba(0, 0, 0, 0.7);
  color: white;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 12px;
  font-weight: bold;
}

.timestamp {
  background: rgba(0, 0, 0, 0.7);
  color: #00ff00;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 11px;
  font-family: monospace;
}

.no-video-overlay {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0, 0, 0, 0.8);
  color: #666;
  font-size: 14px;
}

.video-wrapper {
  position: relative;
  width: 100%;
  height: 100%;
}

.video-player {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  opacity: 0;
  transition: opacity 0.3s ease;
}

.video-player.active {
  opacity: 1;
}

.control-bar {
  padding: 16px;
  background: #2c2c2c;
  border-top: 1px solid #444;
}

.play-button {
  width: 48px;
  height: 48px;
  border-radius: 50%;
}

.progress-slider {
  margin: 0 16px;
}

.time-display {
  color: white;
  font-family: monospace;
  font-size: 14px;
  text-align: center;
}
</style>