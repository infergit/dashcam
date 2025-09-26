from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, noload
from typing import List, Optional, Dict, Any
from datetime import datetime
from app.models.database import get_db, Event, VideoSegment, VideoFile
import json

router = APIRouter()

@router.get("/events")
async def get_events(
    db: Session = Depends(get_db),
    event_type: Optional[str] = Query(None),
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    skip: int = Query(0),
    limit: int = Query(100)
):
    """获取事件列表，支持筛选"""
    query = db.query(Event)

    if event_type:
        query = query.filter(Event.event_type == event_type)
    if start_date:
        query = query.filter(Event.timestamp >= start_date)
    if end_date:
        query = query.filter(Event.timestamp <= end_date)

    events = query.order_by(Event.timestamp.desc()).offset(skip).limit(limit).all()

    # Build complete response data
    result = []
    for event in events:
        event_dict = {
            "id": event.id,
            "event_folder": event.event_folder,
            "timestamp": event.timestamp.isoformat() if event.timestamp else None,
            "event_type": event.event_type,
            "location_lat": event.location_lat,
            "location_lng": event.location_lng,
            "city": event.city,
            "address": event.address,
            "reason": event.reason,
            "usb_mount_path": event.usb_mount_path,
            "total_duration": event.total_duration,
            "segment_count": event.segment_count,
            "duration": event.total_duration,  # Compatibility
            "event_metadata": event.event_metadata,
            "video_segments": None,  # Compatibility
            "created_at": event.created_at.isoformat() if event.created_at else None,
            "updated_at": event.updated_at.isoformat() if event.updated_at else None
        }

        # Get first segment's video files for compatibility
        first_segment = db.query(VideoSegment).filter(
            VideoSegment.event_id == event.id
        ).order_by(VideoSegment.sequence_order).first()

        if first_segment:
            video_files = db.query(VideoFile).filter(
                VideoFile.segment_id == first_segment.id
            ).all()

            videos_dict = {}
            for vf in video_files:
                videos_dict[vf.camera_type] = vf.file_path

            event_dict.update({
                "front_video": videos_dict.get("front"),
                "back_video": videos_dict.get("back"),
                "left_video": videos_dict.get("left"),
                "right_video": videos_dict.get("right")
            })
        else:
            event_dict.update({
                "front_video": None,
                "back_video": None,
                "left_video": None,
                "right_video": None
            })

        result.append(event_dict)

    return result

@router.get("/events/{event_id}")
async def get_event(event_id: int, db: Session = Depends(get_db)):
    """获取单个事件详情，包含所有视频片段"""
    event = db.query(Event).filter(Event.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    # 获取所有视频片段
    segments = db.query(VideoSegment).filter(
        VideoSegment.event_id == event_id
    ).order_by(VideoSegment.sequence_order).all()

    # 构建片段详细信息
    segments_detail = []
    for segment in segments:
        # 获取该片段的所有视频文件
        video_files = db.query(VideoFile).filter(
            VideoFile.segment_id == segment.id
        ).all()

        files_detail = {}
        for video_file in video_files:
            files_detail[video_file.camera_type] = {
                "filename": video_file.filename,
                "file_path": video_file.file_path,
                "file_size": video_file.file_size,
                "camera_position": video_file.camera_position,
                "camera_type": video_file.camera_type
            }

        segments_detail.append({
            "id": segment.id,
            "segment_timestamp": segment.segment_timestamp,
            "segment_datetime": segment.segment_datetime.isoformat() if segment.segment_datetime else None,
            "duration": segment.duration,
            "sequence_order": segment.sequence_order,
            "video_files": files_detail
        })

    return {
        "id": event.id,
        "event_folder": event.event_folder,
        "timestamp": event.timestamp.isoformat() if event.timestamp else None,
        "event_type": event.event_type,
        "location_lat": event.location_lat,
        "location_lng": event.location_lng,
        "city": event.city,
        "address": event.address,
        "reason": event.reason,
        "usb_mount_path": event.usb_mount_path,
        "total_duration": event.total_duration,
        "segment_count": event.segment_count,
        "created_at": event.created_at.isoformat() if event.created_at else None,
        "updated_at": event.updated_at.isoformat() if event.updated_at else None,
        "segments": segments_detail
    }

@router.get("/event-types")
async def get_event_types(db: Session = Depends(get_db)):
    """获取所有事件类型"""
    types = db.query(Event.event_type).distinct().all()
    return [t[0] for t in types if t[0]]