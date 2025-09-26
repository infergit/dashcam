from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.database import get_db, Event, VideoSegment, VideoFile
from app.services.usb_monitor import usb_monitor
from app.services.tesla_scanner import TeslaScanner
from typing import Dict, List
import logging
import os

logger = logging.getLogger(__name__)
router = APIRouter()

# 创建新的扫描器实例
scanner = TeslaScanner()

@router.delete("/admin/events/clear")
async def clear_all_events(db: Session = Depends(get_db)):
    """清空数据库中的所有事件记录（新模型）"""
    try:
        # 获取删除前的统计信息
        event_count = db.query(Event).count()
        segment_count = db.query(VideoSegment).count()
        file_count = db.query(VideoFile).count()

        if event_count == 0:
            return {
                "success": True,
                "message": "数据库已经是空的",
                "deleted": {
                    "events": 0,
                    "segments": 0,
                    "files": 0
                }
            }

        # 手动删除所有记录（确保完全清理）
        # 先删除视频文件记录
        deleted_files = db.query(VideoFile).delete()
        # 再删除视频片段记录
        deleted_segments = db.query(VideoSegment).delete()
        # 最后删除事件记录
        deleted_events = db.query(Event).delete()
        db.commit()

        logger.info(f"清空数据库完成 (新模型)，删除了 {deleted_events} 个事件，{segment_count} 个片段，{file_count} 个文件")

        return {
            "success": True,
            "message": f"成功清空数据库，删除了 {deleted_events} 个事件及其关联数据",
            "deleted": {
                "events": deleted_events,
                "segments": segment_count,
                "files": file_count
            }
        }

    except Exception as e:
        db.rollback()
        logger.error(f"清空数据库失败 (新模型): {e}")
        raise HTTPException(status_code=500, detail=f"清空数据库失败: {str(e)}")

@router.delete("/admin/events/{event_id}")
async def delete_event(event_id: int, db: Session = Depends(get_db)):
    """删除指定的事件记录及其所有相关数据"""
    try:
        event = db.query(Event).filter(Event.id == event_id).first()

        if not event:
            raise HTTPException(status_code=404, detail="事件记录不存在")

        # 获取关联数据统计
        segment_count = db.query(VideoSegment).filter(VideoSegment.event_id == event_id).count()
        file_count = db.query(VideoFile).join(VideoSegment).filter(VideoSegment.event_id == event_id).count()

        event_folder = event.event_folder
        event_timestamp = event.timestamp

        # 删除事件（级联删除会处理关联记录）
        db.delete(event)
        db.commit()

        logger.info(f"删除事件记录 (新模型): ID={event_id}, 文件夹={event_folder}, 片段数={segment_count}, 文件数={file_count}")

        return {
            "success": True,
            "message": f"成功删除事件记录 {event_id} 及其所有关联数据",
            "deleted_event": {
                "id": event_id,
                "event_folder": event_folder,
                "timestamp": event_timestamp.isoformat() if event_timestamp else None,
                "segments_count": segment_count,
                "files_count": file_count
            }
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"删除事件记录失败 (新模型): {e}")
        raise HTTPException(status_code=500, detail=f"删除事件记录失败: {str(e)}")

@router.post("/admin/scan/manual")
async def manual_scan_new(path: str = None):
    """手动触发USB扫描（使用新模型）"""
    try:
        logger.info(f"开始手动扫描 (新模型): path={path}")

        if path:
            # 直接扫描指定路径
            if not os.path.exists(path):
                raise HTTPException(status_code=400, detail="指定路径不存在")

            # 检查是否为特斯拉USB
            if not usb_monitor.is_tesla_dashcam_usb(path):
                raise HTTPException(status_code=400, detail="指定路径不是特斯拉行车记录仪USB")

            result = scanner.scan_and_import(path)
        else:
            # 扫描所有Tesla USB设备
            volumes = usb_monitor.get_mounted_volumes()
            tesla_volumes = [
                vol for vol in volumes
                if usb_monitor.is_tesla_dashcam_usb(vol.get('mount_point', ''))
            ]

            if not tesla_volumes:
                raise HTTPException(status_code=404, detail="未找到特斯拉行车记录仪USB设备")

            # 扫描所有Tesla USB
            combined_result = {
                "total_events": 0,
                "imported_events": 0,
                "skipped_events": 0,
                "errors": [],
                "scanned_devices": []
            }

            for volume in tesla_volumes:
                mount_point = volume.get('mount_point')
                volume_result = scanner.scan_and_import(mount_point)

                combined_result["total_events"] += volume_result.get("total_events", 0)
                combined_result["imported_events"] += volume_result.get("imported_events", 0)
                combined_result["skipped_events"] += volume_result.get("skipped_events", 0)
                combined_result["errors"].extend(volume_result.get("errors", []))
                combined_result["scanned_devices"].append({
                    "device": volume,
                    "scan_result": volume_result
                })

            result = combined_result

        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])

        return {
            "success": True,
            "message": "手动扫描完成 (新模型)",
            "scan_result": result
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"手动扫描失败 (新模型): {e}")
        raise HTTPException(status_code=500, detail=f"手动扫描失败: {str(e)}")

@router.post("/admin/cleanup-and-rescan")
async def cleanup_and_rescan_new(usb_path: str = None):
    """清空数据库并重新扫描指定USB或所有Tesla USB（新模型）"""
    try:
        # 第一步：清空数据库
        db = next(get_db())
        event_count = db.query(Event).count()
        segment_count = db.query(VideoSegment).count()
        file_count = db.query(VideoFile).count()

        deleted_counts = {"events": 0, "segments": 0, "files": 0}

        if event_count > 0:
            deleted_counts["events"] = db.query(Event).delete()
            deleted_counts["segments"] = segment_count
            deleted_counts["files"] = file_count
            db.commit()
            logger.info(f"清空数据库完成 (新模型)，删除了 {deleted_counts}")
        else:
            logger.info("数据库已经是空的，跳过清理步骤")

        db.close()

        # 第二步：重新扫描
        logger.info(f"开始重新扫描 (新模型): path={usb_path}")

        if usb_path:
            scan_result = scanner.scan_and_import(usb_path)
        else:
            # 扫描所有Tesla USB
            volumes = usb_monitor.get_mounted_volumes()
            tesla_volumes = [
                vol for vol in volumes
                if usb_monitor.is_tesla_dashcam_usb(vol.get('mount_point', ''))
            ]

            if not tesla_volumes:
                return {
                    "success": False,
                    "message": "数据库已清空，但未找到特斯拉USB设备进行重新扫描",
                    "deleted_counts": deleted_counts,
                    "scan_error": "No Tesla USB devices found"
                }

            combined_result = {
                "total_events": 0,
                "imported_events": 0,
                "skipped_events": 0,
                "errors": [],
                "scanned_devices": []
            }

            for volume in tesla_volumes:
                mount_point = volume.get('mount_point')
                volume_result = scanner.scan_and_import(mount_point)

                combined_result["total_events"] += volume_result.get("total_events", 0)
                combined_result["imported_events"] += volume_result.get("imported_events", 0)
                combined_result["skipped_events"] += volume_result.get("skipped_events", 0)
                combined_result["errors"].extend(volume_result.get("errors", []))
                combined_result["scanned_devices"].append({
                    "device": volume,
                    "scan_result": volume_result
                })

            scan_result = combined_result

        if "error" in scan_result:
            return {
                "success": False,
                "message": "数据库已清空，但重新扫描失败",
                "deleted_counts": deleted_counts,
                "scan_error": scan_result["error"]
            }

        return {
            "success": True,
            "message": f"成功清空数据库并重新扫描 (新模型)，删除了 {deleted_counts['events']} 个事件",
            "deleted_counts": deleted_counts,
            "scan_result": scan_result
        }

    except Exception as e:
        logger.error(f"清理和重扫描失败 (新模型): {e}")
        raise HTTPException(status_code=500, detail=f"操作失败: {str(e)}")

@router.get("/admin/stats")
async def get_database_stats_new(db: Session = Depends(get_db)):
    """获取数据库统计信息（新模型）"""
    try:
        # 基本统计
        total_events = db.query(Event).count()
        total_segments = db.query(VideoSegment).count()
        total_files = db.query(VideoFile).count()

        # 按事件类型统计
        event_types = db.query(Event.event_type, func.count(Event.id)).group_by(Event.event_type).all()

        # 按USB路径统计
        usb_paths = db.query(Event.usb_mount_path, func.count(Event.id)).group_by(Event.usb_mount_path).all()

        # 按摄像头类型统计
        camera_stats = db.query(VideoFile.camera_type, func.count(VideoFile.id)).group_by(VideoFile.camera_type).all()

        # 最新和最旧的事件
        latest_event = db.query(Event).order_by(Event.timestamp.desc()).first()
        oldest_event = db.query(Event).order_by(Event.timestamp.asc()).first()

        # 平均每个事件的片段数和文件数
        avg_segments = db.query(func.avg(Event.segment_count)).scalar() or 0
        avg_duration = db.query(func.avg(Event.total_duration)).scalar() or 0

        return {
            "model_version": "new_three_table_model",
            "totals": {
                "events": total_events,
                "video_segments": total_segments,
                "video_files": total_files
            },
            "averages": {
                "segments_per_event": round(float(avg_segments), 2),
                "duration_per_event_seconds": round(float(avg_duration), 2)
            },
            "breakdowns": {
                "event_types": [{"type": et[0], "count": et[1]} for et in event_types],
                "usb_sources": [{"path": up[0], "count": up[1]} for up in usb_paths],
                "camera_types": [{"camera": ct[0], "count": ct[1]} for ct in camera_stats]
            },
            "latest_event": {
                "id": latest_event.id,
                "timestamp": latest_event.timestamp.isoformat(),
                "event_type": latest_event.event_type,
                "event_folder": latest_event.event_folder,
                "segment_count": latest_event.segment_count
            } if latest_event else None,
            "oldest_event": {
                "id": oldest_event.id,
                "timestamp": oldest_event.timestamp.isoformat(),
                "event_type": oldest_event.event_type,
                "event_folder": oldest_event.event_folder,
                "segment_count": oldest_event.segment_count
            } if oldest_event else None
        }

    except Exception as e:
        logger.error(f"获取统计信息失败 (新模型): {e}")
        raise HTTPException(status_code=500, detail=f"获取统计信息失败: {str(e)}")

@router.get("/admin/events/{event_id}/details")
async def get_event_details(event_id: int, db: Session = Depends(get_db)):
    """获取事件的详细信息，包括所有视频片段"""
    try:
        # 获取事件信息
        event = db.query(Event).filter(Event.id == event_id).first()
        if not event:
            raise HTTPException(status_code=404, detail="事件不存在")

        # 获取所有视频片段
        segments = db.query(VideoSegment).filter(
            VideoSegment.event_id == event_id
        ).order_by(VideoSegment.sequence_order).all()

        # 构建详细信息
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
                    "camera_position": video_file.camera_position
                }

            segments_detail.append({
                "id": segment.id,
                "timestamp": segment.segment_timestamp,
                "datetime": segment.segment_datetime.isoformat(),
                "duration": segment.duration,
                "sequence_order": segment.sequence_order,
                "video_files": files_detail
            })

        return {
            "event": {
                "id": event.id,
                "event_folder": event.event_folder,
                "timestamp": event.timestamp.isoformat(),
                "event_type": event.event_type,
                "location": {
                    "lat": event.location_lat,
                    "lng": event.location_lng,
                    "city": event.city,
                    "address": event.address
                },
                "reason": event.reason,
                "usb_mount_path": event.usb_mount_path,
                "total_duration": event.total_duration,
                "segment_count": event.segment_count,
                "created_at": event.created_at.isoformat(),
                "updated_at": event.updated_at.isoformat()
            },
            "segments": segments_detail
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取事件详情失败: {e}")
        raise HTTPException(status_code=500, detail=f"获取事件详情失败: {str(e)}")