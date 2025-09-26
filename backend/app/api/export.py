from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, Dict
from app.models.database import get_db, Event
from app.services.export_service import export_service
import os

router = APIRouter()

class ExportRequest(BaseModel):
    event_id: int
    view_type: str  # 'single' or 'multi'
    views: list  # ['front', 'back', 'left', 'right']
    start_time: Optional[float] = None
    duration: Optional[float] = None
    speed: float = 1.0

# 导出任务状态存储（生产环境应使用Redis等）
export_tasks = {}

@router.post("/export")
async def create_export_task(
    request: ExportRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """创建导出任务"""
    # 查询事件
    event = db.query(Event).filter(Event.id == request.event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    # 生成任务ID
    task_id = f"export_{request.event_id}_{len(export_tasks)}"

    # 初始化任务状态
    export_tasks[task_id] = {
        "status": "processing",
        "progress": 0,
        "output_path": None,
        "error": None
    }

    # 添加后台任务
    if request.view_type == "single":
        background_tasks.add_task(
            process_single_export,
            task_id, event, request
        )
    else:
        background_tasks.add_task(
            process_multi_export,
            task_id, event, request
        )

    return {"task_id": task_id, "status": "started"}

@router.get("/export/{task_id}/status")
async def get_export_status(task_id: str):
    """获取导出任务状态"""
    if task_id not in export_tasks:
        raise HTTPException(status_code=404, detail="Task not found")

    return export_tasks[task_id]

@router.get("/export/{task_id}/download")
async def download_export(task_id: str):
    """下载导出的视频"""
    if task_id not in export_tasks:
        raise HTTPException(status_code=404, detail="Task not found")

    task = export_tasks[task_id]
    if task["status"] != "completed":
        raise HTTPException(status_code=400, detail="Export not completed")

    output_path = task["output_path"]
    if not os.path.exists(output_path):
        raise HTTPException(status_code=404, detail="Export file not found")

    from fastapi.responses import FileResponse
    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=os.path.basename(output_path)
    )

async def process_single_export(task_id: str, event: Event, request: ExportRequest):
    """处理单视角导出"""
    try:
        export_tasks[task_id]["progress"] = 10

        # 获取视频路径
        view = request.views[0] if request.views else 'front'
        video_field = f"{view}_video"
        video_path = getattr(event, video_field)

        if not video_path:
            raise Exception(f"No {view} video found for event")

        full_input_path = f"static/videos/{video_path}"
        if not os.path.exists(full_input_path):
            raise Exception(f"Video file not found: {video_path}")

        export_tasks[task_id]["progress"] = 30

        # 生成输出路径
        output_path = export_service.get_export_path(event.id, f"single_{view}")

        export_tasks[task_id]["progress"] = 50

        # 执行导出
        result_path = await export_service.export_single_video(
            input_path=full_input_path,
            output_path=output_path,
            start_time=request.start_time,
            duration=request.duration,
            speed=request.speed
        )

        export_tasks[task_id].update({
            "status": "completed",
            "progress": 100,
            "output_path": result_path
        })

    except Exception as e:
        export_tasks[task_id].update({
            "status": "failed",
            "error": str(e)
        })

async def process_multi_export(task_id: str, event: Event, request: ExportRequest):
    """处理多视角导出"""
    try:
        export_tasks[task_id]["progress"] = 10

        # 收集视频路径
        video_paths = {}
        for view in request.views:
            video_field = f"{view}_video"
            video_path = getattr(event, video_field)
            if video_path:
                full_path = f"static/videos/{video_path}"
                if os.path.exists(full_path):
                    video_paths[view] = full_path

        if len(video_paths) < 2:
            raise Exception("至少需要2个视角的视频")

        export_tasks[task_id]["progress"] = 30

        # 生成输出路径
        output_path = export_service.get_export_path(event.id, "multi_view")

        export_tasks[task_id]["progress"] = 50

        # 执行导出
        result_path = await export_service.export_multi_view(
            video_paths=video_paths,
            output_path=output_path,
            layout="2x2",
            start_time=request.start_time,
            duration=request.duration,
            speed=request.speed
        )

        export_tasks[task_id].update({
            "status": "completed",
            "progress": 100,
            "output_path": result_path
        })

    except Exception as e:
        export_tasks[task_id].update({
            "status": "failed",
            "error": str(e)
        })