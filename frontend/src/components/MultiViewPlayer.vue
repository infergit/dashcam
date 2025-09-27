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
            :class="{ 'active': playerState.buffers.activeDisplay[view.position] === 0 }"
            preload="auto"
            playsinline
            webkit-playsinline
            :muted="view.position !== 'front'"
            @loadedmetadata="onVideoLoaded(view.position, 0)"
            @timeupdate="onTimeUpdate($event, view.position)"
            @ended="onVideoEnded(view.position)"
            @error="onVideoError(view.position, 0, $event)"
          ></video>

          <!-- 缓冲播放器 -->
          <video
            :ref="(el: any) => setVideoRef(el, view.position, 1)"
            class="video-player"
            :class="{ 'active': playerState.buffers.activeDisplay[view.position] === 1 }"
            preload="auto"
            playsinline
            webkit-playsinline
            :muted="view.position !== 'front'"
            @loadedmetadata="onVideoLoaded(view.position, 1)"
            @ended="onVideoEnded(view.position)"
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
            :marks="segmentMarks"
            class="time-slider"
          />
        </el-col>

        <el-col :span="4">
          <el-select 
            v-model="playbackRate" 
            @change="onPlaybackRateChange" 
            size="small"
          >
            <el-option label="0.25x" :value="0.25" />
            <el-option label="0.5x" :value="0.5" />
            <el-option label="1x" :value="1" />
            <el-option label="1.5x" :value="1.5" />
            <el-option label="2x" :value="2" />
            <el-option label="4x" :value="4" />
          </el-select>
        </el-col>

        <el-col :span="4">
          <span class="duration">
            {{ formatTime(globalTime) }} / {{ formatTime(totalDuration) }}
            <span class="segment-info" v-if="segments.length > 1">
              (段 {{ currentSegmentIndex + 1 }}/{{ segments.length }})
            </span>
          </span>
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
// 设置为 false 来禁用详细日志输出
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


// ===================== Props & 常量 =====================
const props = defineProps<Props>()

const CAMERAS: CameraPosition[] = ['front', 'back', 'left', 'right']
// ===================== 新的常量配置 =====================
const SYNC_THRESHOLD = 0.2 // 同步阈值（秒）- 增加到0.2秒避免过度同步
const SYNC_INTERVAL = 100 // 同步检查间隔（毫秒）- 降低检查频率
const PRELOAD_TIME = 10 // 提前10秒预加载下一段（增加预加载时间）
const TIME_UPDATE_INTERVAL = 50 // 时间更新间隔（毫秒）

// ===================== 统一状态管理 =====================
interface UnifiedPlayerState {
  // 视频引用和可用性
  videoRefs: Record<CameraPosition, HTMLVideoElement[]>
  videoAvailability: Record<CameraPosition, boolean[]>

  // 播放控制
  playback: {
    isPlaying: boolean
    currentTime: number
    currentSegmentIndex: number
    playbackRate: number
    canPlay: boolean
  }

  // 事件和段落数据
  event: {
    detail: EventDetail | null
    segments: VideoSegment[]
    segmentStartTimes: number[]
    totalDuration: number
  }

  // 双缓冲系统
  buffers: {
    activeBuffer: 0 | 1
    buffers: {
      0: { segmentIndex: number, isReady: boolean, isPlaying: boolean }
      1: { segmentIndex: number, isReady: boolean, isPlaying: boolean }
    }
    activeDisplay: Record<CameraPosition, 0 | 1>
  }

  // 同步和预加载
  sync: {
    lastSyncTime: number
    drifts: Record<CameraPosition, number>
  }

  preload: {
    nextSegmentIndex: number
    isPreloading: boolean
    preloadedCameras: Set<CameraPosition>
  }

  // UI交互
  ui: {
    isDragging: boolean
    lastUserInteraction: number
  }
}

const views = reactive<ViewConfig[]>([
  { position: 'front', label: '前方' },
  { position: 'back', label: '后方' },
  { position: 'left', label: '左侧' },
  { position: 'right', label: '右侧' }
])

// 统一的播放器状态
const playerState = reactive<UnifiedPlayerState>({
  videoRefs: {
    front: [],
    back: [],
    left: [],
    right: []
  },
  videoAvailability: {
    front: [false, false],
    back: [false, false],
    left: [false, false],
    right: [false, false]
  },
  playback: {
    isPlaying: false,
    currentTime: 0,
    currentSegmentIndex: 0,
    playbackRate: 1,
    canPlay: false
  },
  event: {
    detail: null,
    segments: [],
    segmentStartTimes: [],
    totalDuration: 0
  },
  buffers: {
    activeBuffer: 0,
    buffers: {
      0: { segmentIndex: -1, isReady: false, isPlaying: false },
      1: { segmentIndex: -1, isReady: false, isPlaying: false }
    },
    activeDisplay: {
      front: 0,
      back: 0,
      left: 0,
      right: 0
    }
  },
  sync: {
    lastSyncTime: 0,
    drifts: {
      front: 0,
      back: 0,
      left: 0,
      right: 0
    }
  },
  preload: {
    nextSegmentIndex: -1,
    isPreloading: false,
    preloadedCameras: new Set<CameraPosition>()
  },
  ui: {
    isDragging: false,
    lastUserInteraction: 0
  }
})

// 定时器
let timeUpdateTimer: number | null = null
let syncTimer: number | null = null

// ===================== 可写的响应式引用（用于v-model） =====================
const globalTime = ref(0)
const playbackRate = ref(1)

// 计算属性（只读）
const isPlaying = computed(() => playerState.playback.isPlaying)
const canPlay = computed(() => playerState.playback.canPlay)
const currentSegmentIndex = computed(() => playerState.playback.currentSegmentIndex)
const segments = computed(() => playerState.event.segments)
const totalDuration = computed(() => playerState.event.totalDuration)

const segmentMarks = computed(() => {
  const marks: Record<number, string> = {}
  playerState.event.segmentStartTimes.forEach((time, index) => {
    if (index > 0) {
      marks[time] = `段${index + 1}`
    }
  })
  return marks
})

// ===================== 业务逻辑组合函数 =====================

// 缓冲区管理
const useBufferManagement = () => {
  const prepareBuffer = async (segmentIndex: number, bufferIndex: 0 | 1) => {
    const segment = playerState.event.segments[segmentIndex]
    if (!segment) {
      console.warn(`段${segmentIndex}不存在`)
      return false
    }

    debugLog(`开始准备段${segmentIndex}到buffer=${bufferIndex}`)

    // 重置缓冲区可用性
    CAMERAS.forEach(camera => {
      playerState.videoAvailability[camera][bufferIndex] = false
    })

    // 更新缓冲区状态
    playerState.buffers.buffers[bufferIndex] = {
      segmentIndex,
      isReady: false,
      isPlaying: false
    }

    const loadPromises: Promise<void>[] = []

    // 加载所有可用的摄像头视频
    CAMERAS.forEach(camera => {
      const video = playerState.videoRefs[camera]?.[bufferIndex]
      if (video && segment.video_files[camera]) {
        const url = buildVideoUrl(camera, segmentIndex)
        loadPromises.push(loadVideoToBuffer(video, url, camera, bufferIndex))
      }
    })

    await Promise.all(loadPromises)

    // 检查是否有可用视频
    const availableCameras = getAvailableCamerasForBuffer(segmentIndex, bufferIndex)
    const isReady = availableCameras.length > 0

    playerState.buffers.buffers[bufferIndex].isReady = isReady
    debugLog(`段${segmentIndex} buffer=${bufferIndex} 准备完成, 可用摄像头: [${availableCameras.join(', ')}]`)

    return isReady
  }

  const switchToBuffer = async (targetBuffer: 0 | 1) => {
    const targetSegmentIndex = playerState.buffers.buffers[targetBuffer].segmentIndex

    if (!playerState.buffers.buffers[targetBuffer].isReady) {
      console.error(`目标缓冲区${targetBuffer}未准备好`)
      return false
    }

    debugLog(`切换到buffer=${targetBuffer}, 段=${targetSegmentIndex}`)

    try {
      // 1. 启动目标缓冲区播放
      const availableCameras = getAvailableCamerasForBuffer(targetSegmentIndex, targetBuffer)
      const playPromises: Promise<void>[] = []

      availableCameras.forEach(camera => {
        const video = playerState.videoRefs[camera]?.[targetBuffer]
        if (video && playerState.videoAvailability[camera][targetBuffer]) {
          video.currentTime = 0
          video.playbackRate = playerState.playback.playbackRate
          if (playerState.playback.isPlaying) {
            playPromises.push(
              video.play()
                .then(() => debugLog(`目标缓冲区播放成功: ${camera} buffer=${targetBuffer}`))
                .catch(err => console.error(`目标缓冲区播放失败: ${camera}`, err))
            )
          }
        }
      })

      await Promise.all(playPromises)

      // 2. 更新活动缓冲区
      playerState.buffers.activeBuffer = targetBuffer

      // 3. 更新显示状态
      CAMERAS.forEach(camera => {
        if (availableCameras.includes(camera)) {
          playerState.buffers.activeDisplay[camera] = targetBuffer
        }
      })

      // 4. 等待显示切换完成
      await new Promise(resolve => setTimeout(resolve, 200))

      // 5. 清理非活动缓冲区
      const inactiveBuffer: 0 | 1 = targetBuffer === 0 ? 1 : 0
      CAMERAS.forEach(camera => {
        const video = playerState.videoRefs[camera]?.[inactiveBuffer]
        if (video) {
          video.pause()
          video.removeAttribute('src')
          video.load()
          playerState.videoAvailability[camera][inactiveBuffer] = false
        }
      })

      // 6. 更新播放状态
      playerState.playback.currentSegmentIndex = targetSegmentIndex
      playerState.buffers.buffers[targetBuffer].isPlaying = true
      playerState.buffers.buffers[inactiveBuffer] = {
        segmentIndex: -1,
        isReady: false,
        isPlaying: false
      }

      debugLog(`缓冲区切换完成到段${targetSegmentIndex}`)
      return true
    } catch (error) {
      console.error('缓冲区切换失败:', error)
      return false
    }
  }

  return {
    prepareBuffer,
    switchToBuffer
  }
}

// 预加载管理
const usePreloadManagement = () => {
  const { prepareBuffer } = useBufferManagement()

  const startPreload = async (nextSegmentIndex: number) => {
    if (playerState.preload.isPreloading) {
      debugLog(`预加载已在进行中，跳过段${nextSegmentIndex}`)
      return
    }

    if (nextSegmentIndex >= playerState.event.segments.length) {
      debugLog(`段${nextSegmentIndex}超出范围，跳过预加载`)
      return
    }

    playerState.preload.isPreloading = true
    playerState.preload.nextSegmentIndex = nextSegmentIndex

    const preloadBuffer = getPreloadBuffer()
    debugLog(`开始预加载段${nextSegmentIndex}到缓冲区${preloadBuffer}`)

    try {
      const success = await prepareBuffer(nextSegmentIndex, preloadBuffer)
      debugLog(`预加载段${nextSegmentIndex}${success ? '成功' : '失败'}`)
    } catch (error) {
      console.error(`预加载段${nextSegmentIndex}失败:`, error)
    } finally {
      playerState.preload.isPreloading = false
    }
  }

  const checkPreloadTiming = (segmentTime: number, currentSegmentIndex: number) => {
    const currentSegment = playerState.event.segments[currentSegmentIndex]
    if (!currentSegment) return

    // 只有在段播放稳定后才开始预加载（至少播放1秒）
    if (segmentTime < 1.0) return

    const timeLeft = currentSegment.duration - segmentTime
    const nextIndex = currentSegmentIndex + 1
    const preloadBuffer = getPreloadBuffer()

    // 检查是否需要预加载
    const needsPreload = timeLeft <= PRELOAD_TIME &&
                        nextIndex < playerState.event.segments.length &&
                        playerState.buffers.buffers[preloadBuffer].segmentIndex !== nextIndex

    if (needsPreload && !playerState.preload.isPreloading) {
      debugLog(`触发预加载: 段${nextIndex}到缓冲区${preloadBuffer}`)
      startPreload(nextIndex)
    }
  }

  return {
    startPreload,
    checkPreloadTiming
  }
}

// ===================== 核心方法 =====================

// 设置双缓冲视频引用
const setVideoRef = (el: any, position: string, bufferIndex: number) => {
  if (el && el instanceof HTMLVideoElement) {
    const cam = position as CameraPosition
    if (!playerState.videoRefs[cam]) {
      playerState.videoRefs[cam] = []
    }
    // 只在引用真正变化时才设置和记录日志
    if (playerState.videoRefs[cam][bufferIndex] !== el) {
      playerState.videoRefs[cam][bufferIndex] = el
      debugLog(`设置视频引用: ${cam} buffer=${bufferIndex}`)
    }
  }
}

// 检查视频是否可用 - 改为计算属性以减少重复计算
const videoAvailabilityMap = computed((): Record<CameraPosition, boolean> => {
  const segment = playerState.event.segments[playerState.playback.currentSegmentIndex]

  const availability: Record<CameraPosition, boolean> = {
    front: false,
    back: false,
    left: false,
    right: false
  }

  if (!segment) return availability

  Object.keys(availability).forEach(cam => {
    availability[cam as CameraPosition] = !!segment.video_files[cam as CameraPosition]
  })

  return availability
})

const isVideoAvailable = (position: string): boolean => {
  return videoAvailabilityMap.value[position as CameraPosition] || false
}

// 检查特定缓冲区的视频是否可用
const isBufferAvailable = (camera: CameraPosition, bufferIndex: number): boolean => {
  return playerState.videoAvailability[camera] && playerState.videoAvailability[camera][bufferIndex]
}

// 获取当前播放缓冲区
const getCurrentPlayingBuffer = (): 0 | 1 => {
  return playerState.buffers.activeBuffer
}

// 获取预加载缓冲区
const getPreloadBuffer = (): 0 | 1 => {
  return playerState.buffers.activeBuffer === 0 ? 1 : 0
}


// 格式化时间
const formatTime = (seconds: number): string => {
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
}

// 构建视频URL（增强版）
const buildVideoUrl = (camera: CameraPosition, segmentIndex: number): string => {
  if (!props.event?.id) {
    console.error(`构建视频URL失败: event.id为空`)
    return ''
  }

  if (segmentIndex < 0 || segmentIndex >= playerState.event.segments.length) {
    console.error(`构建视频URL失败: 无效的段索引 ${segmentIndex}, 共${playerState.event.segments.length}段`)
    return ''
  }

  const segment = playerState.event.segments[segmentIndex]
  if (!segment || !segment.video_files[camera]) {
    console.warn(`段${segmentIndex}中没有${camera}摄像头的视频`)
    return ''
  }

  const url = `/api/events/${props.event.id}/videos/${camera}?segment=${segmentIndex}`
  debugLog(`构建视频URL: ${camera} 段${segmentIndex} -> ${url}`)
  return url
}

// 获取当前段的可用摄像头
const getAvailableCameras = (segmentIndex: number): CameraPosition[] => {
  const segment = playerState.event.segments[segmentIndex]
  if (!segment) return []

  return CAMERAS.filter(camera => !!segment.video_files[camera])
}

// 获取特定缓冲区的可用摄像头
const getAvailableCamerasForBuffer = (segmentIndex: number, bufferIndex: number): CameraPosition[] => {
  return getAvailableCameras(segmentIndex).filter(camera =>
    isBufferAvailable(camera, bufferIndex)
  )
}

// 加载事件详情
const loadEventDetail = async () => {
  if (!props.event?.id) return

  try {
    debugLog('开始加载事件:', props.event.id)

    // 停止当前播放
    stopPlayback()

    // 获取事件详情
    playerState.event.detail = await eventApi.getEvent(props.event.id)
    playerState.event.segments = playerState.event.detail.segments || []

    if (playerState.event.segments.length === 0) {
      console.warn('没有视频段')
      return
    }

    debugLog(`加载了 ${playerState.event.segments.length} 个视频段`)

    // 计算段开始时间和总时长
    let accumTime = 0
    playerState.event.segmentStartTimes = []
    playerState.event.segments.forEach(segment => {
      playerState.event.segmentStartTimes.push(accumTime)
      accumTime += segment.duration
    })
    playerState.event.totalDuration = accumTime

    // 重置播放状态
    playerState.playback.currentSegmentIndex = 0
    playerState.playback.currentTime = 0
    playerState.playback.isPlaying = false
    playerState.playback.canPlay = false
    playerState.playback.playbackRate = 1

    // 同步更新v-model绑定的ref
    globalTime.value = 0
    playbackRate.value = 1

    // 重置预加载状态
    playerState.preload.nextSegmentIndex = -1
    playerState.preload.isPreloading = false
    debugLog(`重置预加载状态: isPreloading=${playerState.preload.isPreloading}`)

    // 等待DOM更新
    await nextTick()

    // 初始化缓冲区状态
    playerState.buffers.activeBuffer = 0
    playerState.buffers.buffers[0] = { segmentIndex: 0, isReady: false, isPlaying: false }
    playerState.buffers.buffers[1] = { segmentIndex: -1, isReady: false, isPlaying: false }

    // 重置显示状态
    CAMERAS.forEach(camera => {
      playerState.buffers.activeDisplay[camera] = 0
    })

    // 确保清理所有video元素的src
    CAMERAS.forEach(camera => {
      [0, 1].forEach(bufferIndex => {
        const video = playerState.videoRefs[camera]?.[bufferIndex]
        if (video && video.src) {
          debugLog(`清理初始化前的视频src: ${camera} buffer=${bufferIndex} src=${video.src}`)
          video.pause()
          video.removeAttribute('src')
          video.load()
          playerState.videoAvailability[camera][bufferIndex] = false
        }
      })
    })

    // 加载第一段到主缓冲区
    await loadSegment(0, 0)

    // 确保设置canPlay状态
    const availableCameras = getAvailableCamerasForBuffer(0, 0)
    playerState.buffers.buffers[0].isReady = availableCameras.length > 0
    playerState.playback.canPlay = availableCameras.length > 0

    debugLog(`初始化完成: 可用摄像头数=${availableCameras.length}, canPlay=${playerState.playback.canPlay}`)

    if (!playerState.playback.canPlay) {
      console.error('初始化失败: 没有可用的视频摄像头')
      debugLog('段数据:', playerState.event.segments[0])
      debugLog('视频可用性:', playerState.videoAvailability)
    }

  } catch (error) {
    console.error('加载事件详情失败:', error)
  }
}

// 加载指定段到指定缓冲区（保持向后兼容）
const loadSegment = async (segmentIndex: number, bufferIndex: number): Promise<void> => {
  const { prepareBuffer } = useBufferManagement()
  const success = await prepareBuffer(segmentIndex, bufferIndex as 0 | 1)

  // 只有当加载的是活动缓冲区时才更新canPlay状态
  if (bufferIndex === getCurrentPlayingBuffer()) {
    playerState.playback.canPlay = success
    if (!success) {
      console.error(`段${segmentIndex} 没有可用的视频！`)
    }
  }
}


// 加载单个视频到指定缓冲区（增强版）
const loadVideoToBuffer = (video: HTMLVideoElement, url: string, camera: CameraPosition, bufferIndex: number): Promise<void> => {
  return new Promise((resolve) => {
    const onLoaded = () => {
      video.removeEventListener('loadeddata', onLoaded)
      video.removeEventListener('error', onError)
      playerState.videoAvailability[camera][bufferIndex] = true
      video.playbackRate = playerState.playback.playbackRate
      debugLog(`视频加载成功: ${camera} buffer=${bufferIndex} - ${url}`)
      resolve()
    }

    const onError = (errorEvent: Event) => {
      video.removeEventListener('loadeddata', onLoaded)
      video.removeEventListener('error', onError)
      playerState.videoAvailability[camera][bufferIndex] = false

      const errorDetails = {
        camera,
        bufferIndex,
        url,
        videoSrc: video.src,
        error: (video.error?.code || 'unknown') + ' - ' + (video.error?.message || 'unknown error'),
        event: errorEvent
      }

      console.error(`视频加载失败:`, errorDetails)
      resolve()
    }

    if (!url) {
      console.error(`空的URL: ${camera} buffer=${bufferIndex}`)
      playerState.videoAvailability[camera][bufferIndex] = false
      resolve()
      return
    }

    // 检查URL格式
    if (!url.startsWith('/api/') && !url.startsWith('http')) {
      console.error(`无效的URL格式: ${camera} buffer=${bufferIndex} - ${url}`)
      playerState.videoAvailability[camera][bufferIndex] = false
      resolve()
      return
    }

    video.addEventListener('loadeddata', onLoaded, { once: true })
    video.addEventListener('error', onError, { once: true })

    // 设置src（避免不必要的清理）
    if (video.src !== url) {
      debugLog(`设置视频URL: ${camera} buffer=${bufferIndex} ${video.src} -> ${url}`)
      video.src = url
      video.load()
    } else if (video.readyState >= 2) {
      // URL相同且已加载，直接解决
      onLoaded()
    } else {
      // URL相同但未加载，重新加载
      video.load()
    }
  })
}


// ===================== 新的时间管理器 =====================

// 启动时间更新器
const startTimeUpdater = () => {
  stopTimeUpdater()

  timeUpdateTimer = window.setInterval(() => {
    if (!playerState.playback.isPlaying) return

    updateGlobalTime()
  }, TIME_UPDATE_INTERVAL)
}

// 停止时间更新器
const stopTimeUpdater = () => {
  if (timeUpdateTimer) {
    clearInterval(timeUpdateTimer)
    timeUpdateTimer = null
  }
}

// 时间管理composable
const useTimeManagement = () => {
  const getCurrentReferenceVideo = (): { camera: CameraPosition; video: HTMLVideoElement; segmentTime: number } | null => {
    const currentBuffer = getCurrentPlayingBuffer()
    const currentSegmentIndex = playerState.buffers.buffers[currentBuffer].segmentIndex

    if (currentSegmentIndex < 0) return null

    const availableCameras = getAvailableCamerasForBuffer(currentSegmentIndex, currentBuffer)
    if (availableCameras.length === 0) return null

    // 找一个仍在播放的摄像头作为参考
    for (const camera of availableCameras) {
      const video = playerState.videoRefs[camera]?.[currentBuffer]
      if (video && video.readyState >= 2 && !video.paused) {
        return {
          camera,
          video,
          segmentTime: video.currentTime
        }
      }
    }
    return null
  }

  const updatePlayerTime = (segmentTime: number, currentSegmentIndex: number) => {
    const segmentStart = playerState.event.segmentStartTimes[currentSegmentIndex] || 0
    const newGlobalTime = segmentStart + segmentTime

    // 同时更新内部状态和v-model绑定的ref
    playerState.playback.currentTime = newGlobalTime
    playerState.playback.currentSegmentIndex = currentSegmentIndex
    globalTime.value = newGlobalTime
  }

  const checkPlaybackEnd = (currentSegmentIndex: number) => {
    const isLastSegment = currentSegmentIndex >= playerState.event.segments.length - 1
    if (!isLastSegment) return false

    const currentBuffer = getCurrentPlayingBuffer()
    const availableCameras = getAvailableCamerasForBuffer(currentSegmentIndex, currentBuffer)

    const allPaused = availableCameras.every(camera => {
      const video = playerState.videoRefs[camera]?.[currentBuffer]
      return !video || video.paused || video.ended
    })

    if (allPaused) {
      debugLog(`最后一段所有视频已结束，停止播放`)
      stopTimeUpdater()
      stopSyncTimer()
      playerState.playback.isPlaying = false
      return true
    }
    return false
  }

  return {
    getCurrentReferenceVideo,
    updatePlayerTime,
    checkPlaybackEnd
  }
}

// 简化的全局时间更新函数
const updateGlobalTime = () => {
  // 如果用户正在拖拽进度条，不更新时间
  const now = Date.now()
  if (playerState.ui.isDragging || (now - playerState.ui.lastUserInteraction) < 1000) {
    return
  }

  const { getCurrentReferenceVideo, updatePlayerTime, checkPlaybackEnd } = useTimeManagement()
  const { checkPreloadTiming } = usePreloadManagement()

  const reference = getCurrentReferenceVideo()
  if (!reference) {
    // 没有参考视频，检查是否播放结束
    const currentBuffer = getCurrentPlayingBuffer()
    const currentSegmentIndex = playerState.buffers.buffers[currentBuffer].segmentIndex
    if (currentSegmentIndex >= 0) {
      checkPlaybackEnd(currentSegmentIndex)
    }
    return
  }

  const { segmentTime } = reference
  const currentSegmentIndex = playerState.buffers.buffers[getCurrentPlayingBuffer()].segmentIndex

  // 更新播放器时间
  updatePlayerTime(segmentTime, currentSegmentIndex)

  // 检查预加载时机
  checkPreloadTiming(segmentTime, currentSegmentIndex)

  // 检查缓冲区切换时机
  checkBufferSwitchTiming(segmentTime, currentSegmentIndex)
}

// 检查缓冲区切换时机
const checkBufferSwitchTiming = (segmentTime: number, currentSegmentIndex: number) => {
  const currentSegment = playerState.event.segments[currentSegmentIndex]
  if (!currentSegment) return

  const nextIndex = currentSegmentIndex + 1
  const preloadBuffer = getPreloadBuffer()
  const preloadContent = playerState.buffers.buffers[preloadBuffer]

  // 在接近段结束时输出详细状态信息
  if (segmentTime >= currentSegment.duration - 0.5) {
    debugLog(`接近段结束: segmentTime=${segmentTime.toFixed(2)}s, duration=${currentSegment.duration}s, nextIndex=${nextIndex}, hasNext=${nextIndex < playerState.event.segments.length}`)
    debugLog(`预加载缓冲区状态: buffer=${preloadBuffer}, segmentIndex=${preloadContent.segmentIndex}, isReady=${preloadContent.isReady}`)
  }

  // 检查是否可以切换到预加载缓冲区
  const canSwitch = segmentTime >= currentSegment.duration - 0.3 &&
                   preloadContent.segmentIndex === nextIndex &&
                   preloadContent.isReady

  if (canSwitch) {
    debugLog(`段${currentSegmentIndex}即将结束，切换到预加载缓冲区播放段${nextIndex}`)
    seamlessBufferSwitch()
  } else if (segmentTime >= currentSegment.duration - 0.1 && nextIndex < playerState.event.segments.length) {
    // 如果预加载缓冲区没准备好，使用传统切换
    console.warn(`预加载缓冲区未准备好，使用传统切换到段${nextIndex}`)
    console.warn(`切换条件检查: segmentTime=${segmentTime.toFixed(2)}, threshold=${currentSegment.duration - 0.1}, preloadContent=`, preloadContent)
    fallbackSegmentSwitch(nextIndex)
  } else if (segmentTime >= currentSegment.duration - 0.1) {
    // 播放结束
    debugLog('播放结束')
    stopPlayback()
  }
}


// 视频加载完成事件
const onVideoLoaded = (camera: CameraPosition, bufferIndex: number) => {
  const video = playerState.videoRefs[camera]?.[bufferIndex]
  if (video) {
    video.currentTime = 0
    video.playbackRate = playerState.playback.playbackRate
  }
}

// 视频错误事件（增强错误处理）
const onVideoError = (camera: CameraPosition, bufferIndex: number, event: Event) => {
  const video = event.target as HTMLVideoElement
  const errorCode = video.error?.code
  const errorMessage = video.error?.message || 'Unknown error'

  // 如果是空的src或者错误的src，直接忽略
  if (!video.src || video.src === window.location.href || video.src === window.location.origin + '/') {
    console.warn(`忽略无效src的视频错误: ${camera} buffer=${bufferIndex} src=${video.src}`)
    playerState.videoAvailability[camera][bufferIndex] = false
    return
  }

  console.error(`视频错误: ${camera} buffer=${bufferIndex}`, {
    errorCode,
    errorMessage,
    src: video.src,
    event
  })

  // 标记视频不可用
  playerState.videoAvailability[camera][bufferIndex] = false

  // 如果是活动显示缓冲区出错，停止播放
  if (bufferIndex === playerState.buffers.activeDisplay[camera]) {
    console.warn(`活动显示缓冲区出错，停止播放: ${camera}`)
    if (playerState.playback.isPlaying) {
      // 检查是否所有活动显示缓冲区都出错了
      const hasAnyActiveVideo = CAMERAS.some(cam => {
        const activeBuf = playerState.buffers.activeDisplay[cam]
        return playerState.videoAvailability[cam][activeBuf]
      })

      if (!hasAnyActiveVideo) {
        console.error('所有活动视频都出错，停止播放')
        stopPlayback()
      }
    }
  } else {
    // 预加载缓冲区出错，取消预加载
    console.warn(`预加载缓冲区出错，取消预加载: ${camera} buffer=${bufferIndex}`)
    playerState.preload.preloadedCameras.delete(camera)

    // 清空出错视频的src（避免设置为空字符串）
    if (video.src) {
      video.removeAttribute('src')
      video.load()
    }
  }
}

// 视频timeupdate事件（用于备份）
const onTimeUpdate = (_event: Event, _camera: CameraPosition) => {
  // 这个事件现在只用作备份，主要的时间更新由定时器驱动
}

// 视频结束事件（修复版本）
const onVideoEnded = (camera: CameraPosition) => {
  const currentBuffer = getCurrentPlayingBuffer()
  const video = playerState.videoRefs[camera]?.[currentBuffer]

  // 只处理当前播放缓冲区的结束事件
  if (!video || !video.ended) return

  debugLog(`视频结束: ${camera} buffer=${currentBuffer}`)

  // 检查当前段所有可用视频是否都结束了
  const availableCameras = getAvailableCameras(playerState.playback.currentSegmentIndex)
  const endedCount = availableCameras.filter(cam => {
    const currentVideo = playerState.videoRefs[cam]?.[currentBuffer]
    return currentVideo && currentVideo.ended
  }).length

  debugLog(`结束统计: ${endedCount}/${availableCameras.length} 个视频已结束`)

  if (endedCount === availableCameras.length) {
    // 所有视频都结束，检查是否有下一段
    const nextIndex = playerState.playback.currentSegmentIndex + 1

    if (nextIndex >= playerState.event.segments.length) {
      debugLog('所有段播放完成，停止播放')
      stopPlayback()
      return
    }

    // 检查预加载缓冲区是否准备好下一段
    const preloadBuffer = getPreloadBuffer()
    const preloadContent = playerState.buffers.buffers[preloadBuffer]

    if (preloadContent.segmentIndex === nextIndex && preloadContent.isReady) {
      debugLog(`当前段结束，切换到下一段: ${nextIndex}`)
      debugLog(`预加载缓冲区状态检查通过: segmentIndex=${preloadContent.segmentIndex}, isReady=${preloadContent.isReady}`)
      seamlessBufferSwitch()
    } else {
      debugLog(`预加载缓冲区未准备好，使用传统切换到段${nextIndex}`)
      debugLog(`预加载缓冲区状态: segmentIndex=${preloadContent.segmentIndex}, isReady=${preloadContent.isReady}, 期望segmentIndex=${nextIndex}`)
      fallbackSegmentSwitch(nextIndex)
    }
  }
}


// ===================== 无缝段切换机制 =====================


// 防止重复切换的标志
let isSwitching = false

// 简化的无缝缓冲区切换（核心功能）
const seamlessBufferSwitch = async () => {
  if (isSwitching) {
    debugLog('无缝切换已在进行中，跳过')
    return
  }

  isSwitching = true

  try {
    const { switchToBuffer } = useBufferManagement()
    const { startPreload } = usePreloadManagement()

    const currentBuffer = getCurrentPlayingBuffer()
    const preloadBuffer = getPreloadBuffer()
    const preloadContent = playerState.buffers.buffers[preloadBuffer]

    if (!preloadContent.isReady) {
      console.error('预加载缓冲区未准备好，无法进行无缝切换')
      return
    }

    debugLog(`无缝切换: 从段${playerState.buffers.buffers[currentBuffer].segmentIndex}切换到段${preloadContent.segmentIndex}`)

    // 执行缓冲区切换
    const success = await switchToBuffer(preloadBuffer)
    if (!success) {
      console.error('缓冲区切换失败')
      return
    }

    debugLog(`无缝切换完成到段${preloadContent.segmentIndex}`)

    // 开始预加载下一段
    const nextSegmentIndex = preloadContent.segmentIndex + 1
    if (nextSegmentIndex < playerState.event.segments.length) {
      debugLog(`开始预加载下一段: ${nextSegmentIndex}`)
      startPreload(nextSegmentIndex)
    }
  } catch (error) {
    console.error('无缝切换失败:', error)
  } finally {
    isSwitching = false
  }
}

// 传统段切换（回退方案）
const fallbackSegmentSwitch = async (nextIndex: number) => {
  debugLog(`使用传统切换到段${nextIndex}`)

  const wasPlaying = playerState.playback.isPlaying

  try {
    // 暂停所有视频
    if (wasPlaying) {
      await pauseAllVideos()
    }

    // 清理所有缓冲区
    CAMERAS.forEach(camera => {
      [0, 1].forEach(bufferIndex => {
        const video = playerState.videoRefs[camera]?.[bufferIndex]
        if (video) {
          video.pause()
          video.removeAttribute('src')
          video.load()
          playerState.videoAvailability[camera][bufferIndex] = false
        }
      })
    })

    // 重置缓冲区状态
    playerState.buffers.activeBuffer = 0
    playerState.buffers.buffers[0] = { segmentIndex: nextIndex, isReady: false, isPlaying: false }
    playerState.buffers.buffers[1] = { segmentIndex: -1, isReady: false, isPlaying: false }

    // 重置显示状态
    CAMERAS.forEach(camera => {
      playerState.buffers.activeDisplay[camera] = 0
    })

    // 加载新段到主缓冲区
    await loadSegment(nextIndex, 0)
    playerState.buffers.buffers[0].isReady = true

    // 更新播放状态
    playerState.playback.currentSegmentIndex = nextIndex

    // 恢复播放
    if (wasPlaying && playerState.playback.canPlay) {
      await playAllVideos()
      playerState.buffers.buffers[0].isPlaying = true
    }

    debugLog(`传统切换完成到段${nextIndex}`)
  } catch (error) {
    console.error('传统切换失败:', error)
    stopPlayback()
  }
}


// ===================== 严格同步机制 =====================

// 启动同步器
const startSyncTimer = () => {
  stopSyncTimer()

  syncTimer = window.setInterval(() => {
    if (!playerState.playback.isPlaying) return

    syncAllVideos()
  }, SYNC_INTERVAL)
}

// 停止同步器
const stopSyncTimer = () => {
  if (syncTimer) {
    clearInterval(syncTimer)
    syncTimer = null
  }
}

// 视频同步composable
const useVideoSynchronization = () => {
  const findReferenceVideo = () => {
    const activeBuffer = getCurrentPlayingBuffer()
    const currentSegmentIndex = playerState.buffers.buffers[activeBuffer].segmentIndex

    if (currentSegmentIndex < 0) return null

    const availableCameras = getAvailableCamerasForBuffer(currentSegmentIndex, activeBuffer)
    if (availableCameras.length === 0) return null

    // 寻找一个可用的参考视频
    for (const camera of availableCameras) {
      const video = playerState.videoRefs[camera]?.[activeBuffer]
      if (video && video.readyState >= 2 && !video.paused && !video.ended) {
        return { camera, video, time: video.currentTime, segmentIndex: currentSegmentIndex, buffer: activeBuffer }
      }
    }
    return null
  }

  const shouldSkipSync = (referenceTime: number, segmentIndex: number): boolean => {
    const currentSegment = playerState.event.segments[segmentIndex]
    if (!currentSegment) return true

    const timeFromEnd = currentSegment.duration - referenceTime
    // 在最后2秒内停止同步，避免循环播放
    if (timeFromEnd <= 2.0) {
      debugLog(`接近段结束(剩余${timeFromEnd.toFixed(2)}s)，停用同步机制`)
      return true
    }
    return false
  }

  const syncVideosToReference = (referenceTime: number, referenceCamera: CameraPosition, segmentIndex: number, buffer: number) => {
    const availableCameras = getAvailableCamerasForBuffer(segmentIndex, buffer)

    availableCameras.forEach(camera => {
      if (camera === referenceCamera) return

      const video = playerState.videoRefs[camera]?.[buffer]
      if (!video || video.readyState < 2) return

      const drift = Math.abs(video.currentTime - referenceTime)
      if (drift > SYNC_THRESHOLD) {
        // 额外保护：不允许将视频时间向后调整超过1秒，防止循环播放
        const timeDiff = referenceTime - video.currentTime
        if (timeDiff < -1.0) {
          debugLog(`跳过向后同步: ${camera} 当前=${video.currentTime.toFixed(2)}s 参考=${referenceTime.toFixed(2)}s 差值=${timeDiff.toFixed(2)}s`)
          return
        }

        video.currentTime = referenceTime
        playerState.sync.drifts[camera] = drift

        if (import.meta.env?.DEV) {
          debugLog(`同步: ${camera} buffer=${buffer} 偏差=${drift.toFixed(3)}s -> ${referenceTime.toFixed(2)}s`)
        }
      } else {
        playerState.sync.drifts[camera] = 0
      }
    })

    playerState.sync.lastSyncTime = Date.now()
  }

  return {
    findReferenceVideo,
    shouldSkipSync,
    syncVideosToReference
  }
}

// 简化的同步所有视频函数
const syncAllVideos = () => {
  const { findReferenceVideo, shouldSkipSync, syncVideosToReference } = useVideoSynchronization()

  const reference = findReferenceVideo()
  if (!reference) return

  const { camera, time, segmentIndex, buffer } = reference

  if (shouldSkipSync(time, segmentIndex)) return

  syncVideosToReference(time, camera, segmentIndex, buffer)
}



// ===================== 播放控制 =====================

// 播放/暂停切换
const togglePlay = async () => {
  if (playerState.playback.isPlaying) {
    pauseAllVideos()
  } else {
    await playAllVideos()
  }
}

// 播放所有视频（简化版本）
const playAllVideos = async () => {
  if (!playerState.playback.canPlay) return

  debugLog('开始播放所有视频')

  const activeBuffer = getCurrentPlayingBuffer()
  const currentSegmentIndex = playerState.buffers.buffers[activeBuffer].segmentIndex
  const availableCameras = getAvailableCamerasForBuffer(currentSegmentIndex, activeBuffer)
  const playPromises: Promise<void>[] = []

  availableCameras.forEach(camera => {
    const video = playerState.videoRefs[camera]?.[activeBuffer]
    if (video && playerState.videoAvailability[camera][activeBuffer]) {
      playPromises.push(
        video.play()
          .then(() => {
            debugLog(`播放成功: ${camera} buffer=${activeBuffer}`)
          })
          .catch(err => {
            console.error(`播放失败: ${camera} buffer=${activeBuffer}`, err)
          })
      )
    }
  })

  await Promise.all(playPromises)

  playerState.playback.isPlaying = true
  playerState.buffers.buffers[activeBuffer].isPlaying = true
  startTimeUpdater()
  startSyncTimer()

  debugLog('所有视频播放开始')
}

// 暂停所有视频（简化版本）
const pauseAllVideos = async () => {
  debugLog('暂停所有视频')

  const pausePromises: Promise<void>[] = []

  // 暂停所有缓冲区的视频
  CAMERAS.forEach(camera => {
    [0, 1].forEach(bufferIndex => {
      const video = playerState.videoRefs[camera]?.[bufferIndex]
      if (video && !video.paused) {
        pausePromises.push(
          new Promise(resolve => {
            const onPause = () => {
              video.removeEventListener('pause', onPause)
              resolve()
            }
            video.addEventListener('pause', onPause, { once: true })
            video.pause()
            // 超时保护
            setTimeout(resolve, 100)
          })
        )
      }
    })
  })

  await Promise.all(pausePromises)

  playerState.playback.isPlaying = false
  playerState.buffers.buffers[0].isPlaying = false
  playerState.buffers.buffers[1].isPlaying = false
  stopTimeUpdater()
  stopSyncTimer()

  debugLog('所有视频已暂停')
}

// 停止播放
const stopPlayback = () => {
  debugLog('停止播放')

  pauseAllVideos()

  // 重置状态
  playerState.playback.currentTime = 0
  playerState.playback.currentSegmentIndex = 0
  playerState.playback.isPlaying = false
  playerState.playback.canPlay = false

  // 同步更新v-model绑定的ref
  globalTime.value = 0

  // 清理所有视频源
  CAMERAS.forEach(camera => {
    playerState.videoRefs[camera]?.forEach((video) => {
      if (video) {
        video.pause()
        video.removeAttribute('src')
        video.load()
      }
    })
    // 重置可用性状态
    playerState.videoAvailability[camera] = [false, false]
  })

  debugLog('播放器已停止')
}


// 跳转播放（简化版本）
const onSeek = async (time: number) => {
  debugLog(`跳转到: ${time.toFixed(2)}s`)

  const wasPlaying = playerState.playback.isPlaying

  if (wasPlaying) {
    await pauseAllVideos()
  }

  // 找到对应的段和段内时间
  let targetSegmentIndex = 0
  let segmentTime = time

  for (let i = 0; i < playerState.event.segmentStartTimes.length; i++) {
    if (i === playerState.event.segmentStartTimes.length - 1 || time < playerState.event.segmentStartTimes[i + 1]) {
      targetSegmentIndex = i
      segmentTime = time - playerState.event.segmentStartTimes[i]
      break
    }
  }

  // 重置缓冲区状态
  playerState.buffers.activeBuffer = 0
  playerState.buffers.buffers[0] = {
    segmentIndex: targetSegmentIndex,
    isReady: false,
    isPlaying: false
  }
  playerState.buffers.buffers[1] = {
    segmentIndex: -1,
    isReady: false,
    isPlaying: false
  }

  // 重置显示状态
  CAMERAS.forEach(camera => {
    playerState.buffers.activeDisplay[camera] = 0
  })

  // 清理所有缓冲区
  CAMERAS.forEach(camera => {
    [0, 1].forEach(bufferIndex => {
      const video = playerState.videoRefs[camera]?.[bufferIndex]
      if (video) {
        video.pause()
        video.removeAttribute('src')
        video.load()
        playerState.videoAvailability[camera][bufferIndex] = false
      }
    })
  })

  await nextTick()

  // 加载目标段到主缓冲区
  await loadSegment(targetSegmentIndex, 0)
  playerState.buffers.buffers[0].isReady = true

  // 设置所有视频的时间
  const availableCameras = getAvailableCamerasForBuffer(targetSegmentIndex, 0)
  availableCameras.forEach(camera => {
    const video = playerState.videoRefs[camera]?.[0]
    if (video && playerState.videoAvailability[camera][0]) {
      video.currentTime = segmentTime
    }
  })

  // 同时更新内部状态和v-model绑定的ref
  playerState.playback.currentTime = time
  playerState.playback.currentSegmentIndex = targetSegmentIndex
  globalTime.value = time

  // 恢复播放
  if (wasPlaying && playerState.playback.canPlay) {
    await playAllVideos()
    playerState.buffers.buffers[0].isPlaying = true
  }

  debugLog(`跳转完成: 段${targetSegmentIndex}, 时间${segmentTime.toFixed(2)}s`)
}

// 进度条输入事件（用户拖拽时）
const onProgressInput = (value: number) => {
  playerState.ui.isDragging = true
  playerState.ui.lastUserInteraction = Date.now()
  debugLog(`用户拖拽进度条到: ${value.toFixed(2)}s`)
}

// 进度条改变事件（用户释放时）
const onSeekComplete = (value: number) => {
  playerState.ui.isDragging = false
  playerState.ui.lastUserInteraction = Date.now()
  onSeek(value)
}

// 改变播放速率（简化版本）
const onPlaybackRateChange = (rate: number) => {
  // 同时更新内部状态和v-model绑定的ref
  playerState.playback.playbackRate = rate
  playbackRate.value = rate

  CAMERAS.forEach(camera => {
    playerState.videoRefs[camera]?.forEach((video) => {
      if (video) {
        video.playbackRate = rate
      }
    })
  })

  debugLog(`播放速率已更改: ${rate}x`)
}

// ===================== 生命周期 =====================
watch(() => props.event, async (newEvent, oldEvent) => {
  if (newEvent && newEvent !== oldEvent) {
    debugLog('事件变更，重新加载:', newEvent)
    try {
      await loadEventDetail()
    } catch (error) {
      console.error('加载事件详情失败:', error)
      // 重置状态
      playerState.playback.canPlay = false
      playerState.playback.isPlaying = false
      playerState.playback.currentTime = 0
      playerState.playback.currentSegmentIndex = 0
      globalTime.value = 0

      // 重置缓冲区状态
      playerState.buffers.activeBuffer = 0
      playerState.buffers.buffers[0] = { segmentIndex: -1, isReady: false, isPlaying: false }
      playerState.buffers.buffers[1] = { segmentIndex: -1, isReady: false, isPlaying: false }
    }
  }
}, { immediate: true })

onMounted(() => {
  debugLog('播放器组件已挂载')

  // 键盘快捷键
  const handleKeydown = (e: KeyboardEvent) => {
    if (e.code === 'Space') {
      e.preventDefault()
      togglePlay()
    }
  }

  document.addEventListener('keydown', handleKeydown)

  onUnmounted(() => {
    debugLog('播放器组件即将卸载')

    document.removeEventListener('keydown', handleKeydown)
    stopTimeUpdater()
    stopSyncTimer()
    stopPlayback()
  })
})
</script>

<style scoped>
.multi-view-player {
  height: 100%;
  display: flex;
  flex-direction: column;
  background: #f0f0f0;
  border-radius: 8px;
  padding: 8px;
}

.video-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 8px;
  flex: 1;
  margin-bottom: 8px;
}

.video-container {
  position: relative;
  background: #000;
  border-radius: 8px;
  overflow: hidden;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
}

.video-container.unavailable {
  background: #1a1a1a;
}

.video-header {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  padding: 8px;
  background: linear-gradient(to bottom, rgba(0,0,0,0.7), transparent);
  display: flex;
  justify-content: space-between;
  align-items: center;
  z-index: 10;
  pointer-events: none;
}

.view-label {
  background: rgba(0, 0, 0, 0.6);
  color: white;
  padding: 4px 12px;
  border-radius: 4px;
  font-size: 13px;
  font-weight: 500;
  backdrop-filter: blur(4px);
}

.timestamp {
  background: rgba(0, 0, 0, 0.6);
  color: #00ff00;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 12px;
  font-family: 'Courier New', monospace;
  backdrop-filter: blur(4px);
}

.no-video-overlay {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  color: #666;
  font-size: 14px;
  z-index: 5;
  background: rgba(0, 0, 0, 0.5);
  padding: 8px 16px;
  border-radius: 4px;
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
  transition: opacity 0.15s ease-out; /* 更快的过渡，减少闪烁感 */
  pointer-events: none;
  z-index: 1;
}

.video-player.active {
  opacity: 1;
  pointer-events: auto;
  z-index: 2; /* 活动视频层级更高 */
}

.control-bar {
  background: white;
  padding: 12px 16px;
  border-radius: 8px;
  box-shadow: 0 -2px 8px rgba(0, 0, 0, 0.1);
}

.play-button {
  width: 48px !important;
  height: 48px !important;
  border-radius: 50% !important;
  font-size: 20px !important;
}

.play-button:not(:disabled):hover {
  transform: scale(1.05);
}

.time-slider {
  margin: 0 16px;
}

.time-slider :deep(.el-slider__marks-text) {
  font-size: 11px;
  margin-top: 12px;
}

.duration {
  font-family: 'Courier New', monospace;
  font-size: 14px;
  color: #606266;
  display: flex;
  align-items: center;
  gap: 8px;
}

.segment-info {
  color: #909399;
  font-size: 12px;
}

/* 深色主题适配 */
@media (prefers-color-scheme: dark) {
  .multi-view-player {
    background: #1a1a1a;
  }
  
  .control-bar {
    background: #2a2a2a;
    color: #e0e0e0;
  }
  
  .duration {
    color: #b0b0b0;
  }
}
</style>