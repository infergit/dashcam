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

        <!-- 简化视频容器 -->
        <div class="video-wrapper" v-show="isVideoAvailable(view.position)">
          <video
            :ref="el => setVideoRef(el, view.position)"
            class="video-player active"
            preload="auto"
            playsinline
            webkit-playsinline
            :muted="view.position !== 'front'"
            @loadedmetadata="onVideoLoaded(view.position)"
            @timeupdate="onTimeUpdate($event, view.position)"
            @ended="onVideoEnded(view.position)"
            @error="onVideoError(view.position, $event)"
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
            @change="onSeek"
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
const SYNC_THRESHOLD = 0.1 // 同步阈值（秒）
const SYNC_INTERVAL = 50 // 同步检查间隔（毫秒）
const PRELOAD_TIME = 3 // 提前3秒预加载下一段
const TIME_UPDATE_INTERVAL = 50 // 时间更新间隔（毫秒）

// ===================== 新的响应式状态 =====================
const views = reactive<ViewConfig[]>([
  { position: 'front', label: '前方' },
  { position: 'back', label: '后方' },
  { position: 'left', label: '左侧' },
  { position: 'right', label: '右侧' }
])

// 简化的视频引用
const videoRefs = ref<Record<CameraPosition, HTMLVideoElement | null>>({
  front: null,
  back: null,
  left: null,
  right: null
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

// 视频可用性
const videoAvailability = reactive<Record<CameraPosition, boolean>>({
  front: false,
  back: false,
  left: false,
  right: false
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

// 预加载状态
const preloadState = reactive({
  nextSegmentIndex: -1,
  isPreloading: false
})

// ===================== 可写的响应式引用 =====================
// 这些需要支持v-model，所以使用ref而不是computed
const globalTime = ref(0)
const playbackRate = ref(1)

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

// 设置视频引用
const setVideoRef = (el: HTMLVideoElement | null, position: string) => {
  if (el) {
    const cam = position as CameraPosition
    videoRefs.value[cam] = el
  }
}

// 检查视频是否可用
const isVideoAvailable = (position: string): boolean => {
  const cam = position as CameraPosition
  const segment = segments.value[playbackState.currentSegmentIndex]
  return segment ? !!segment.video_files[cam] : false
}

// 格式化时间
const formatTime = (seconds: number): string => {
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
}

// 构建视频URL
const buildVideoUrl = (camera: CameraPosition, segmentIndex: number): string => {
  if (!props.event?.id) return ''
  return `/api/events/${props.event.id}/videos/${camera}?segment=${segmentIndex}`
}

// 获取当前段的可用摄像头
const getAvailableCameras = (segmentIndex: number): CameraPosition[] => {
  const segment = segments.value[segmentIndex]
  if (!segment) return []

  return CAMERAS.filter(camera => !!segment.video_files[camera])
}

// 加载事件详情
const loadEventDetail = async () => {
  if (!props.event?.id) return

  try {
    console.log('开始加载事件:', props.event.id)

    // 停止当前播放
    stopPlayback()

    // 获取事件详情
    eventDetail.value = await eventApi.getEvent(props.event.id)
    segments.value = eventDetail.value.segments || []

    if (segments.value.length === 0) {
      console.warn('没有视频段')
      return
    }

    console.log(`加载了 ${segments.value.length} 个视频段`)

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

    // 同步更新v-model绑定的ref
    globalTime.value = 0
    playbackRate.value = 1

    // 重置预加载状态
    preloadState.nextSegmentIndex = -1
    preloadState.isPreloading = false

    // 等待DOM更新
    await nextTick()

    // 加载第一段
    await loadSegment(0)

  } catch (error) {
    console.error('加载事件详情失败:', error)
  }
}

// 加载指定段
const loadSegment = async (segmentIndex: number): Promise<void> => {
  const segment = segments.value[segmentIndex]
  if (!segment) {
    console.warn(`段${segmentIndex}不存在`)
    return
  }

  console.log(`开始加载段${segmentIndex}`)

  const loadPromises: Promise<void>[] = []

  // 重置所有摄像头可用性
  CAMERAS.forEach(camera => {
    videoAvailability[camera] = false
  })

  // 加载所有可用的摄像头视频
  CAMERAS.forEach(camera => {
    const video = videoRefs.value[camera]
    if (video && segment.video_files[camera]) {
      const url = buildVideoUrl(camera, segmentIndex)
      loadPromises.push(loadVideo(video, url, camera))
    }
  })

  await Promise.all(loadPromises)

  // 检查是否有可用视频
  const availableCameras = CAMERAS.filter(cam => videoAvailability[cam])
  console.log(`段${segmentIndex} 加载完成, 可用摄像头: [${availableCameras.join(', ')}]`)

  playbackState.canPlay = availableCameras.length > 0

  if (!playbackState.canPlay) {
    console.error(`段${segmentIndex} 没有可用的视频！`)
  }
}

// 加载单个视频
const loadVideo = (video: HTMLVideoElement, url: string, camera: CameraPosition): Promise<void> => {
  return new Promise((resolve) => {
    const onLoaded = () => {
      video.removeEventListener('loadeddata', onLoaded)
      video.removeEventListener('error', onError)
      videoAvailability[camera] = true
      video.playbackRate = playbackState.playbackRate
      console.log(`视频加载成功: ${camera}`)
      resolve()
    }

    const onError = () => {
      video.removeEventListener('loadeddata', onLoaded)
      video.removeEventListener('error', onError)
      videoAvailability[camera] = false
      console.error(`视频加载失败: ${camera} - ${url}`)
      resolve()
    }

    if (!url) {
      console.error(`空的URL: ${camera}`)
      videoAvailability[camera] = false
      resolve()
      return
    }

    video.addEventListener('loadeddata', onLoaded, { once: true })
    video.addEventListener('error', onError, { once: true })

    if (video.src !== url) {
      video.src = url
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

// 更新全局时间
const updateGlobalTime = () => {
  // 从可用的视频中获取时间
  const availableCameras = getAvailableCameras(playbackState.currentSegmentIndex)
  if (availableCameras.length === 0) return

  // 优先使用front摄像头，其次是其他摄像头
  let referenceCamera = availableCameras.includes('front') ? 'front' : availableCameras[0]
  const video = videoRefs.value[referenceCamera]

  if (video && video.readyState >= 2 && !video.paused) {
    const segmentTime = video.currentTime
    const segmentStart = segmentStartTimes.value[playbackState.currentSegmentIndex] || 0
    const newGlobalTime = segmentStart + segmentTime

    // 同时更新内部状态和v-model绑定的ref
    playbackState.currentTime = newGlobalTime
    globalTime.value = newGlobalTime

    // 检查是否需要预加载下一段
    checkPreload(segmentTime)

    // 检查是否需要切换段
    checkSegmentEnd(segmentTime)
  }
}

// 检查预加载
const checkPreload = (segmentTime: number) => {
  const currentSegment = segments.value[playbackState.currentSegmentIndex]
  if (!currentSegment || preloadState.isPreloading) return

  const timeLeft = currentSegment.duration - segmentTime
  if (timeLeft <= PRELOAD_TIME) {
    preloadNextSegment()
  }
}

// 检查段结束
const checkSegmentEnd = (segmentTime: number) => {
  const currentSegment = segments.value[playbackState.currentSegmentIndex]
  if (!currentSegment) return

  // 如果当前段即将结束，准备切换
  if (segmentTime >= currentSegment.duration - 0.1) {
    switchToNextSegment()
  }
}

// 视频加载完成事件
const onVideoLoaded = (camera: CameraPosition) => {
  const video = videoRefs.value[camera]
  if (video) {
    video.currentTime = 0
    video.playbackRate = playbackState.playbackRate
  }
}

// 视频错误事件
const onVideoError = (camera: CameraPosition, event: Event) => {
  console.error(`视频错误: ${camera}`, event)
  videoAvailability[camera] = false
}

// 视频timeupdate事件（用于备份）
const onTimeUpdate = (event: Event, camera: CameraPosition) => {
  // 这个事件现在只用作备份，主要的时间更新由定时器驱动
}

// 视频结束事件
const onVideoEnded = (camera: CameraPosition) => {
  // 如果所有可用视频都结束了，切换到下一段
  const availableCameras = getAvailableCameras(playbackState.currentSegmentIndex)
  const endedCount = availableCameras.filter(cam => {
    const video = videoRefs.value[cam]
    return video && video.ended
  }).length

  if (endedCount === availableCameras.length) {
    switchToNextSegment()
  }
}


// ===================== 无缝段切换机制 =====================

// 预加载下一段
const preloadNextSegment = async () => {
  const nextIndex = playbackState.currentSegmentIndex + 1
  if (nextIndex >= segments.value.length || preloadState.isPreloading) return

  preloadState.isPreloading = true
  preloadState.nextSegmentIndex = nextIndex

  console.log(`预加载段${nextIndex}`)

  try {
    // 预加载下一段的视频URL，但不立即设置
    const nextSegment = segments.value[nextIndex]
    if (nextSegment) {
      CAMERAS.forEach(camera => {
        if (nextSegment.video_files[camera]) {
          const url = buildVideoUrl(camera, nextIndex)
          // 可以在这里做一些预加载工作，比如预取数据
          console.log(`预加载 URL: ${camera} -> ${url}`)
        }
      })
    }

    console.log(`预加载段${nextIndex}完成`)
  } catch (error) {
    console.error(`预加载段${nextIndex}失败:`, error)
  } finally {
    preloadState.isPreloading = false
  }
}

// 切换到下一段
const switchToNextSegment = async () => {
  const nextIndex = playbackState.currentSegmentIndex + 1
  if (nextIndex >= segments.value.length) {
    // 播放结束
    stopPlayback()
    return
  }

  console.log(`开始切换到段${nextIndex}`)

  const wasPlaying = playbackState.isPlaying

  try {
    // 暂停所有视频
    if (wasPlaying) {
      await pauseAllVideos()
    }

    // 更新段索引
    playbackState.currentSegmentIndex = nextIndex

    // 重置预加载状态
    preloadState.nextSegmentIndex = -1
    preloadState.isPreloading = false

    // 加载新段
    await loadSegment(nextIndex)

    // 如果之前在播放，继续播放
    if (wasPlaying && playbackState.canPlay) {
      await playAllVideos()
    }

    console.log(`段切换完成: 段${nextIndex}`)
  } catch (error) {
    console.error('段切换失败:', error)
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

// 同步所有视频
const syncAllVideos = () => {
  const availableCameras = getAvailableCameras(playbackState.currentSegmentIndex)
  if (availableCameras.length === 0) return

  // 找到参考时间（优先使用front）
  let referenceTime = 0
  let referenceCamera = availableCameras.includes('front') ? 'front' : availableCameras[0]
  const referenceVideo = videoRefs.value[referenceCamera]

  if (referenceVideo && referenceVideo.readyState >= 2) {
    referenceTime = referenceVideo.currentTime
  } else {
    return // 没有可用的参考视频
  }

  // 同步其他视频
  availableCameras.forEach(camera => {
    if (camera === referenceCamera) return

    const video = videoRefs.value[camera]
    if (!video || video.readyState < 2) return

    const drift = Math.abs(video.currentTime - referenceTime)
    if (drift > SYNC_THRESHOLD) {
      video.currentTime = referenceTime
      syncState.syncDrifts[camera] = drift

      if (import.meta.env.DEV) {
        console.log(`同步: ${camera} 偏差=${drift.toFixed(3)}s -> ${referenceTime.toFixed(2)}s`)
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

// 播放所有视频
const playAllVideos = async () => {
  if (!playbackState.canPlay) return

  console.log('开始播放所有视频')

  const availableCameras = getAvailableCameras(playbackState.currentSegmentIndex)
  const playPromises: Promise<void>[] = []

  availableCameras.forEach(camera => {
    const video = videoRefs.value[camera]
    if (video && videoAvailability[camera]) {
      playPromises.push(
        video.play()
          .then(() => {
            console.log(`播放成功: ${camera}`)
          })
          .catch(err => {
            console.error(`播放失败: ${camera}`, err)
          })
      )
    }
  })

  await Promise.all(playPromises)

  playbackState.isPlaying = true
  startTimeUpdater()
  startSyncTimer()

  console.log('所有视频播放开始')
}

// 暂停所有视频
const pauseAllVideos = async () => {
  console.log('暂停所有视频')

  const pausePromises: Promise<void>[] = []

  CAMERAS.forEach(camera => {
    const video = videoRefs.value[camera]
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

  await Promise.all(pausePromises)

  playbackState.isPlaying = false
  stopTimeUpdater()
  stopSyncTimer()

  console.log('所有视频已暂停')
}

// 停止播放
const stopPlayback = () => {
  console.log('停止播放')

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
    const video = videoRefs.value[camera]
    if (video) {
      video.src = ''
      video.load()
      videoAvailability[camera] = false
    }
  })

  console.log('播放器已停止')
}


// 跳转播放
const onSeek = async (time: number) => {
  console.log(`跳转到: ${time.toFixed(2)}s`)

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

  // 如果需要切换段
  if (targetSegmentIndex !== playbackState.currentSegmentIndex) {
    playbackState.currentSegmentIndex = targetSegmentIndex
    await loadSegment(targetSegmentIndex)
  }

  // 设置所有视频的时间
  await nextTick()

  const availableCameras = getAvailableCameras(targetSegmentIndex)
  availableCameras.forEach(camera => {
    const video = videoRefs.value[camera]
    if (video && videoAvailability[camera]) {
      video.currentTime = segmentTime
    }
  })

  // 同时更新内部状态和v-model绑定的ref
  playbackState.currentTime = time
  globalTime.value = time

  // 恢复播放
  if (wasPlaying && playbackState.canPlay) {
    await playAllVideos()
  }

  console.log(`跳转完成: 段${targetSegmentIndex}, 时间${segmentTime.toFixed(2)}s`)
}

// 改变播放速率
const onPlaybackRateChange = (rate: number) => {
  // 同时更新内部状态和v-model绑定的ref
  playbackState.playbackRate = rate
  playbackRate.value = rate

  CAMERAS.forEach(camera => {
    const video = videoRefs.value[camera]
    if (video) {
      video.playbackRate = rate
    }
  })

  console.log(`播放速率已更改: ${rate}x`)
}

// ===================== 生命周期 =====================
watch(() => props.event, async (newEvent, oldEvent) => {
  if (newEvent && newEvent !== oldEvent) {
    console.log('事件变更，重新加载:', newEvent)
    try {
      await loadEventDetail()
    } catch (error) {
      console.error('加载事件详情失败:', error)
      // 重置状态
      playbackState.canPlay = false
      playbackState.isPlaying = false
      playbackState.currentTime = 0
      globalTime.value = 0
    }
  }
}, { immediate: true })

onMounted(() => {
  console.log('播放器组件已挂载')

  // 键盘快捷键
  const handleKeydown = (e: KeyboardEvent) => {
    if (e.code === 'Space') {
      e.preventDefault()
      togglePlay()
    }
  }

  document.addEventListener('keydown', handleKeydown)

  onUnmounted(() => {
    console.log('播放器组件即将卸载')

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
  transition: opacity 0.3s ease;
  pointer-events: none;
}

.video-player.active {
  opacity: 1;
  pointer-events: auto;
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