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
            @loadedmetadata="onVideoLoaded(view.position, 0)"
            @timeupdate="onTimeUpdate($event, view.position)"
            @ended="onVideoEnded(view.position)"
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

// 播放状态类型
interface PlaybackState {
  isPlaying: boolean
  currentTime: number
  currentSegmentIndex: number
  playbackRate: number
  canPlay: boolean
}

// 同步状态类型
interface SyncState {
  lastSyncTime: number
  syncDrifts: Record<CameraPosition, number>
}

// ===================== Props & 常量 =====================
const props = defineProps<Props>()

const CAMERAS: CameraPosition[] = ['front', 'back', 'left', 'right']
// ===================== 新的常量配置 =====================
const SYNC_THRESHOLD = 0.2 // 同步阈值（秒）- 增加到0.2秒避免过度同步
const SYNC_INTERVAL = 100 // 同步检查间隔（毫秒）- 降低检查频率
const PRELOAD_TIME = 10 // 提前10秒预加载下一段（增加预加载时间）
const TIME_UPDATE_INTERVAL = 50 // 时间更新间隔（毫秒）

// ===================== 新的响应式状态 =====================
const views = reactive<ViewConfig[]>([
  { position: 'front', label: '前方' },
  { position: 'back', label: '后方' },
  { position: 'left', label: '左侧' },
  { position: 'right', label: '右侧' }
])

// 双缓冲视频引用
type VideoRefs = Record<CameraPosition, HTMLVideoElement[]>
const videoRefs = ref<VideoRefs>({
  front: [],
  back: [],
  left: [],
  right: []
})

// 统一的播放状态
const playbackState = reactive<PlaybackState>({
  isPlaying: false,
  currentTime: 0,
  currentSegmentIndex: 0,
  playbackRate: 1,
  canPlay: false
})

// 事件和段落数据
const eventDetail = ref<EventDetail | null>(null)
const segments = ref<VideoSegment[]>([])
const segmentStartTimes = ref<number[]>([])
const totalDuration = ref(0)

// 双缓冲视频可用性
const videoAvailability = reactive<Record<CameraPosition, boolean[]>>({
  front: [false, false],
  back: [false, false],
  left: [false, false],
  right: [false, false]
})

// 双缓冲状态管理
const bufferState = reactive({
  // 当前播放的缓冲区（两个都可能在播放）
  currentSegment: 0,
  primaryBuffer: 0,   // 主缓冲区索引 (0 或 1)
  secondaryBuffer: 1, // 次缓冲区索引 (1 或 0)

  // 缓冲区内容状态
  bufferContent: {
    0: { segmentIndex: -1, isLoaded: false, isPlaying: false },
    1: { segmentIndex: -1, isLoaded: false, isPlaying: false }
  } as Record<number, { segmentIndex: number, isLoaded: boolean, isPlaying: boolean }>
})

// 活动显示的缓冲区索引（用于CSS显示控制）
const activeBufferIndex = reactive<Record<CameraPosition, number>>({
  front: 0,
  back: 0,
  left: 0,
  right: 0
})

// 同步状态
const syncState = reactive<SyncState>({
  lastSyncTime: 0,
  syncDrifts: {
    front: 0,
    back: 0,
    left: 0,
    right: 0
  }
})

// 定时器
let timeUpdateTimer: number | null = null
let syncTimer: number | null = null

// 增强的预加载状态
const preloadState = reactive({
  nextSegmentIndex: -1,
  isPreloading: false,
  preloadedCameras: new Set<CameraPosition>(),
  preloadBuffer: 1 // 默认预加载到buffer 1
})

// ===================== 可写的响应式引用 =====================
// 这些需要支持v-model，所以使用ref而不是computed
const globalTime = ref(0)
const playbackRate = ref(1)

// 进度条交互状态
const progressBarState = reactive({
  isDragging: false,
  lastUserInteraction: 0
})

// 计算属性（只读）
const isPlaying = computed(() => playbackState.isPlaying)
const canPlay = computed(() => playbackState.canPlay)
const currentSegmentIndex = computed(() => playbackState.currentSegmentIndex)

const segmentMarks = computed(() => {
  const marks: Record<number, string> = {}
  segmentStartTimes.value.forEach((time, index) => {
    if (index > 0) {
      marks[time] = `段${index + 1}`
    }
  })
  return marks
})

// ===================== 新的核心方法 =====================

// 设置双缓冲视频引用
const setVideoRef = (el: any, position: string, bufferIndex: number) => {
  if (el && el instanceof HTMLVideoElement) {
    const cam = position as CameraPosition
    if (!videoRefs.value[cam]) {
      videoRefs.value[cam] = []
    }
    // 只在引用真正变化时才设置和记录日志
    if (videoRefs.value[cam][bufferIndex] !== el) {
      videoRefs.value[cam][bufferIndex] = el
      debugLog(`设置视频引用: ${cam} buffer=${bufferIndex}`)
    }
  }
}

// 检查视频是否可用 - 改为计算属性以减少重复计算
const videoAvailabilityMap = computed(() => {
  const segment = segments.value[playbackState.currentSegmentIndex]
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

// 检查特定缓冲区的视频是否可用
const isBufferAvailable = (camera: CameraPosition, bufferIndex: number): boolean => {
  return videoAvailability[camera] && videoAvailability[camera][bufferIndex]
}

// 获取当前播放缓冲区
const getCurrentPlayingBuffer = (): number => {
  return bufferState.primaryBuffer
}

// 获取预加载缓冲区
const getPreloadBuffer = (): number => {
  return bufferState.secondaryBuffer
}

// 交换主次缓冲区
const swapBuffers = () => {
  const temp = bufferState.primaryBuffer
  bufferState.primaryBuffer = bufferState.secondaryBuffer
  bufferState.secondaryBuffer = temp
  debugLog(`缓冲区交换: primary=${bufferState.primaryBuffer}, secondary=${bufferState.secondaryBuffer}`)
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

  if (segmentIndex < 0 || segmentIndex >= segments.value.length) {
    console.error(`构建视频URL失败: 无效的段索引 ${segmentIndex}, 共${segments.value.length}段`)
    return ''
  }

  const segment = segments.value[segmentIndex]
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
  const segment = segments.value[segmentIndex]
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
    eventDetail.value = await eventApi.getEvent(props.event.id)
    segments.value = eventDetail.value.segments || []

    if (segments.value.length === 0) {
      console.warn('没有视频段')
      return
    }

    debugLog(`加载了 ${segments.value.length} 个视频段`)

    // 计算段开始时间和总时长
    let accumTime = 0
    segmentStartTimes.value = []
    segments.value.forEach(segment => {
      segmentStartTimes.value.push(accumTime)
      accumTime += segment.duration
    })
    totalDuration.value = accumTime

    // 重置播放状态
    playbackState.currentSegmentIndex = 0
    playbackState.currentTime = 0
    playbackState.isPlaying = false
    playbackState.canPlay = false
    playbackState.playbackRate = 1  // 重置内部播放速率状态

    // 同步更新v-model绑定的ref
    globalTime.value = 0
    playbackRate.value = 1

    // 重置预加载状态
    preloadState.nextSegmentIndex = -1
    preloadState.isPreloading = false
    debugLog(`重置预加载状态: isPreloading=${preloadState.isPreloading}`)

    // 重置次缓冲区状态
    bufferState.bufferContent[1] = {
      segmentIndex: -1,
      isLoaded: false,
      isPlaying: false
    }

    // 等待DOM更新
    await nextTick()

    // 初始化缓冲区状态
    bufferState.primaryBuffer = 0
    bufferState.secondaryBuffer = 1
    bufferState.bufferContent[0] = { segmentIndex: 0, isLoaded: false, isPlaying: false }
    bufferState.bufferContent[1] = { segmentIndex: -1, isLoaded: false, isPlaying: false }

    // 重置显示状态
    CAMERAS.forEach(camera => {
      activeBufferIndex[camera] = 0
    })

    // 确保清理所有video元素的src
    CAMERAS.forEach(camera => {
      [0, 1].forEach(bufferIndex => {
        const video = videoRefs.value[camera]?.[bufferIndex]
        if (video && video.src) {
          debugLog(`清理初始化前的视频src: ${camera} buffer=${bufferIndex} src=${video.src}`)
          video.pause()
          video.removeAttribute('src')
          video.load()
          videoAvailability[camera][bufferIndex] = false
        }
      })
    })

    // 加载第一段到主缓冲区
    await loadSegment(0, 0)

    // 确保设置canPlay状态
    const availableCameras = getAvailableCamerasForBuffer(0, 0)
    bufferState.bufferContent[0].isLoaded = availableCameras.length > 0
    playbackState.canPlay = availableCameras.length > 0

    debugLog(`初始化完成: 可用摄像头数=${availableCameras.length}, canPlay=${playbackState.canPlay}`)

    if (!playbackState.canPlay) {
      console.error('初始化失败: 没有可用的视频摄像头')
      debugLog('段数据:', segments.value[0])
      debugLog('视频可用性:', videoAvailability)
    }

  } catch (error) {
    console.error('加载事件详情失败:', error)
  }
}

// 加载指定段到指定缓冲区
const loadSegment = async (segmentIndex: number, bufferIndex: number): Promise<void> => {
  const segment = segments.value[segmentIndex]
  if (!segment) {
    console.warn(`段${segmentIndex}不存在`)
    return
  }

  debugLog(`开始加载段${segmentIndex} 到buffer=${bufferIndex}`)

  const loadPromises: Promise<void>[] = []

  // 重置指定缓冲区的可用性
  CAMERAS.forEach(camera => {
    videoAvailability[camera][bufferIndex] = false
  })

  // 加载所有可用的摄像头视频
  CAMERAS.forEach(camera => {
    const video = videoRefs.value[camera]?.[bufferIndex]
    if (video && segment.video_files[camera]) {
      const url = buildVideoUrl(camera, segmentIndex)
      loadPromises.push(loadVideo(video, url, camera, bufferIndex))
    }
  })

  await Promise.all(loadPromises)

  // 检查是否有可用视频
  const availableCameras = getAvailableCamerasForBuffer(segmentIndex, bufferIndex)
  debugLog(`段${segmentIndex} buffer=${bufferIndex} 加载完成, 可用摄像头: [${availableCameras.join(', ')}]`)

  // 只有当加载的是主缓冲区时才更新canPlay状态
  if (bufferIndex === getCurrentPlayingBuffer()) {
    playbackState.canPlay = availableCameras.length > 0
    debugLog(`段${segmentIndex} buffer=${bufferIndex} canPlay=${playbackState.canPlay} (可用摄像头: ${availableCameras.length})`)
    if (!playbackState.canPlay) {
      console.error(`段${segmentIndex} 没有可用的视频！可用摄像头:`, availableCameras)
      console.error('视频可用性状态:', videoAvailability)
    }
  }
}


// 加载单个视频到指定缓冲区（增强版）
const loadVideo = (video: HTMLVideoElement, url: string, camera: CameraPosition, bufferIndex: number): Promise<void> => {
  return new Promise((resolve) => {
    const onLoaded = () => {
      video.removeEventListener('loadeddata', onLoaded)
      video.removeEventListener('error', onError)
      videoAvailability[camera][bufferIndex] = true
      video.playbackRate = playbackState.playbackRate
      debugLog(`视频加载成功: ${camera} buffer=${bufferIndex} - ${url}`)
      resolve()
    }

    const onError = (errorEvent: Event) => {
      video.removeEventListener('loadeddata', onLoaded)
      video.removeEventListener('error', onError)
      videoAvailability[camera][bufferIndex] = false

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
      videoAvailability[camera][bufferIndex] = false
      resolve()
      return
    }

    // 检查URL格式
    if (!url.startsWith('/api/') && !url.startsWith('http')) {
      console.error(`无效的URL格式: ${camera} buffer=${bufferIndex} - ${url}`)
      videoAvailability[camera][bufferIndex] = false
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
    if (!playbackState.isPlaying) return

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

// 更新全局时间（真双缓冲版本，带进度条保护）
const updateGlobalTime = () => {
  // 如果用户正在拖拽进度条，不更新时间
  const now = Date.now()
  if (progressBarState.isDragging || (now - progressBarState.lastUserInteraction) < 1000) {
    return
  }

  // 从当前主缓冲区的可用视频中获取时间
  const currentBuffer = getCurrentPlayingBuffer()
  const currentSegmentIndex = bufferState.bufferContent[currentBuffer].segmentIndex

  if (currentSegmentIndex < 0) {
    debugLog(`时间更新停止: currentBuffer=${currentBuffer}, segmentIndex=${currentSegmentIndex}`)
    return
  }

  const availableCameras = getAvailableCamerasForBuffer(currentSegmentIndex, currentBuffer)
  if (availableCameras.length === 0) {
    debugLog(`时间更新停止: 段${currentSegmentIndex} buffer=${currentBuffer} 无可用摄像头`)
    return
  }

  // 找一个仍在播放的摄像头作为参考
  let referenceCamera: CameraPosition | null = null
  let referenceVideo: HTMLVideoElement | null = null

  // 优先使用front，但如果front已暂停，则找其他还在播放的
  for (const camera of availableCameras) {
    const video = videoRefs.value[camera]?.[currentBuffer]
    if (video && video.readyState >= 2 && !video.paused) {
      referenceCamera = camera
      referenceVideo = video
      break
    }
  }

  if (referenceCamera && referenceVideo) {
    const segmentTime = referenceVideo.currentTime
    const segmentStart = segmentStartTimes.value[currentSegmentIndex] || 0
    const newGlobalTime = segmentStart + segmentTime

    // 同时更新内部状态和v-model绑定的ref
    playbackState.currentTime = newGlobalTime
    playbackState.currentSegmentIndex = currentSegmentIndex
    globalTime.value = newGlobalTime

    // 检查是否需要预加载下一段到次缓冲区
    checkPreloadToSecondaryBuffer(segmentTime, currentSegmentIndex)

    // 检查是否需要切换到次缓冲区
    checkBufferSwitch(segmentTime, currentSegmentIndex)
  } else {
    // 检查是否是最后一段，如果不是则可能在切换过程中
    const isLastSegment = currentSegmentIndex >= segments.value.length - 1

    if (isLastSegment) {
      // 只有在最后一段才检查是否真的结束了
      const allPaused = availableCameras.every(camera => {
        const video = videoRefs.value[camera]?.[currentBuffer]
        return !video || video.paused || video.ended
      })

      if (allPaused) {
        debugLog(`最后一段所有视频已结束，停止播放和定时器`)
        stopTimeUpdater()
        stopSyncTimer()
        playbackState.isPlaying = false
      } else {
        debugLog(`最后一段时间更新停止: 没有可用的参考视频`)
      }
    } else {
      // 不是最后一段，可能在切换过程中，不要停止播放
      debugLog(`非最后一段时间更新停止: 可能在切换过程中，段${currentSegmentIndex}`)
    }
  }
}

// 检查预加载到次缓冲区
const checkPreloadToSecondaryBuffer = (segmentTime: number, currentSegmentIndex: number) => {
  const currentSegment = segments.value[currentSegmentIndex]
  if (!currentSegment) return

  // 只有在段播放稳定后才开始预加载（至少播放1秒）
  if (segmentTime < 1.0) return

  const timeLeft = currentSegment.duration - segmentTime
  const nextIndex = currentSegmentIndex + 1
  const secondaryBuffer = getPreloadBuffer()

  // 检查次缓冲区是否已经加载了下一段
  const secondaryContent = bufferState.bufferContent[secondaryBuffer]
  const needsPreload = timeLeft <= PRELOAD_TIME &&
                      nextIndex < segments.value.length &&
                      secondaryContent.segmentIndex !== nextIndex

  // 在合适的时间输出预加载检查信息
  if (timeLeft <= PRELOAD_TIME + 1 && timeLeft > PRELOAD_TIME - 1) {
    debugLog(`预加载检查: timeLeft=${timeLeft.toFixed(2)}s, PRELOAD_TIME=${PRELOAD_TIME}s, nextIndex=${nextIndex}, hasNext=${nextIndex < segments.value.length}`)
    debugLog(`当前次缓冲区: segmentIndex=${secondaryContent.segmentIndex}, isLoaded=${secondaryContent.isLoaded}, isPreloading=${preloadState.isPreloading}`)
  }

  if (needsPreload && !preloadState.isPreloading) {
    debugLog(`触发预加载: 段${nextIndex}到次缓冲区${secondaryBuffer}`)
    preloadSegmentToSecondaryBuffer(nextIndex)
  } else if (needsPreload && preloadState.isPreloading) {
    // 检查预加载是否卡住了
    if (secondaryContent.segmentIndex === -1) {
      debugLog(`预加载可能卡住，强制重置: isPreloading=${preloadState.isPreloading}, segmentIndex=${secondaryContent.segmentIndex}`)
      preloadState.isPreloading = false
      preloadSegmentToSecondaryBuffer(nextIndex)
    }
  }
}

// 检查缓冲区切换时机
const checkBufferSwitch = (segmentTime: number, currentSegmentIndex: number) => {
  const currentSegment = segments.value[currentSegmentIndex]
  if (!currentSegment) return

  const nextIndex = currentSegmentIndex + 1
  const secondaryBuffer = getPreloadBuffer()
  const secondaryContent = bufferState.bufferContent[secondaryBuffer]

  // 在接近段结束时输出详细状态信息
  if (segmentTime >= currentSegment.duration - 0.5) {
    debugLog(`接近段结束: segmentTime=${segmentTime.toFixed(2)}s, duration=${currentSegment.duration}s, nextIndex=${nextIndex}, hasNext=${nextIndex < segments.value.length}`)
    debugLog(`次缓冲区状态: buffer=${secondaryBuffer}, segmentIndex=${secondaryContent.segmentIndex}, isLoaded=${secondaryContent.isLoaded}`)
  }

  // 检查是否可以切换到次缓冲区
  const canSwitch = segmentTime >= currentSegment.duration - 0.3 &&
                   secondaryContent.segmentIndex === nextIndex &&
                   secondaryContent.isLoaded

  if (canSwitch) {
    debugLog(`段${currentSegmentIndex}即将结束，切换到次缓冲区播放段${nextIndex}`)
    seamlessBufferSwitch()
  } else if (segmentTime >= currentSegment.duration - 0.1 && nextIndex < segments.value.length) {
    // 如果次缓冲区没准备好，使用传统切换
    console.warn(`次缓冲区未准备好，使用传统切换到段${nextIndex}`)
    console.warn(`切换条件检查: segmentTime=${segmentTime.toFixed(2)}, threshold=${currentSegment.duration - 0.1}, secondaryContent=`, secondaryContent)
    fallbackSegmentSwitch(nextIndex)
  } else if (segmentTime >= currentSegment.duration - 0.1) {
    // 播放结束
    debugLog('播放结束')
    stopPlayback()
  }
}

// 视频加载完成事件
const onVideoLoaded = (camera: CameraPosition, bufferIndex: number) => {
  const video = videoRefs.value[camera]?.[bufferIndex]
  if (video) {
    video.currentTime = 0
    video.playbackRate = playbackState.playbackRate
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
    videoAvailability[camera][bufferIndex] = false
    return
  }

  console.error(`视频错误: ${camera} buffer=${bufferIndex}`, {
    errorCode,
    errorMessage,
    src: video.src,
    event
  })

  // 标记视频不可用
  videoAvailability[camera][bufferIndex] = false

  // 如果是活动缓冲区出错，停止播放
  if (bufferIndex === activeBufferIndex[camera]) {
    console.warn(`活动缓冲区出错，停止播放: ${camera}`)
    if (playbackState.isPlaying) {
      // 检查是否所有活动缓冲区都出错了
      const hasAnyActiveVideo = CAMERAS.some(cam => {
        const activeBuf = activeBufferIndex[cam]
        return videoAvailability[cam][activeBuf]
      })

      if (!hasAnyActiveVideo) {
        console.error('所有活动视频都出错，停止播放')
        stopPlayback()
      }
    }
  } else {
    // 预加载缓冲区出错，取消预加载
    console.warn(`预加载缓冲区出错，取消预加载: ${camera} buffer=${bufferIndex}`)
    preloadState.preloadedCameras.delete(camera)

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
  const video = videoRefs.value[camera]?.[currentBuffer]

  // 只处理当前播放缓冲区的结束事件
  if (!video || !video.ended) return

  debugLog(`视频结束: ${camera} buffer=${currentBuffer}`)

  // 检查当前段所有可用视频是否都结束了
  const availableCameras = getAvailableCameras(playbackState.currentSegmentIndex)
  const endedCount = availableCameras.filter(cam => {
    const currentVideo = videoRefs.value[cam]?.[currentBuffer]
    return currentVideo && currentVideo.ended
  }).length

  debugLog(`结束统计: ${endedCount}/${availableCameras.length} 个视频已结束`)

  if (endedCount === availableCameras.length) {
    // 所有视频都结束，检查是否有下一段
    const nextIndex = playbackState.currentSegmentIndex + 1

    if (nextIndex >= segments.value.length) {
      debugLog('所有段播放完成，停止播放')
      stopPlayback()
      return
    }

    // 检查次缓冲区是否准备好下一段
    const secondaryBuffer = getPreloadBuffer()
    const secondaryContent = bufferState.bufferContent[secondaryBuffer]

    if (secondaryContent.segmentIndex === nextIndex && secondaryContent.isLoaded) {
      debugLog(`当前段结束，切换到下一段: ${nextIndex}`)
      debugLog(`次缓冲区状态检查通过: segmentIndex=${secondaryContent.segmentIndex}, isLoaded=${secondaryContent.isLoaded}`)
      seamlessBufferSwitch()
    } else {
      debugLog(`次缓冲区未准备好，使用传统切换到段${nextIndex}`)
      debugLog(`次缓冲区状态: segmentIndex=${secondaryContent.segmentIndex}, isLoaded=${secondaryContent.isLoaded}, 期望segmentIndex=${nextIndex}`)
      fallbackSegmentSwitch(nextIndex)
    }
  }
}


// ===================== 无缝段切换机制 =====================

// 预加载段到次缓冲区（真双缓冲版本）
const preloadSegmentToSecondaryBuffer = async (nextSegmentIndex: number) => {
  if (preloadState.isPreloading) {
    debugLog(`预加载已在进行中，跳过段${nextSegmentIndex}`)
    return
  }

  preloadState.isPreloading = true
  preloadState.nextSegmentIndex = nextSegmentIndex

  const secondaryBuffer = getPreloadBuffer()
  debugLog(`开始预加载段${nextSegmentIndex}到次缓冲区${secondaryBuffer}`)

  try {
    // 清理次缓冲区的旧内容
    CAMERAS.forEach(camera => {
      const video = videoRefs.value[camera]?.[secondaryBuffer]
      if (video && video.src) {
        video.pause()
        video.removeAttribute('src')
        video.load()
        videoAvailability[camera][secondaryBuffer] = false
      }
    })

    // 更新次缓冲区状态
    bufferState.bufferContent[secondaryBuffer] = {
      segmentIndex: nextSegmentIndex,
      isLoaded: false,
      isPlaying: false
    }

    debugLog(`次缓冲区状态已更新: segmentIndex=${nextSegmentIndex}, buffer=${secondaryBuffer}`)

    await nextTick()

    // 加载下一段到次缓冲区
    try {
      debugLog(`开始加载段${nextSegmentIndex}到次缓冲区${secondaryBuffer}`)
      await loadSegment(nextSegmentIndex, secondaryBuffer)

      // 检查加载结果
      const availableCameras = getAvailableCamerasForBuffer(nextSegmentIndex, secondaryBuffer)
      if (availableCameras.length > 0) {
        bufferState.bufferContent[secondaryBuffer].isLoaded = true
        debugLog(`次缓冲区${secondaryBuffer}加载段${nextSegmentIndex}成功, 可用摄像头: [${availableCameras.join(', ')}]`)
      } else {
        console.error(`次缓冲区${secondaryBuffer}加载段${nextSegmentIndex}失败, 没有可用视频`)
        bufferState.bufferContent[secondaryBuffer].isLoaded = false
      }
    } catch (segmentError) {
      console.error(`次缓冲区加载段${nextSegmentIndex}异常:`, segmentError)
      bufferState.bufferContent[secondaryBuffer].isLoaded = false
    }
  } catch (error) {
    console.error(`预加载段${nextSegmentIndex}失败:`, error)
    bufferState.bufferContent[secondaryBuffer].isLoaded = false
  } finally {
    preloadState.isPreloading = false
    debugLog(`预加载段${nextSegmentIndex}完成, isPreloading=false`)
  }
}

// 防止重复切换的标志
let isSwitching = false

// 无缝缓冲区切换（核心功能）
const seamlessBufferSwitch = async () => {
  if (isSwitching) {
    debugLog('无缝切换已在进行中，跳过')
    return
  }

  isSwitching = true

  try {
    const primaryBuffer = getCurrentPlayingBuffer()
    const secondaryBuffer = getPreloadBuffer()
    const secondaryContent = bufferState.bufferContent[secondaryBuffer]

    if (!secondaryContent.isLoaded) {
      console.error('次缓冲区未加载，无法进行无缝切换')
      return
    }

  debugLog(`无缝切换: 从段${bufferState.bufferContent[primaryBuffer].segmentIndex}切换到段${secondaryContent.segmentIndex}`)

  try {
    // 1. 先启动次缓冲区的播放
    const availableCameras = getAvailableCamerasForBuffer(secondaryContent.segmentIndex, secondaryBuffer)
    const playPromises: Promise<void>[] = []

    availableCameras.forEach(camera => {
      const video = videoRefs.value[camera]?.[secondaryBuffer]
      if (video && videoAvailability[camera][secondaryBuffer]) {
        video.currentTime = 0
        video.playbackRate = playbackState.playbackRate
        if (playbackState.isPlaying) {
          playPromises.push(
            video.play()
              .then(() => debugLog(`次缓冲区播放成功: ${camera} buffer=${secondaryBuffer}`))
              .catch(err => console.error(`次缓冲区播放失败: ${camera}`, err))
          )
        }
      }
    })

    await Promise.all(playPromises)

    // 2. 交换主次缓冲区角色（在更新显示前）
    swapBuffers()

    // 3. 更新显示状态（CSS opacity切换）- 使用交换后的新主缓冲区
    const newPrimaryBuffer = getCurrentPlayingBuffer()
    CAMERAS.forEach(camera => {
      if (availableCameras.includes(camera)) {
        activeBufferIndex[camera] = newPrimaryBuffer
      }
    })

    // 4. 等待CSS过渡完成
    await new Promise(resolve => setTimeout(resolve, 200))

    // 5. 停止并清理新的次缓冲区
    const newSecondaryBuffer = getPreloadBuffer()
    CAMERAS.forEach(camera => {
      const video = videoRefs.value[camera]?.[newSecondaryBuffer]
      if (video) {
        video.pause()
        video.removeAttribute('src')
        video.load()
        videoAvailability[camera][newSecondaryBuffer] = false
      }
    })

    // 6. 更新播放状态和缓冲区状态
    playbackState.currentSegmentIndex = secondaryContent.segmentIndex

    // 确保新的主缓冲区有正确的段索引（已经在上面定义了newPrimaryBuffer）
    bufferState.bufferContent[newPrimaryBuffer].segmentIndex = secondaryContent.segmentIndex
    bufferState.bufferContent[newPrimaryBuffer].isPlaying = true

    // 重置新的次缓冲区（已经在上面定义了newSecondaryBuffer）
    bufferState.bufferContent[newSecondaryBuffer] = {
      segmentIndex: -1,
      isLoaded: false,
      isPlaying: false
    }

    debugLog(`无缝切换完成到段${secondaryContent.segmentIndex}`)

    // 7. 开始预加载下一段
    const nextSegmentIndex = secondaryContent.segmentIndex + 1
    if (nextSegmentIndex < segments.value.length) {
      debugLog(`开始预加载下一段: ${nextSegmentIndex}`)
      preloadSegmentToSecondaryBuffer(nextSegmentIndex)
    }
  } catch (error) {
    console.error('无缝切换失败:', error)
    throw error
  } finally {
    isSwitching = false
  }
  } catch (outerError) {
    console.error('无缝切换外层错误:', outerError)
  } finally {
    isSwitching = false
  }
}

// 传统段切换（回退方案）
const fallbackSegmentSwitch = async (nextIndex: number) => {
  debugLog(`使用传统切换到段${nextIndex}`)

  const wasPlaying = playbackState.isPlaying

  try {
    // 暂停所有视频
    if (wasPlaying) {
      await pauseAllVideos()
    }

    // 清理所有缓冲区
    CAMERAS.forEach(camera => {
      [0, 1].forEach(bufferIndex => {
        const video = videoRefs.value[camera]?.[bufferIndex]
        if (video) {
          video.pause()
          video.removeAttribute('src')
          video.load()
          videoAvailability[camera][bufferIndex] = false
        }
      })
    })

    // 重置缓冲区状态
    bufferState.primaryBuffer = 0
    bufferState.secondaryBuffer = 1
    bufferState.bufferContent[0] = { segmentIndex: nextIndex, isLoaded: false, isPlaying: false }
    bufferState.bufferContent[1] = { segmentIndex: -1, isLoaded: false, isPlaying: false }

    // 重置显示状态
    CAMERAS.forEach(camera => {
      activeBufferIndex[camera] = 0
    })

    // 加载新段到主缓冲区
    await loadSegment(nextIndex, 0)
    bufferState.bufferContent[0].isLoaded = true

    // 更新播放状态
    playbackState.currentSegmentIndex = nextIndex

    // 恢复播放
    if (wasPlaying && playbackState.canPlay) {
      await playAllVideos()
      bufferState.bufferContent[0].isPlaying = true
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
    if (!playbackState.isPlaying) return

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

// 同步所有视频（真双缓冲版本）
const syncAllVideos = () => {
  const primaryBuffer = getCurrentPlayingBuffer()
  const currentSegmentIndex = bufferState.bufferContent[primaryBuffer].segmentIndex

  if (currentSegmentIndex < 0) return

  const availableCameras = getAvailableCamerasForBuffer(currentSegmentIndex, primaryBuffer)
  if (availableCameras.length === 0) return

  // 找一个仍在播放的摄像头作为参考（同步器版本）
  let referenceTime = 0
  let referenceCamera: CameraPosition | null = null

  // 寻找一个可用的参考视频
  for (const camera of availableCameras) {
    const video = videoRefs.value[camera]?.[primaryBuffer]
    if (video && video.readyState >= 2 && !video.paused && !video.ended) {
      referenceCamera = camera
      referenceTime = video.currentTime
      break
    }
  }

  if (!referenceCamera) {
    // 没有可用的参考视频，停止同步
    return
  }

  // 检查是否接近段结束，如果是则禁用同步
  const currentSegment = segments.value[currentSegmentIndex]
  if (currentSegment) {
    const timeFromEnd = currentSegment.duration - referenceTime
    // 在最后2秒内停止同步，避免循环播放
    if (timeFromEnd <= 2.0) {
      debugLog(`接近段结束(剩余${timeFromEnd.toFixed(2)}s)，停用同步机制`)
      return
    }
  }

  // 同步其他视频
  availableCameras.forEach(camera => {
    if (camera === referenceCamera) return

    const video = videoRefs.value[camera]?.[primaryBuffer]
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
      syncState.syncDrifts[camera] = drift

      if (import.meta.env?.DEV) {
        debugLog(`同步: ${camera} buffer=${primaryBuffer} 偏差=${drift.toFixed(3)}s -> ${referenceTime.toFixed(2)}s`)
      }
    } else {
      syncState.syncDrifts[camera] = 0
    }
  })

  syncState.lastSyncTime = Date.now()
}



// ===================== 播放控制 =====================

// 播放/暂停切换
const togglePlay = async () => {
  if (playbackState.isPlaying) {
    pauseAllVideos()
  } else {
    await playAllVideos()
  }
}

// 播放所有视频（真双缓冲版本）
const playAllVideos = async () => {
  if (!playbackState.canPlay) return

  debugLog('开始播放所有视频')

  const primaryBuffer = getCurrentPlayingBuffer()
  const currentSegmentIndex = bufferState.bufferContent[primaryBuffer].segmentIndex
  const availableCameras = getAvailableCamerasForBuffer(currentSegmentIndex, primaryBuffer)
  const playPromises: Promise<void>[] = []

  availableCameras.forEach(camera => {
    const video = videoRefs.value[camera]?.[primaryBuffer]
    if (video && videoAvailability[camera][primaryBuffer]) {
      playPromises.push(
        video.play()
          .then(() => {
            debugLog(`播放成功: ${camera} buffer=${primaryBuffer}`)
          })
          .catch(err => {
            console.error(`播放失败: ${camera} buffer=${primaryBuffer}`, err)
          })
      )
    }
  })

  await Promise.all(playPromises)

  playbackState.isPlaying = true
  bufferState.bufferContent[primaryBuffer].isPlaying = true
  startTimeUpdater()
  startSyncTimer()

  debugLog('所有视频播放开始')
}

// 暂停所有视频（真双缓冲版本）
const pauseAllVideos = async () => {
  debugLog('暂停所有视频')

  const pausePromises: Promise<void>[] = []

  // 暂停所有缓冲区的视频
  CAMERAS.forEach(camera => {
    [0, 1].forEach(bufferIndex => {
      const video = videoRefs.value[camera]?.[bufferIndex]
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

  playbackState.isPlaying = false
  bufferState.bufferContent[0].isPlaying = false
  bufferState.bufferContent[1].isPlaying = false
  stopTimeUpdater()
  stopSyncTimer()

  debugLog('所有视频已暂停')
}

// 停止播放
const stopPlayback = () => {
  debugLog('停止播放')

  pauseAllVideos()

  // 重置状态
  playbackState.currentTime = 0
  playbackState.currentSegmentIndex = 0
  playbackState.isPlaying = false
  playbackState.canPlay = false

  // 同步更新v-model绑定的ref
  globalTime.value = 0

  // 清理所有视频源
  CAMERAS.forEach(camera => {
    videoRefs.value[camera]?.forEach((video) => {
      if (video) {
        video.pause()
        video.removeAttribute('src')
        video.load()
      }
    })
    // 重置可用性状态
    videoAvailability[camera] = [false, false]
  })

  debugLog('播放器已停止')
}


// 跳转播放（真双缓冲版本）
const onSeek = async (time: number) => {
  debugLog(`跳转到: ${time.toFixed(2)}s`)

  const wasPlaying = playbackState.isPlaying

  if (wasPlaying) {
    await pauseAllVideos()
  }

  // 找到对应的段和段内时间
  let targetSegmentIndex = 0
  let segmentTime = time

  for (let i = 0; i < segmentStartTimes.value.length; i++) {
    if (i === segmentStartTimes.value.length - 1 || time < segmentStartTimes.value[i + 1]) {
      targetSegmentIndex = i
      segmentTime = time - segmentStartTimes.value[i]
      break
    }
  }

  // 重置双缓冲状态并加载目标段
  const primaryBuffer = 0 // 重置为主缓冲区
  bufferState.primaryBuffer = primaryBuffer
  bufferState.secondaryBuffer = 1
  bufferState.bufferContent[primaryBuffer] = {
    segmentIndex: targetSegmentIndex,
    isLoaded: false,
    isPlaying: false
  }
  bufferState.bufferContent[1] = {
    segmentIndex: -1,
    isLoaded: false,
    isPlaying: false
  }

  // 重置显示状态
  CAMERAS.forEach(camera => {
    activeBufferIndex[camera] = primaryBuffer
  })

  // 清理所有缓冲区
  CAMERAS.forEach(camera => {
    [0, 1].forEach(bufferIndex => {
      const video = videoRefs.value[camera]?.[bufferIndex]
      if (video) {
        video.pause()
        video.removeAttribute('src')
        video.load()
        videoAvailability[camera][bufferIndex] = false
      }
    })
  })

  await nextTick()

  // 加载目标段到主缓冲区
  await loadSegment(targetSegmentIndex, primaryBuffer)
  bufferState.bufferContent[primaryBuffer].isLoaded = true

  // 设置所有视频的时间
  const availableCameras = getAvailableCamerasForBuffer(targetSegmentIndex, primaryBuffer)
  availableCameras.forEach(camera => {
    const video = videoRefs.value[camera]?.[primaryBuffer]
    if (video && videoAvailability[camera][primaryBuffer]) {
      video.currentTime = segmentTime
    }
  })

  // 同时更新内部状态和v-model绑定的ref
  playbackState.currentTime = time
  playbackState.currentSegmentIndex = targetSegmentIndex
  globalTime.value = time

  // 恢复播放
  if (wasPlaying && playbackState.canPlay) {
    await playAllVideos()
    bufferState.bufferContent[primaryBuffer].isPlaying = true
  }

  debugLog(`跳转完成: 段${targetSegmentIndex}, 时间${segmentTime.toFixed(2)}s`)
}

// 进度条输入事件（用户拖拽时）
const onProgressInput = (value: number) => {
  progressBarState.isDragging = true
  progressBarState.lastUserInteraction = Date.now()
  debugLog(`用户拖拽进度条到: ${value.toFixed(2)}s`)
}

// 进度条改变事件（用户释放时）
const onSeekComplete = (value: number) => {
  progressBarState.isDragging = false
  progressBarState.lastUserInteraction = Date.now()
  onSeek(value)
}

// 改变播放速率（双缓冲版本）
const onPlaybackRateChange = (rate: number) => {
  // 同时更新内部状态和v-model绑定的ref
  playbackState.playbackRate = rate
  playbackRate.value = rate

  CAMERAS.forEach(camera => {
    videoRefs.value[camera]?.forEach((video) => {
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
      playbackState.canPlay = false
      playbackState.isPlaying = false
      playbackState.currentTime = 0
      playbackState.currentSegmentIndex = 0
      globalTime.value = 0

      // 重置缓冲区状态
      bufferState.primaryBuffer = 0
      bufferState.secondaryBuffer = 1
      bufferState.bufferContent[0] = { segmentIndex: -1, isLoaded: false, isPlaying: false }
      bufferState.bufferContent[1] = { segmentIndex: -1, isLoaded: false, isPlaying: false }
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