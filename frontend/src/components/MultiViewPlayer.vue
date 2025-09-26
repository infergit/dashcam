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

        <!-- 视频容器，使用双缓冲切换 -->
        <div class="video-wrapper" v-show="isVideoAvailable(view.position)">
          <!-- 主播放器 -->
          <video
            :ref="el => setVideoRef(el, view.position, 0)"
            class="video-player"
            :class="{ 'active': activeBufferIndex[view.position] === 0 }"
            preload="auto"
            playsinline
            webkit-playsinline
            :muted="view.position !== 'front'"
            @loadedmetadata="onVideoLoaded(view.position, 0)"
            @timeupdate="onTimeUpdate($event, view.position)"
            @ended="onVideoEnded(view.position)"
            @error="(e) => onVideoError(view.position, 0, e)"
          ></video>

          <!-- 缓冲播放器 -->
          <video
            :ref="el => setVideoRef(el, view.position, 1)"
            class="video-player"
            :class="{ 'active': activeBufferIndex[view.position] === 1 }"
            preload="auto"
            playsinline
            webkit-playsinline
            :muted="view.position !== 'front'"
            @loadedmetadata="onVideoLoaded(view.position, 1)"
            @error="(e) => onVideoError(view.position, 1, e)"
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
type VideoRefs = Record<CameraPosition, HTMLVideoElement[]>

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
const PRELOAD_TIME = 5 // 提前5秒预加载下一段
const SYNC_THRESHOLD = 0.05 // 同步阈值（秒）
const SYNC_INTERVAL = 100 // 同步检查间隔（毫秒）
const TRANSITION_DELAY = 50 // 切换延迟（毫秒）

// ===================== 响应式状态 =====================
const views = reactive<ViewConfig[]>([
  { position: 'front', label: '前方' },
  { position: 'back', label: '后方' },
  { position: 'left', label: '左侧' },
  { position: 'right', label: '右侧' }
])

// 视频引用
const videoRefs = ref<VideoRefs>({
  front: [],
  back: [],
  left: [],
  right: []
})

// 播放状态
const isPlaying = ref(false)
const canPlay = ref(false)
const playbackRate = ref(1)
const globalTime = ref(0)
const totalDuration = ref(0)

// 段落管理
const eventDetail = ref<EventDetail | null>(null)
const segments = ref<VideoSegment[]>([])
const currentSegmentIndex = ref(0)
const segmentStartTimes = ref<number[]>([])

// 双缓冲管理
const activeBufferIndex = reactive<Record<CameraPosition, number>>({
  front: 0,
  back: 0,
  left: 0,
  right: 0
})

// 视频可用性追踪
const videoAvailability = reactive<Record<CameraPosition, boolean[]>>({
  front: [false, false],
  back: [false, false],
  left: [false, false],
  right: [false, false]
})

// 预加载状态
const preloadState = reactive({
  isPreloading: false,
  nextSegmentIndex: -1,
  preloadedCameras: new Set<CameraPosition>()
})

// 同步控制
let syncInterval: number | null = null
let masterCamera: CameraPosition = 'front'
let isTransitioning = ref(false)

// ===================== 计算属性 =====================
const segmentMarks = computed(() => {
  const marks: Record<number, string> = {}
  segmentStartTimes.value.forEach((time, index) => {
    if (index > 0) {
      marks[time] = `段${index + 1}`
    }
  })
  return marks
})

// ===================== 方法 =====================

// 动态选择主摄像头
const selectMasterCamera = (segmentIndex: number): CameraPosition => {
  if (!segments.value[segmentIndex]) return 'front'

  const segment = segments.value[segmentIndex]
  // 优先级：front > back > left > right
  const priorities: CameraPosition[] = ['front', 'back', 'left', 'right']

  for (const camera of priorities) {
    if (segment.video_files[camera]) {
      return camera
    }
  }

  return 'front' // 默认fallback
}

// 设置视频引用
const setVideoRef = (el: any, position: string, bufferIndex: number) => {
  if (el instanceof HTMLVideoElement) {
    const cam = position as CameraPosition
    if (!videoRefs.value[cam]) {
      videoRefs.value[cam] = []
    }
    videoRefs.value[cam][bufferIndex] = el
  }
}

// 检查视频是否可用
const isVideoAvailable = (position: string): boolean => {
  const cam = position as CameraPosition
  if (!segments.value[currentSegmentIndex.value]) return false
  return !!segments.value[currentSegmentIndex.value].video_files[cam]
}

// 格式化时间
const formatTime = (seconds: number): string => {
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
}

// 构建视频URL
const buildVideoUrl = (camera: CameraPosition, segmentIndex: number): string => {
  if (!props.event?.id) {
    console.warn(`buildVideoUrl: event.id is missing`, { event: props.event, camera, segmentIndex })
    return ''
  }
  const url = `/api/events/${props.event.id}/videos/${camera}?segment=${segmentIndex}`
  if (import.meta.env.DEV) {
    console.log(`buildVideoUrl: ${camera} segment=${segmentIndex} -> ${url}`)
  }
  return url
}

// 加载事件详情
const loadEventDetail = async () => {
  if (!props.event?.id) return

  try {
    // 停止当前播放
    stopPlayback()

    // 获取事件详情
    eventDetail.value = await eventApi.getEvent(props.event.id)
    segments.value = eventDetail.value.segments || []

    if (segments.value.length === 0) {
      console.warn('没有视频段')
      return
    }

    // 计算段开始时间和总时长
    let accumTime = 0
    segmentStartTimes.value = []
    segments.value.forEach(segment => {
      segmentStartTimes.value.push(accumTime)
      accumTime += segment.duration
    })
    totalDuration.value = accumTime

    // 重置状态
    currentSegmentIndex.value = 0
    globalTime.value = 0
    preloadState.isPreloading = false
    preloadState.nextSegmentIndex = -1
    preloadState.preloadedCameras.clear()

    // 确定主摄像头（选择第一个有视频的）
    masterCamera = selectMasterCamera(0)

    // 等待DOM更新
    await nextTick()

    // 加载第一段
    await loadSegment(0, 0)

  } catch (error) {
    console.error('加载事件详情失败:', error)
  }
}

// 加载指定段
const loadSegment = async (segmentIndex: number, bufferIndex: number): Promise<void> => {
  if (!segments.value[segmentIndex]) return

  const segment = segments.value[segmentIndex]
  const loadPromises: Promise<void>[] = []

  CAMERAS.forEach(camera => {
    if (segment.video_files[camera]) {
      const video = videoRefs.value[camera]?.[bufferIndex]
      if (video) {
        const url = buildVideoUrl(camera, segmentIndex)
        loadPromises.push(loadVideo(video, url, camera, bufferIndex))
      }
    } else {
      // 标记为不可用
      videoAvailability[camera][bufferIndex] = false
    }
  })

  await Promise.all(loadPromises)
  
  // 至少有一个视频加载成功才能播放
  const hasAnyVideo = CAMERAS.some(cam => 
    segment.video_files[cam] && videoAvailability[cam][bufferIndex]
  )
  
  if (bufferIndex === activeBufferIndex[masterCamera]) {
    canPlay.value = hasAnyVideo
  }
}

// 加载单个视频
const loadVideo = (video: HTMLVideoElement, url: string, camera: CameraPosition, bufferIndex: number): Promise<void> => {
  return new Promise((resolve) => {
    let retryCount = 0
    const maxRetries = 3
    const retryDelay = 1000

    const attemptLoad = () => {
      const onLoaded = () => {
        cleanup()
        videoAvailability[camera][bufferIndex] = true
        console.log(`视频加载成功: ${camera} buffer=${bufferIndex}`)
        resolve()
      }

      const onError = (event: Event) => {
        cleanup()
        retryCount++

        // 获取详细错误信息
        const errorInfo = {
          url: video.src,
          readyState: video.readyState,
          networkState: video.networkState,
          error: video.error ? {
            code: video.error.code,
            message: video.error.message
          } : null
        }

        if (retryCount < maxRetries) {
          console.warn(`视频加载失败 ${camera} buffer=${bufferIndex}, 第${retryCount}次重试...`, errorInfo)
          setTimeout(attemptLoad, retryDelay * retryCount)
        } else {
          videoAvailability[camera][bufferIndex] = false
          console.error(`视频加载最终失败: ${camera} buffer=${bufferIndex}`, errorInfo, event)
          resolve()
        }
      }

      const onTimeout = () => {
        cleanup()
        console.warn(`视频加载超时: ${camera} buffer=${bufferIndex}`)
        onError(new Event('timeout'))
      }

      const cleanup = () => {
        video.removeEventListener('loadeddata', onLoaded)
        video.removeEventListener('error', onError)
        video.removeEventListener('canplaythrough', onLoaded)
        clearTimeout(timeoutId)
      }

      // 设置超时
      const timeoutId = setTimeout(onTimeout, 15000) // 15秒超时

      video.addEventListener('loadeddata', onLoaded, { once: true })
      video.addEventListener('canplaythrough', onLoaded, { once: true })
      video.addEventListener('error', onError, { once: true })

      // 设置视频源
      if (!url) {
        console.error(`loadVideo: empty URL for ${camera} buffer=${bufferIndex}`)
        videoAvailability[camera][bufferIndex] = false
        resolve()
        return
      }

      if (video.src !== url) {
        if (import.meta.env.DEV) {
          console.log(`loadVideo: setting src ${camera} buffer=${bufferIndex} -> ${url}`)
        }
        video.src = url
        video.load()
      }

      // 设置播放速率
      video.playbackRate = playbackRate.value
    }

    attemptLoad()
  })
}

// 视频加载完成事件
const onVideoLoaded = (camera: CameraPosition, bufferIndex: number) => {
  const video = videoRefs.value[camera]?.[bufferIndex]
  if (video) {
    // 设置初始时间和速率
    video.currentTime = 0
    video.playbackRate = playbackRate.value
  }
}

// 视频加载错误（HTML error事件处理）
const onVideoError = (camera: CameraPosition, bufferIndex: number, event?: Event) => {
  // 获取具体错误信息
  const video = videoRefs.value[camera]?.[bufferIndex]
  let errorDetails = 'Unknown error'

  if (video && video.error) {
    const errorCode = video.error.code
    const errorMessage = video.error.message

    switch (errorCode) {
      case MediaError.MEDIA_ERR_ABORTED:
        errorDetails = 'Video loading aborted'
        break
      case MediaError.MEDIA_ERR_NETWORK:
        errorDetails = 'Network error occurred'
        break
      case MediaError.MEDIA_ERR_DECODE:
        errorDetails = 'Video decode error'
        break
      case MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED:
        errorDetails = 'Video format not supported'
        break
      default:
        errorDetails = `Error code: ${errorCode}, message: ${errorMessage}`
    }
  }

  // 只在开发环境打印详细错误，避免生产环境日志污染
  if (import.meta.env.DEV) {
    console.warn(`[HTML Error Event] ${camera} buffer=${bufferIndex}: ${errorDetails}`, {
      video: video,
      src: video?.src,
      readyState: video?.readyState,
      networkState: video?.networkState,
      event
    })
  }

  // 注意：不在这里设置videoAvailability[camera][bufferIndex] = false
  // 因为loadVideo函数中的重试机制会处理这个
}

// 时间更新事件（仅主摄像头触发）
const onTimeUpdate = (event: Event, camera: CameraPosition) => {
  // 调试信息：记录所有摄像头的时间更新
  if (import.meta.env.DEV && camera === masterCamera) {
    const video = event.target as HTMLVideoElement
    console.log(`timeUpdate: ${camera} segment=${currentSegmentIndex.value} time=${video.currentTime.toFixed(2)} master=${masterCamera} playing=${isPlaying.value} transitioning=${isTransitioning.value}`)
  }

  if (camera !== masterCamera || !isPlaying.value || isTransitioning.value) return

  const video = event.target as HTMLVideoElement
  const segmentTime = video.currentTime
  const segmentStart = segmentStartTimes.value[currentSegmentIndex.value] || 0

  // 更新全局时间
  const newGlobalTime = segmentStart + segmentTime
  globalTime.value = newGlobalTime

  if (import.meta.env.DEV) {
    console.log(`globalTime updated: ${newGlobalTime.toFixed(2)} (segment=${currentSegmentIndex.value}, segmentTime=${segmentTime.toFixed(2)})`)
  }

  // 检查是否需要预加载下一段（多重检查机制）
  const segmentDuration = segments.value[currentSegmentIndex.value]?.duration || 0
  const shouldPreload = segmentDuration - segmentTime <= PRELOAD_TIME && !preloadState.isPreloading

  if (shouldPreload) {
    preloadNextSegment()
  }

  // 备份检查机制：如果主摄像头卡顿，使用其他摄像头的时间
  if (!video || video.readyState < 2) {
    const backupCamera = CAMERAS.find(cam => {
      if (cam === masterCamera) return false
      const backupVideo = videoRefs.value[cam]?.[activeBufferIndex[cam]]
      return backupVideo && videoAvailability[cam][activeBufferIndex[cam]] && backupVideo.readyState >= 2
    })

    if (backupCamera) {
      const backupVideo = videoRefs.value[backupCamera][activeBufferIndex[backupCamera]]
      if (backupVideo) {
        const backupTime = backupVideo.currentTime
        const backupGlobalTime = segmentStart + backupTime
        globalTime.value = backupGlobalTime

        if (import.meta.env.DEV) {
          console.log(`使用备份时间源: ${backupCamera} time=${backupTime.toFixed(2)} globalTime=${backupGlobalTime.toFixed(2)}`)
        }

        syncOtherCameras(backupTime)
        return
      }
    } else {
      // 如果主摄像头和备份都不可用，尝试强制刷新主摄像头
      if (import.meta.env.DEV) {
        console.warn(`主摄像头 ${masterCamera} 不可用且无备份摄像头，尝试重新选择主摄像头`)
      }
      const newMaster = selectMasterCamera(currentSegmentIndex.value)
      if (newMaster !== masterCamera) {
        masterCamera = newMaster
        console.log(`紧急切换主摄像头: ${masterCamera}`)
      }
    }
  }

  // 同步其他摄像头
  syncOtherCameras(segmentTime)
}

// 同步其他摄像头
const syncOtherCameras = (targetTime: number) => {
  if (isTransitioning.value) return

  const bufferIndex = activeBufferIndex[masterCamera]

  CAMERAS.forEach(camera => {
    if (camera === masterCamera) return

    const video = videoRefs.value[camera]?.[bufferIndex]
    if (!video || !videoAvailability[camera][bufferIndex]) return

    const drift = Math.abs(video.currentTime - targetTime)
    if (drift > SYNC_THRESHOLD) {
      // 使用更平滑的同步方式
      if (drift > 0.5) {
        // 偏差太大，直接跳转
        video.currentTime = targetTime
      } else {
        // 小偏差，调整播放速度来平滑同步
        const adjustedRate = playbackRate.value * (drift > 0 ? 1.05 : 0.95)
        video.playbackRate = Math.max(0.1, Math.min(4, adjustedRate))

        // 2秒后恢复正常速度
        setTimeout(() => {
          if (video.playbackRate !== playbackRate.value) {
            video.playbackRate = playbackRate.value
          }
        }, 2000)
      }
    }
  })
}

// 预加载下一段
const preloadNextSegment = async () => {
  const nextIndex = currentSegmentIndex.value + 1
  if (nextIndex >= segments.value.length || preloadState.isPreloading) return

  preloadState.isPreloading = true
  preloadState.nextSegmentIndex = nextIndex
  preloadState.preloadedCameras.clear()

  // 使用非活动缓冲区预加载
  const nextBufferIndex = activeBufferIndex[masterCamera] === 0 ? 1 : 0

  try {
    await loadSegment(nextIndex, nextBufferIndex)

    // 标记预加载完成的摄像头
    CAMERAS.forEach(camera => {
      if (videoAvailability[camera][nextBufferIndex]) {
        preloadState.preloadedCameras.add(camera)
      }
    })

    console.log(`预加载段 ${nextIndex + 1} 完成`)

    // 备份预加载：如果时间充裕，预加载再下一段
    const nextNextIndex = nextIndex + 1
    if (nextNextIndex < segments.value.length && !isPlaying.value) {
      // 只在暂停时进行备份预加载
      setTimeout(() => {
        if (!isPlaying.value && currentSegmentIndex.value === nextIndex - 1) {
          preloadSegmentInBackground(nextNextIndex)
        }
      }, 1000)
    }
  } catch (error) {
    console.error(`预加载段 ${nextIndex + 1} 失败:`, error)
    // 重试预加载
    setTimeout(() => {
      if (preloadState.nextSegmentIndex === nextIndex && currentSegmentIndex.value === nextIndex - 1) {
        preloadState.isPreloading = false
        preloadNextSegment()
      }
    }, 2000)
  }
}

// 后台预加载（不影响主预加载状态）
const preloadSegmentInBackground = async (segmentIndex: number) => {
  if (segmentIndex >= segments.value.length) return

  try {
    const bufferIndex = activeBufferIndex[masterCamera] === 0 ? 1 : 0
    await loadSegment(segmentIndex, bufferIndex)
    console.log(`后台预加载段 ${segmentIndex + 1} 完成`)
  } catch (error) {
    console.warn(`后台预加载段 ${segmentIndex + 1} 失败:`, error)
  }
}

// 视频结束事件
const onVideoEnded = async (camera: CameraPosition) => {
  if (camera !== masterCamera) return

  const nextIndex = currentSegmentIndex.value + 1
  
  if (nextIndex >= segments.value.length) {
    // 播放结束
    stopPlayback()
    return
  }

  // 切换到下一段
  await switchToNextSegment()
}

// 切换到下一段
const switchToNextSegment = async () => {
  const nextIndex = currentSegmentIndex.value + 1
  if (nextIndex >= segments.value.length) return

  isTransitioning.value = true
  const wasPlaying = isPlaying.value

  try {
    // 等待所有视频完全暂停
    if (wasPlaying) {
      await pauseAllVideosAndWait()
    }

    // 更新主摄像头选择
    const newMasterCamera = selectMasterCamera(nextIndex)
    const oldMasterCamera = masterCamera
    masterCamera = newMasterCamera

    if (import.meta.env.DEV) {
      console.log(`主摄像头切换: ${oldMasterCamera} -> ${newMasterCamera} (段${nextIndex})`)
    }

    // 切换缓冲区
    const nextBufferIndex = activeBufferIndex[masterCamera] === 0 ? 1 : 0

    // 如果下一段还没预加载，立即加载
    if (preloadState.nextSegmentIndex !== nextIndex) {
      await loadSegment(nextIndex, nextBufferIndex)
    }

    // 更新当前段索引
    currentSegmentIndex.value = nextIndex

    // 切换所有摄像头到新缓冲区
    await switchBuffers(nextBufferIndex)

    // 重置预加载状态
    preloadState.isPreloading = false
    preloadState.nextSegmentIndex = -1
    preloadState.preloadedCameras.clear()

    // 如果之前在播放，继续播放
    if (wasPlaying) {
      await playAllVideos()
    }
  } finally {
    isTransitioning.value = false
  }
}

// 切换缓冲区
const switchBuffers = async (newBufferIndex: number) => {
  // 同时切换所有摄像头
  const oldIndex = newBufferIndex === 0 ? 1 : 0

  // 先确保旧缓冲区完全停止
  const pausePromises = CAMERAS.map(camera => {
    const oldVideo = videoRefs.value[camera]?.[oldIndex]
    if (oldVideo && !oldVideo.paused) {
      return new Promise<void>(resolve => {
        const onPause = () => {
          oldVideo.removeEventListener('pause', onPause)
          resolve()
        }
        oldVideo.addEventListener('pause', onPause)
        oldVideo.pause()
        // 超时保护
        setTimeout(resolve, 100)
      })
    }
    return Promise.resolve()
  })

  await Promise.all(pausePromises)

  // 切换活动缓冲区
  CAMERAS.forEach(camera => {
    activeBufferIndex[camera] = newBufferIndex
  })

  await nextTick()

  // 延迟清理旧缓冲区（只清理不再需要的旧数据）
  setTimeout(() => {
    CAMERAS.forEach(camera => {
      const oldVideo = videoRefs.value[camera]?.[oldIndex]
      if (oldVideo) {
        // 只清理视频的播放缓存，不清理src（因为可能会重新使用）
        if (!oldVideo.paused) {
          oldVideo.pause()
        }
        // videoAvailability 保持不变，因为数据仍然有效
      }
    })
  }, 200)
}

// 播放/暂停切换
const togglePlay = async () => {
  if (isPlaying.value) {
    pauseAllVideos()
  } else {
    await playAllVideos()
  }
}

// 播放所有视频
const playAllVideos = async () => {
  if (!canPlay.value) return

  const playPromises: Promise<void>[] = []
  let successCount = 0

  CAMERAS.forEach(camera => {
    const bufferIndex = activeBufferIndex[camera]
    const video = videoRefs.value[camera]?.[bufferIndex]

    if (video && videoAvailability[camera][bufferIndex]) {
      playPromises.push(
        video.play()
          .then(() => {
            successCount++
            console.log(`播放成功: ${camera}`)
          })
          .catch(err => {
            console.error(`播放失败 ${camera}:`, err)
            // 尝试重新加载视频
            setTimeout(() => {
              if (video.readyState < 2) {
                const url = buildVideoUrl(camera, currentSegmentIndex.value)
                loadVideo(video, url, camera, bufferIndex)
              }
            }, 1000)
          })
      )
    }
  })

  await Promise.all(playPromises)

  // 只有至少一个视频成功才认为播放成功
  if (successCount > 0) {
    isPlaying.value = true
    startSyncInterval()
  } else {
    console.error('所有视频播放失败')
    canPlay.value = false
  }
}

// 暂停所有视频
const pauseAllVideos = () => {
  CAMERAS.forEach(camera => {
    const bufferIndex = activeBufferIndex[camera]
    const video = videoRefs.value[camera]?.[bufferIndex]
    if (video) {
      video.pause()
    }
  })

  isPlaying.value = false
  stopSyncInterval()
}

// 暂停所有视频并等待完成
const pauseAllVideosAndWait = async () => {
  const pausePromises: Promise<void>[] = []

  CAMERAS.forEach(camera => {
    const bufferIndex = activeBufferIndex[camera]
    const video = videoRefs.value[camera]?.[bufferIndex]
    if (video && !video.paused) {
      pausePromises.push(new Promise(resolve => {
        const onPause = () => {
          video.removeEventListener('pause', onPause)
          resolve()
        }
        video.addEventListener('pause', onPause)
        video.pause()
        // 超时保护
        setTimeout(resolve, 100)
      }))
    }
  })

  await Promise.all(pausePromises)
  isPlaying.value = false
  stopSyncInterval()
}

// 停止播放
const stopPlayback = () => {
  pauseAllVideos()
  globalTime.value = 0
  currentSegmentIndex.value = 0

  // 清理所有视频源（只在完全停止时清理）
  CAMERAS.forEach(camera => {
    videoRefs.value[camera]?.forEach((video, bufferIndex) => {
      if (video) {
        video.src = ''
        video.load()
        videoAvailability[camera][bufferIndex] = false
      }
    })
  })
}

// 开始同步定时器
const startSyncInterval = () => {
  stopSyncInterval()
  
  syncInterval = window.setInterval(() => {
    if (!isPlaying.value || isTransitioning.value) return

    const masterVideo = videoRefs.value[masterCamera]?.[activeBufferIndex[masterCamera]]
    if (!masterVideo) return

    syncOtherCameras(masterVideo.currentTime)
  }, SYNC_INTERVAL)
}

// 停止同步定时器
const stopSyncInterval = () => {
  if (syncInterval) {
    clearInterval(syncInterval)
    syncInterval = null
  }
}

// 跳转播放
const onSeek = async (time: number) => {
  isTransitioning.value = true
  const wasPlaying = isPlaying.value

  try {
    if (wasPlaying) {
      await pauseAllVideosAndWait()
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
    if (targetSegmentIndex !== currentSegmentIndex.value) {
      // 更新主摄像头
      masterCamera = selectMasterCamera(targetSegmentIndex)
      currentSegmentIndex.value = targetSegmentIndex

      // 使用非活动缓冲区加载新段，避免覆盖正在播放的视频
      const currentBuffer = activeBufferIndex[masterCamera]
      const targetBuffer = currentBuffer === 0 ? 1 : 0

      await loadSegment(targetSegmentIndex, targetBuffer)

      // 切换到新缓冲区
      await switchBuffers(targetBuffer)
    }

    // 设置所有视频的时间
    await nextTick()

    CAMERAS.forEach(camera => {
      const bufferIndex = activeBufferIndex[camera]
      const video = videoRefs.value[camera]?.[bufferIndex]
      if (video && videoAvailability[camera][bufferIndex]) {
        video.currentTime = segmentTime
      }
    })

    globalTime.value = time

    // 恢复播放
    if (wasPlaying) {
      await playAllVideos()
    }
  } finally {
    isTransitioning.value = false
  }
}

// 改变播放速率
const onPlaybackRateChange = (rate: number) => {
  playbackRate.value = rate
  
  CAMERAS.forEach(camera => {
    videoRefs.value[camera]?.forEach(video => {
      if (video) {
        video.playbackRate = rate
      }
    })
  })
}

// ===================== 生命周期 =====================
watch(() => props.event, async (newEvent) => {
  if (newEvent) {
    await loadEventDetail()
  }
}, { immediate: true })

onMounted(() => {
  // 键盘快捷键
  const handleKeydown = (e: KeyboardEvent) => {
    if (e.code === 'Space') {
      e.preventDefault()
      togglePlay()
    }
  }
  
  document.addEventListener('keydown', handleKeydown)
  
  onUnmounted(() => {
    document.removeEventListener('keydown', handleKeydown)
    stopSyncInterval()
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