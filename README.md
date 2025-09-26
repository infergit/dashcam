# Tesla DashCam Viewer

特斯拉行车记录仪视频播放器 - 支持多视角同步播放、事件筛选和视频导出

## 功能特性

- 🎥 四视角同步视频播放 (前/后/左/右)
- ⏱️ 按时间和事件类型筛选
- 🎮 倍速播放控制 (0.25x - 2x)
- 📍 GPS位置和地址显示
- 📊 事件时间轴导航
- 📤 视频导出 (单视角/多视角合成)
- 🎯 时间范围裁剪
- ⚡ 异步任务处理

## 技术栈

- 后端: FastAPI + SQLite + FFmpeg
- 前端: Vue 3 + TypeScript + Element Plus
- 视频: HTML5 Video API

## 项目结构

```
tesla-dashcam-viewer/
├── backend/
│   ├── app/
│   │   ├── api/          # API路由
│   │   ├── models/       # 数据库模型
│   │   └── services/     # 业务逻辑
│   ├── static/videos/    # 视频文件目录
│   └── main.py
├── frontend/
│   └── src/
│       ├── components/   # Vue组件
│       ├── views/        # 页面
│       └── services/     # API调用
└── start.sh             # 启动脚本
```

## 快速开始

### 环境要求

- Python 3.8+
- Node.js 16+
- FFmpeg (用于视频导出)

### 安装依赖

```bash
# 后端依赖
cd backend
pip install -r requirements.txt

# 前端依赖
cd ../frontend
npm install
```

### 启动应用

使用启动脚本（推荐）：

```bash
chmod +x start.sh
./start.sh
```

或手动启动：

```bash
# 启动后端 (终端1)
cd backend
python main.py

# 启动前端 (终端2)
cd frontend
npm run dev
```

### 访问应用

- 前端界面: http://localhost:3000
- 后端API: http://localhost:8000
- API文档: http://localhost:8000/docs

## 使用说明

### 1. 数据导入

将特斯拉行车记录仪的视频文件放入 `backend/static/videos/` 目录下。
支持的文件命名格式：
- `YYYY-MM-DD_HH-MM-SS-front.mp4`
- `YYYY-MM-DD_HH-MM-SS-back.mp4`
- `YYYY-MM-DD_HH-MM-SS-left.mp4`
- `YYYY-MM-DD_HH-MM-SS-right.mp4`

### 2. 事件管理

- 在事件列表中可以按类型和时间筛选
- 支持的事件类型：碰撞、紧急制动、手动保存、哨兵模式

### 3. 视频播放

- 选择事件后自动加载四个视角的视频
- 支持同步播放控制
- 可调节播放速度
- 空格键快捷播放/暂停

### 4. 视频导出

- 支持单视角或多视角合成导出
- 可设置时间范围和播放速度
- 异步处理，支持进度监控
- 自动下载导出结果

## 开发状态

- [x] 架构设计
- [x] 项目基础结构
- [x] 多视角播放器
- [x] 事件管理和筛选
- [x] 视频导出功能
- [x] 启动脚本和文档

## 后续功能

- [ ] 地图集成显示GPS轨迹
- [ ] 视频元数据解析
- [ ] 自动事件检测
- [ ] 云端备份
- [ ] 批量导出

## 贡献

欢迎提交Issue和Pull Request！