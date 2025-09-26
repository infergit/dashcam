# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Tesla DashCam Viewer is a full-stack web application for Tesla owners to view, manage, and export dashcam footage. It features synchronized multi-view playback from Tesla's four-camera system with filtering, timeline navigation, and video export capabilities.

## Technology Stack

- **Backend**: Python/FastAPI with SQLAlchemy ORM, SQLite database
- **Frontend**: Vue 3 + TypeScript, Element Plus UI, Pinia state management, Video.js
- **Build**: Vite for frontend, Uvicorn for backend
- **Video Processing**: FFmpeg-python for exports and processing

## Development Commands

```bash
# Quick start (recommended)
./start.sh

# Manual startup
cd backend && python main.py          # Starts FastAPI on :8000
cd frontend && npm run dev             # Starts Vite dev server on :3000

# Frontend build
cd frontend && npm run build

# API documentation
# http://localhost:8000/docs (OpenAPI/Swagger)
```

## Architecture

### Backend Structure (`backend/app/`)
- `api/` - REST endpoints (events, videos, export, scanner, admin)
- `models/` - SQLAlchemy database models
- `services/` - Business logic (scanner, export, USB monitoring)
- `utils/` - Utility functions

### Frontend Structure (`frontend/src/`)
- `components/` - Vue components including MultiViewPlayer (main video player)
- `stores/` - Pinia state management
- `services/` - API client modules
- `types/` - TypeScript type definitions

### Key Components
- **MultiViewPlayer.vue**: Multi-camera synchronized video player with double-buffering
- **EventList.vue**: Event filtering and selection
- **ExportDialog.vue**: Video export with progress monitoring
- **ScannerStatus.vue**: Real-time USB scanning status

## Database Design

Two-table relational model:
- **Events**: Driving events (collision, brake, manual, sentry)
- **Video Files**: Individual camera files per time segment
- Uses Tesla's naming convention: `YYYY-MM-DD_HH-MM-SS-{camera}.mp4`

## Key Services

### Tesla Scanner
- Automatically detects and processes Tesla dashcam footage
- Monitors USB devices for hot-plug detection
- Parses Tesla's file structure and timestamps

### Export Service
- Handles multi-view video composition using FFmpeg
- Supports various export formats and layouts
- Background processing with progress monitoring

## Development Notes

### API Proxy
Vite dev server proxies `/api` calls to FastAPI backend (see `vite.config.ts`)

### Video Synchronization
MultiViewPlayer implements:
- Double-buffering for seamless segment transitions
- Time synchronization across all four camera views
- Performance optimization with lazy loading
- Graceful handling of missing camera footage

### State Management
- Pinia stores manage global state (events, playback, export progress)
- Reactive updates between components
- Centralized API calls in service modules