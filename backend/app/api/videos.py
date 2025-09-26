from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
import aiofiles
import os
from app.models.database import get_db, Event, VideoSegment, VideoFile

router = APIRouter()

@router.get("/videos/{video_path:path}")
async def stream_video(video_path: str):
    """流式传输视频文件"""

    # 安全检查：确保路径在允许范围内
    if ".." in video_path or video_path.startswith("/"):
        raise HTTPException(status_code=400, detail="Invalid file path")

    # 完整文件路径（这里假设视频在static/videos目录下）
    full_path = f"static/videos/{video_path}"

    if not os.path.exists(full_path):
        raise HTTPException(status_code=404, detail="Video not found")

    # 获取文件大小
    file_size = os.path.getsize(full_path)

    async def generate():
        async with aiofiles.open(full_path, 'rb') as f:
            while True:
                chunk = await f.read(1024 * 1024)  # 1MB chunks
                if not chunk:
                    break
                yield chunk

    return StreamingResponse(
        generate(),
        media_type="video/mp4",
        headers={
            "Content-Length": str(file_size),
            "Accept-Ranges": "bytes"
        }
    )

@router.get("/videos/{video_path:path}/info")
async def get_video_info(video_path: str):
    """获取视频文件信息"""
    full_path = f"static/videos/{video_path}"

    if not os.path.exists(full_path):
        raise HTTPException(status_code=404, detail="Video not found")

    file_size = os.path.getsize(full_path)

    return {
        "path": video_path,
        "size": file_size,
        "exists": True
    }

@router.get("/events/{event_id}/videos/{camera}")
async def stream_event_video(event_id: int, camera: str, segment: int = 0, db: Session = Depends(get_db)):
    """从USB直接流式传输事件视频 - 支持指定段索引"""

    # 查询事件信息
    event = db.query(Event).filter(Event.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    if not event.usb_mount_path:
        raise HTTPException(status_code=404, detail="USB mount path not available")

    # 获取指定索引的视频段
    target_segment = db.query(VideoSegment).filter(
        VideoSegment.event_id == event_id
    ).order_by(VideoSegment.sequence_order).offset(segment).first()

    if not target_segment:
        raise HTTPException(status_code=404, detail=f"Video segment {segment} not found for event")

    # 查找相应摄像头的视频文件
    video_file = db.query(VideoFile).filter(
        VideoFile.segment_id == target_segment.id,
        VideoFile.camera_type == camera
    ).first()

    if not video_file:
        raise HTTPException(status_code=404, detail=f"Camera '{camera}' video not found for segment {segment}")

    # 构建完整的文件路径
    full_path = os.path.join(event.usb_mount_path, video_file.file_path)

    # 检查文件是否存在
    if not os.path.exists(full_path):
        raise HTTPException(status_code=404, detail="Video file not found on USB")

    # 获取文件大小
    try:
        file_size = os.path.getsize(full_path)
    except OSError:
        raise HTTPException(status_code=500, detail="Unable to access video file")

    async def generate():
        try:
            async with aiofiles.open(full_path, 'rb') as f:
                while True:
                    chunk = await f.read(1024 * 1024)  # 1MB chunks
                    if not chunk:
                        break
                    yield chunk
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error reading video file: {str(e)}")

    return StreamingResponse(
        generate(),
        media_type="video/mp4",
        headers={
            "Content-Length": str(file_size),
            "Accept-Ranges": "bytes"
        }
    )

@router.get("/events/{event_id}/videos/{camera}/info")
async def get_event_video_info(event_id: int, camera: str, db: Session = Depends(get_db)):
    """获取事件视频文件信息"""

    # 查询事件信息
    event = db.query(Event).filter(Event.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    if not event.usb_mount_path:
        return {
            "event_id": event_id,
            "camera": camera,
            "available": False,
            "reason": "USB not available"
        }

    # 获取第一个视频段的相应摄像头视频
    first_segment = db.query(VideoSegment).filter(
        VideoSegment.event_id == event_id
    ).order_by(VideoSegment.sequence_order).first()

    if not first_segment:
        return {
            "event_id": event_id,
            "camera": camera,
            "available": False,
            "reason": "No video segments found"
        }

    # 查找相应摄像头的视频文件
    video_file = db.query(VideoFile).filter(
        VideoFile.segment_id == first_segment.id,
        VideoFile.camera_type == camera
    ).first()

    if not video_file:
        return {
            "event_id": event_id,
            "camera": camera,
            "available": False,
            "reason": "Camera not found"
        }

    # 构建完整的文件路径
    full_path = os.path.join(event.usb_mount_path, video_file.file_path)

    # 检查文件状态
    if not os.path.exists(full_path):
        return {
            "event_id": event_id,
            "camera": camera,
            "relative_path": video_file.file_path,
            "full_path": full_path,
            "available": False,
            "reason": "File not found on USB"
        }

    try:
        file_size = os.path.getsize(full_path)
        return {
            "event_id": event_id,
            "camera": camera,
            "relative_path": video_file.file_path,
            "full_path": full_path,
            "filename": video_file.filename,
            "size": file_size,
            "available": True
        }
    except OSError:
        return {
            "event_id": event_id,
            "camera": camera,
            "relative_path": video_file.file_path,
            "full_path": full_path,
            "available": False,
            "reason": "Unable to access file"
        }