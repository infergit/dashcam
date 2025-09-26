# 特斯拉TeslaCam视频格式文档

## 文件夹结构

```
TeslaCam/
├── RecentClips/           # 日常录制片段 (滚动覆盖)
├── SavedClips/            # 手动保存事件
├── SentryClips/           # 哨兵模式事件
└── (其他可能的文件夹)
```

## 事件组织结构

### SavedClips & SentryClips (重要事件)

**每个事件 = 一个文件夹**，文件夹命名格式：`YYYY-MM-DD_HH-MM-SS`

```
SavedClips/
└── 2024-02-20_15-01-28/     # 一个完整事件
    ├── event.json           # 事件元数据 ⭐️
    ├── thumb.png           # 事件缩略图
    ├── 2024-02-20_14-50-51-front.mp4        # 第1个60秒片段
    ├── 2024-02-20_14-50-51-back.mp4
    ├── 2024-02-20_14-50-51-left_repeater.mp4
    ├── 2024-02-20_14-50-51-right_repeater.mp4
    ├── 2024-02-20_14-51-53-front.mp4        # 第2个60秒片段
    ├── 2024-02-20_14-51-53-back.mp4
    ├── 2024-02-20_14-51-53-left_repeater.mp4
    ├── 2024-02-20_14-51-53-right_repeater.mp4
    └── ... (更多60秒片段)
```

### RecentClips (日常录制)

**零散的60秒片段**，直接在文件夹根目录：

```
RecentClips/
├── 2024-03-10_18-04-56-front.mp4
├── 2024-03-10_18-04-56-left_repeater.mp4
├── 2024-03-10_18-04-56-right_repeater.mp4
├── 2024-03-10_18-03-55-front.mp4
└── ... (更多独立片段)
```

## 视频文件命名

### 格式: `YYYY-MM-DD_HH-MM-SS-{camera}.mp4`

### 摄像头位置:
- `front` - 前置摄像头
- `back` - 后置摄像头
- `left_repeater` - 左侧摄像头
- `right_repeater` - 右侧摄像头

### 时间特点:
- 每个视频片段约60秒
- 连续事件会有多个时间戳的片段
- 时间戳精确到秒

## event.json 元数据格式

```json
{
    "timestamp": "2024-02-20T15:01:19",    # 事件触发时间 (ISO格式)
    "city": "吉安",                         # 城市
    "est_lat": "27.4674",                  # 估计纬度
    "est_lon": "114.783",                  # 估计经度
    "reason": "user_interaction_honk",      # 触发原因
    "camera": "0"                          # 主摄像头ID
}
```

### 常见触发原因 (reason):
- `user_interaction_honk` - 用户按喇叭
- `user_interaction_dashcam` - 用户手动保存
- `sentry_mode_alert` - 哨兵模式警报
- `collision` - 碰撞检测
- `emergency_braking` - 紧急制动

## 扫描逻辑

### 优先级处理:
1. **SavedClips** - 按事件文件夹扫描，解析event.json
2. **SentryClips** - 按事件文件夹扫描，解析event.json
3. **RecentClips** - 按时间戳分组零散片段

### 事件合并规则:
- 同一文件夹内的所有视频片段 = 1个事件
- 按时间戳排序片段，形成连续播放列表
- 事件总时长 = 所有片段时长之和

## 播放逻辑

### 多视角同步:
- 同一时间戳的4个摄像头视频同步播放
- 片段结束后自动切换到下一个时间戳

### 播放列表结构:
```json
{
  "event_id": "2024-02-20_15-01-28",
  "segments": [
    {
      "timestamp": "2024-02-20_14-50-51",
      "videos": {
        "front": "path/to/front.mp4",
        "back": "path/to/back.mp4",
        "left_repeater": "path/to/left.mp4",
        "right_repeater": "path/to/right.mp4"
      }
    },
    {
      "timestamp": "2024-02-20_14-51-53",
      "videos": { ... }
    }
  ]
}
```

## 数据库存储

### Event表结构调整:
- 存储事件文件夹信息而非单个片段
- video_segments字段存储所有片段路径 (JSON)
- 总时长为所有片段时长之和
- 解析event.json中的精确GPS和触发原因

这种结构确保用户看到的是**完整的事件**，而不是碎片化的60秒片段。