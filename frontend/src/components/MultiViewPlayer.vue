<template>
  <div class="multi-view-player">
    <div class="video-grid">
          <div class="video-container" v-for="view in views" :key="view.position" :data-view="view.position" :class="{'unavailable': !isAvailable(view.position)}">
        <div class="video-header">
          <span class="view-label">{{ view.label }}</span>
          <span class="timestamp" v-if="currentTime">{{ formatTime(currentTime) }}</span>
        </div>
            <div v-if="!isAvailable(view.position)" class="no-video-overlay">
              <span>无视频</span>
            </div>
        <!-- 主视频播放器 -->
        <!-- src 由逻辑层 TrackBuffer 动态赋值，这里保持空占位 -->
        <video
          :ref="el => setVideoRef(el, view.position, 'main')"
          src=""
          @timeupdate="handleTimeUpdate"
          @ended="handleEnded"
          class="video-player active-video"
          preload="metadata"
              playsinline
              webkit-playsinline
              :muted="view.position !== driverView"
        ></video>
        <!-- 缓冲视频播放器（隐藏） -->
        <video
          :ref="el => setVideoRef(el, view.position, 'buffer')"
          class="video-player buffer-video"
          preload="auto"
          muted
          style="display: none;"
              playsinline
              webkit-playsinline
        />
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
            :class="{ 'play-button': true, 'playing': isPlaying, 'paused': !isPlaying }"
          >
            <div class="play-icon" v-if="!isPlaying">
              <div class="triangle"></div>
            </div>
            <div class="pause-icon" v-else>
              <div class="bar"></div>
              <div class="bar"></div>
            </div>
          </el-button>
        </el-col>

        <el-col :span="14">
          <el-slider
            v-model="currentTime"
            :max="videoDuration"
            :format-tooltip="formatTime"
            @input="onSeek"
            class="time-slider"
          />
        </el-col>

        <el-col :span="4">
          <el-select v-model="playbackRate" @change="onPlaybackRateChange" size="small">
            <el-option label="0.25x" :value="0.25" />
            <el-option label="0.5x" :value="0.5" />
            <el-option label="1x" :value="1" />
            <el-option label="1.5x" :value="1.5" />
            <el-option label="2x" :value="2" />
          </el-select>
        </el-col>

        <el-col :span="4">
          <span class="duration">
            {{ formatTime(currentTime) }} / {{ formatTime(videoDuration) }}
          </span>
        </el-col>
      </el-row>
    </div>
  </div>
</template>

<script setup lang="ts">
// 全面重写逻辑层：保留模板 UI，不再使用旧的直接段切换与 src 绑定逻辑。
import { ref, reactive, watch, nextTick, onMounted } from 'vue'
import type { ComponentPublicInstance } from 'vue'
import { eventApi } from '../services/api'
import type { EventDetail } from '../services/api'

// =====================
// Props & 基础配置
// =====================
interface Props { event: any }
const props = defineProps<Props>()

type CameraPosition = 'front' | 'back' | 'left' | 'right'

const CAMERA_ORDER: CameraPosition[] = ['front', 'back', 'left', 'right']
const PRELOAD_THRESHOLD_SECONDS = 5
const DRIFT_THRESHOLD = 0.25
// const MAX_RETRY = 3 // 预留（当前实现尚未使用重试上限，可后续扩展）

// =====================
// 视图 / UI 结构 (保持不变)
// =====================
const views = reactive([
  { position: 'front', label: '前方' },
  { position: 'back', label: '后方' },
  { position: 'left', label: '左侧' },
  { position: 'right', label: '右侧' }
])

// 视频 DOM refs
const videoRefs = ref<Record<CameraPosition, { main: HTMLVideoElement, buffer: HTMLVideoElement }>>({} as any)
const setVideoRef = (el: Element | ComponentPublicInstance | null, position: string, type: 'main' | 'buffer') => {
  if (!(el instanceof HTMLVideoElement)) return
  const pos = position as CameraPosition
  if (!videoRefs.value[pos]) videoRefs.value[pos] = {} as any
  videoRefs.value[pos][type] = el
}

// =====================
// Timeline Model
// =====================
// 后端 segment.video_files 的 value 结构可能是对象，取其可用字段（目前仅需要存在性即可构建 URL）
interface SegmentMeta { index: number; duration: number; video_files: Record<string, any> }
interface TimelineModel {
  segments: SegmentMeta[]
  offsets: number[] // start time of each segment
  totalDuration: number
  locate(globalTime: number): { segmentIndex: number; offset: number }
}

const buildTimeline = (detail: EventDetail): TimelineModel => {
  const segments: SegmentMeta[] = detail.segments.map((s, i) => ({ index: i, duration: s.duration, video_files: s.video_files as Record<string, any> }))
  const offsets: number[] = []
  let acc = 0
  for (let i = 0; i < segments.length; i++) { offsets.push(acc); acc += segments[i].duration }
  const locate = (globalTime: number) => {
    if (globalTime <= 0) return { segmentIndex: 0, offset: 0 }
    if (globalTime >= acc) return { segmentIndex: segments.length - 1, offset: segments[segments.length - 1].duration }
    // 二分可优化，这里线性足够（段数通常较少）
    for (let i = 0; i < offsets.length; i++) {
      const start = offsets[i]
      const end = start + segments[i].duration
      if (globalTime >= start && globalTime < end) {
        return { segmentIndex: i, offset: globalTime - start }
      }
    }
    return { segmentIndex: 0, offset: 0 }
  }
  return { segments, offsets, totalDuration: acc, locate }
}

// =====================
// Track Buffer
// =====================
type TrackState = 'idle' | 'loading' | 'ready' | 'missing' | 'error'
interface TrackBuffer {
  camera: CameraPosition
  active: HTMLVideoElement
  buffer: HTMLVideoElement
  state: TrackState
  segmentIndex: number // active segment
  bufferSegmentIndex: number | null
  retries: number
  lastError?: string
  prepare(segmentIndex: number, offset: number, rate: number): Promise<boolean>
  preload(segmentIndex: number): Promise<boolean>
  swapToBuffer(): boolean
  markMissing(): void
  syncTime(time: number): void
  play(): Promise<boolean>
  pause(): void
  setRate(rate: number): void
}

const makeTrackBuffer = (camera: CameraPosition): TrackBuffer => {
  return {
    camera,
    get active() { return videoRefs.value[camera].main },
    get buffer() { return videoRefs.value[camera].buffer },
    state: 'idle',
    segmentIndex: -1,
    bufferSegmentIndex: null,
    retries: 0,
    async prepare(segmentIndex, offset, rate) {
      const url = buildSegmentUrl(camera, segmentIndex)
      if (!url) { this.markMissing(); return false }
      this.state = 'loading'
      const v = this.active
      return new Promise<boolean>(resolve => {
        const cleanup = () => {
          v.removeEventListener('loadeddata', onLoaded)
          v.removeEventListener('error', onError)
        }
        const onLoaded = () => {
          cleanup()
          try { v.currentTime = offset } catch {}
          v.playbackRate = rate
          this.segmentIndex = segmentIndex
          this.state = 'ready'
          resolve(true)
        }
        const onError = () => {
          cleanup()
          this.lastError = 'load error'
          this.state = 'error'
          resolve(false)
        }
        try { v.pause() } catch {}
        if (v.src !== url) v.src = url
        try { v.load() } catch { onError(); return }
        v.addEventListener('loadeddata', onLoaded, { once: true })
        v.addEventListener('error', onError, { once: true })
      })
    },
    async preload(segmentIndex) {
      const url = buildSegmentUrl(camera, segmentIndex)
      if (!url) { return false }
      const b = this.buffer
      if (b.src === url && this.bufferSegmentIndex === segmentIndex) return true
      this.bufferSegmentIndex = segmentIndex
      return new Promise<boolean>(resolve => {
        const cleanup = () => {
          b.removeEventListener('loadeddata', onLoaded)
          b.removeEventListener('error', onError)
        }
        const onLoaded = () => { cleanup(); resolve(true) }
        const onError = () => { cleanup(); resolve(false) }
        if (b.src !== url) b.src = url
        try { b.load() } catch { onError(); return }
        b.addEventListener('loadeddata', onLoaded, { once: true })
        b.addEventListener('error', onError, { once: true })
      })
    },
    swapToBuffer() {
      if (this.bufferSegmentIndex == null) return false
      const b = this.buffer
      if (!b.src || b.readyState < 2) return false
      const a = this.active
      const oldSrc = a.src
      const ct = 0
      try { a.pause() } catch {}
      a.src = b.src
      try { a.load() } catch {}
      try { a.currentTime = ct } catch {}
      a.playbackRate = b.playbackRate
      this.segmentIndex = this.bufferSegmentIndex
      // 清空 buffer
      b.pause(); b.src = ''; this.bufferSegmentIndex = null
      return oldSrc !== a.src
    },
    markMissing() {
      const v = this.active
      try { v.pause() } catch {}
      v.removeAttribute('src')
      try { v.load() } catch {}
      this.state = 'missing'
      this.segmentIndex = -1
    },
    syncTime(time: number) {
      const v = this.active
      if (this.state !== 'ready') return
      const drift = Math.abs(v.currentTime - time)
      if (drift > DRIFT_THRESHOLD) {
        try { v.currentTime = time } catch {}
      }
    },
    async play() {
      if (this.state !== 'ready') return false
      const v = this.active
      try {
        await v.play()
        return true
      } catch {
        return false
      }
    },
    pause() { try { this.active.pause() } catch {} },
    setRate(rate: number) { try { this.active.playbackRate = rate } catch {} }
  }
}

// =====================
// 全局状态 & 协调器
// =====================
const eventDetail = ref<EventDetail | null>(null)
const timeline = ref<TimelineModel | null>(null)
const driverView = ref<CameraPosition>('front')
const isPlaying = ref(false)
const playbackRate = ref(1)
const currentTime = ref(0) // global timeline seconds
const currentSegmentIndex = ref(0)
const viewAvailability: Record<CameraPosition, boolean> = reactive({ front: true, back: true, left: true, right: true })
// 总时长（从 timeline 推导）
const videoDuration = ref(0)
const tracks = reactive<Record<CameraPosition, TrackBuffer | null>>({ front: null, back: null, left: null, right: null })
const loadingToken = ref(0) // 防止过期加载写入
const hasPreloadedNext = ref(false)

// =====================
// URL 构造（沿用后端接口）
// =====================
const buildSegmentUrl = (camera: CameraPosition, segmentIdx: number): string => {
  if (!eventDetail.value) return ''
  const seg = eventDetail.value.segments[segmentIdx]
  if (!seg) return ''
  const f = seg.video_files[camera]
  if (!f) return ''
  return `/api/events/${props.event.id}/videos/${camera}?segment=${segmentIdx}`
}

// =====================
// 初始化 / 加载事件
// =====================
const initTracks = () => {
  CAMERA_ORDER.forEach(c => { if (!tracks[c] && videoRefs.value[c]?.main && videoRefs.value[c]?.buffer) tracks[c] = makeTrackBuffer(c) })
}

const loadEvent = async () => {
  if (!props.event?.id) return
  loadingToken.value++
  const token = loadingToken.value
  eventDetail.value = await eventApi.getEvent(props.event.id)
  if (token !== loadingToken.value) return
  timeline.value = buildTimeline(eventDetail.value)
  currentTime.value = 0
  currentSegmentIndex.value = 0
  // 选 driver：首段里第一个有文件的摄像头
  const firstSeg = eventDetail.value.segments[0]
  const driver = CAMERA_ORDER.find(c => !!firstSeg.video_files[c]) || 'front'
  driverView.value = driver as CameraPosition
  CAMERA_ORDER.forEach(c => viewAvailability[c] = !!firstSeg.video_files[c])
  await nextTick()
  initTracks()
  await loadSegment(0, 0, false)
  if (timeline.value) videoDuration.value = timeline.value.totalDuration
}

// =====================
// 核心：加载指定段
// =====================
const loadSegment = async (segmentIndex: number, offset: number, resume: boolean) => {
  if (!timeline.value || !eventDetail.value) return
  loadingToken.value++
  const token = loadingToken.value
  hasPreloadedNext.value = false
  currentSegmentIndex.value = segmentIndex

  // 并发 prepare
  await Promise.all(CAMERA_ORDER.map(async cam => {
    const seg = eventDetail.value!.segments[segmentIndex]
    const fileExists = !!seg.video_files[cam]
    if (!tracks[cam]) return
    if (!fileExists) {
      tracks[cam]!.markMissing()
      viewAvailability[cam] = false
      return
    }
    viewAvailability[cam] = true
    const ok = await tracks[cam]!.prepare(segmentIndex, offset, playbackRate.value)
    if (!ok) {
      viewAvailability[cam] = false
    }
  }))
  if (token !== loadingToken.value) return

  // driver 校正
  if (!viewAvailability[driverView.value]) {
    const fallback = CAMERA_ORDER.find(c => viewAvailability[c])
    if (fallback) driverView.value = fallback
  }
  currentTime.value = timeline.value.offsets[segmentIndex] + offset
  if (resume && isPlaying.value) await playInternal()
}

// =====================
// 预加载下一段
// =====================
const preloadNext = async () => {
  if (!timeline.value || !eventDetail.value) return
  const nextIdx = currentSegmentIndex.value + 1
  if (nextIdx >= timeline.value.segments.length) return
  if (hasPreloadedNext.value) return
  hasPreloadedNext.value = true
  await Promise.all(CAMERA_ORDER.map(async cam => {
    const seg = eventDetail.value!.segments[nextIdx]
    if (!seg.video_files[cam]) return
    const track = tracks[cam]
    if (!track) return
    track.preload(nextIdx)
  }))
}

// =====================
// 段切换（到下一段）
// =====================
const switchToNext = async () => {
  if (!timeline.value) return
  const nextIdx = currentSegmentIndex.value + 1
  if (nextIdx >= timeline.value.segments.length) { isPlaying.value = false; return }
  await loadSegment(nextIdx, 0, true)
}

// =====================
// 播放 / 暂停
// =====================
const playInternal = async () => {
  if (!tracks[driverView.value]) return false
  const driver = tracks[driverView.value]!
  const ok = await driver.play()
  if (!ok) return false
  // 同步其他 ready 轨道
  CAMERA_ORDER.forEach(cam => {
    if (cam === driverView.value) return
    const track = tracks[cam]
    if (!track || track.state !== 'ready') return
    track.active.muted = true
    track.syncTime(driver.active.currentTime)
    track.play()
  })
  return true
}

const togglePlay = async () => {
  if (isPlaying.value) {
    CAMERA_ORDER.forEach(c => tracks[c]?.pause())
    isPlaying.value = false
    return
  }
  const ok = await playInternal()
  isPlaying.value = ok
}

// 倍速
const onPlaybackRateChange = (rate: number) => {
  playbackRate.value = rate
  CAMERA_ORDER.forEach(c => tracks[c]?.setRate(rate))
}

// Seek（暂停 -> 定位 -> 恢复原状态（若之前在播放））
const onSeek = async (val: number) => {
  if (!timeline.value) return
  const wasPlaying = isPlaying.value
  if (wasPlaying) { CAMERA_ORDER.forEach(c => tracks[c]?.pause()); isPlaying.value = false }
  const { segmentIndex, offset } = timeline.value.locate(val)
  await loadSegment(segmentIndex, offset, false)
  currentTime.value = val
  if (wasPlaying) {
    const ok = await playInternal(); isPlaying.value = ok
  }
}

// Driver 的 timeupdate 事件绑定
const handleTimeUpdate = (e: Event) => {
  if (!timeline.value) return
  const v = e.target as HTMLVideoElement
  const driverTrack = tracks[driverView.value]
  if (!driverTrack || driverTrack.active !== v) return
  const segIdx = currentSegmentIndex.value
  const segOffset = v.currentTime
  currentTime.value = timeline.value.offsets[segIdx] + segOffset
  // 漂移校正
  CAMERA_ORDER.forEach(c => {
    if (c === driverView.value) return
    tracks[c]?.syncTime(segOffset)
  })
  // 预加载下一段
  if (v.duration - v.currentTime <= PRELOAD_THRESHOLD_SECONDS) preloadNext()
}

const handleEnded = (e: Event) => {
  const v = e.target as HTMLVideoElement
  const driverTrack = tracks[driverView.value]
  if (!driverTrack || driverTrack.active !== v) return
  switchToNext()
}

// 模板安全访问函数（解决 TS 下索引问题）
const isAvailable = (pos: string) => {
  return viewAvailability[pos as CameraPosition]
}

// 避免构建器认为未使用（若使用脚本 setup 严格模式）
defineExpose({ togglePlay, onSeek, onPlaybackRateChange, handleTimeUpdate, handleEnded })

// 时间格式化（UI 保持）
const formatTime = (seconds: number) => {
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
}

// 播放结束后状态：在 switchToNext 中处理（最后一段停止）
// onVideoLoaded 已不需要；timeupdate/ended 直接绑定到 handle 函数

// Watch 事件变更
watch(() => props.event, async (ev) => {
  if (!ev) return
  isPlaying.value = false
  await nextTick()
  await loadEvent()
}, { immediate: true })

// 键盘空格控制
onMounted(() => {
  document.addEventListener('keydown', (e) => {
    if (e.code === 'Space') { e.preventDefault(); togglePlay() }
  })
})
</script>

<style scoped>
.multi-view-player {
  height: 100%;
  display: flex;
  flex-direction: column;
}

.video-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 8px;
  flex: 1;
  margin-bottom: 16px;
}

.video-container {
  position: relative;
  background: #000;
  border-radius: 8px;
  overflow: hidden;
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
}

.timestamp {
  background: rgba(0, 0, 0, 0.7);
  color: white;
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 12px;
  font-family: monospace;
}

.video-player {
  width: 100%;
  height: 100%;
  object-fit: cover;
  position: absolute;
  top: 0;
  left: 0;
}

.active-video {
  z-index: 2;
}

.buffer-video {
  z-index: 1;
}

/* 播放按钮样式 */
.play-button {
  width: 50px !important;
  height: 50px !important;
  border-radius: 50% !important;
  display: flex !important;
  align-items: center !important;
  justify-content: center !important;
  position: relative !important;
  transition: all 0.2s ease !important;
}

.play-button:hover {
  transform: scale(1.05) !important;
}

.play-button.playing {
  background-color: #52c41a !important;
  border-color: #52c41a !important;
  animation: pulse 2s infinite;
}

.play-button.paused {
  background-color: #1890ff !important;
  border-color: #1890ff !important;
}

/* 播放图标 - 三角形 */
.play-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  margin-left: 2px; /* 稍微向右偏移以视觉居中 */
}

.triangle {
  width: 0;
  height: 0;
  border-left: 12px solid white;
  border-top: 8px solid transparent;
  border-bottom: 8px solid transparent;
}

/* 暂停图标 - 双竖线 */
.pause-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
}

.bar {
  width: 4px;
  height: 16px;
  background-color: white;
  border-radius: 1px;
}

@keyframes pulse {
  0% { box-shadow: 0 0 0 0 rgba(82, 196, 26, 0.4); }
  70% { box-shadow: 0 0 0 10px rgba(82, 196, 26, 0); }
  100% { box-shadow: 0 0 0 0 rgba(82, 196, 26, 0); }
}

.control-bar {
  background: #f5f5f5;
  padding: 16px;
  border-radius: 8px;
  border-top: 1px solid #e0e0e0;
}

.time-slider {
  margin: 0 16px;
}

.duration {
  font-family: monospace;
  font-size: 14px;
  color: #666;
}
</style>