import os
import re
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from sqlalchemy.orm import Session

from app.models.database_new import (
    SessionLocal, Event, VideoSegment, VideoFile,
    camera_position_to_type, parse_segment_timestamp, parse_event_folder
)

logger = logging.getLogger(__name__)

class TeslaScannerNew:
    """新版Tesla扫描器 - 使用三表关系模型"""

    def __init__(self):
        pass

    def scan_and_import(self, usb_path: str) -> Dict:
        """扫描USB并导入事件数据到新的三表模型"""
        try:
            logger.info(f"开始扫描特斯拉USB (新模型): {usb_path}")

            scan_results = {
                "total_events": 0,
                "imported_events": 0,
                "skipped_events": 0,
                "errors": [],
                "folders_scanned": []
            }

            # 优先扫描重要事件文件夹
            priority_folders = [
                ("SavedClips", "manual"),
                ("SentryClips", "sentry")
            ]

            for folder_name, default_type in priority_folders:
                folder_path = os.path.join(usb_path, "TeslaCam", folder_name)
                if os.path.exists(folder_path):
                    logger.info(f"扫描文件夹: {folder_path}")
                    folder_result = self._scan_event_folder(folder_path, default_type, usb_path)
                    scan_results["folders_scanned"].append({
                        "folder": folder_name,
                        "path": folder_path,
                        **folder_result
                    })
                    scan_results["total_events"] += folder_result["events_found"]
                    scan_results["imported_events"] += folder_result["events_imported"]
                    scan_results["skipped_events"] += folder_result["events_skipped"]
                    scan_results["errors"].extend(folder_result["errors"])

            # 扫描RecentClips（日常片段） - 暂时跳过
            recent_folder = os.path.join(usb_path, "TeslaCam", "RecentClips")
            if os.path.exists(recent_folder):
                logger.info(f"扫描日常片段: {recent_folder} (暂未实现)")
                # TODO: 实现RecentClips的扫描逻辑

            logger.info(f"扫描完成 (新模型): {scan_results}")
            return scan_results

        except Exception as e:
            logger.error(f"扫描USB失败 (新模型): {e}")
            return {"error": str(e), "total_events": 0}

    def _scan_event_folder(self, parent_folder: str, default_event_type: str, usb_path: str) -> Dict:
        """扫描SavedClips/SentryClips文件夹，每个子文件夹是一个事件"""
        result = {
            "events_found": 0,
            "events_imported": 0,
            "events_skipped": 0,
            "errors": []
        }

        try:
            # 遍历每个事件文件夹
            for event_folder_name in os.listdir(parent_folder):
                event_folder_path = os.path.join(parent_folder, event_folder_name)

                # 跳过非目录
                if not os.path.isdir(event_folder_path):
                    continue

                # 验证文件夹名格式 (YYYY-MM-DD_HH-MM-SS)
                if not re.match(r'\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}', event_folder_name):
                    logger.warning(f"跳过非标准事件文件夹: {event_folder_name}")
                    continue

                logger.info(f"处理事件文件夹: {event_folder_name}")
                result["events_found"] += 1

                try:
                    event_result = self._process_event_folder(
                        event_folder_path,
                        event_folder_name,
                        default_event_type,
                        usb_path
                    )

                    if event_result and event_result.get("imported"):
                        result["events_imported"] += 1
                    else:
                        result["events_skipped"] += 1

                except Exception as e:
                    logger.error(f"处理事件文件夹失败 {event_folder_name}: {e}")
                    result["errors"].append(f"事件文件夹 {event_folder_name}: {str(e)}")
                    result["events_skipped"] += 1

        except Exception as e:
            logger.error(f"扫描事件文件夹失败 {parent_folder}: {e}")
            result["errors"].append(str(e))

        return result

    def _process_event_folder(self, event_folder_path: str, folder_name: str, default_event_type: str, usb_path: str) -> Optional[Dict]:
        """处理单个事件文件夹，使用新的三表模型"""
        try:
            # 解析事件时间戳
            event_timestamp = parse_event_folder(folder_name)

            # 读取event.json元数据
            event_json_path = os.path.join(event_folder_path, "event.json")
            event_metadata = {}
            city = None
            reason = None
            location_lat = None
            location_lng = None

            if os.path.exists(event_json_path):
                try:
                    with open(event_json_path, 'r', encoding='utf-8') as f:
                        event_metadata = json.load(f)

                    # 解析GPS信息
                    city = event_metadata.get("city")
                    reason = event_metadata.get("reason", default_event_type)
                    location_lat = float(event_metadata["est_lat"]) if event_metadata.get("est_lat") else None
                    location_lng = float(event_metadata["est_lon"]) if event_metadata.get("est_lon") else None

                    # 使用event.json中的时间戳（更准确）
                    if event_metadata.get("timestamp"):
                        event_timestamp = datetime.fromisoformat(event_metadata["timestamp"].replace("Z", "+00:00"))

                except Exception as e:
                    logger.warning(f"读取event.json失败 {event_json_path}: {e}")

            db = SessionLocal()
            try:
                # 检查事件是否已存在
                existing_event = db.query(Event).filter(
                    Event.event_folder == folder_name
                ).first()

                if existing_event:
                    db.close()
                    logger.info(f"事件已存在，跳过: {folder_name}")
                    return {"imported": False, "reason": "already_exists"}

                # 收集视频片段信息
                video_segments_data = self._collect_video_segments(event_folder_path)

                if not video_segments_data:
                    db.close()
                    logger.warning(f"事件文件夹中没有找到视频片段: {folder_name}")
                    return {"imported": False, "reason": "no_video_segments"}

                # 映射事件类型
                event_type_mapping = {
                    "user_interaction_honk": "manual",
                    "user_interaction_dashcam": "manual",
                    "sentry_mode_alert": "sentry",
                    "collision": "collision",
                    "emergency_braking": "emergency_brake"
                }
                mapped_event_type = event_type_mapping.get(reason, default_event_type)

                # 创建Event记录
                event = Event(
                    event_folder=folder_name,
                    timestamp=event_timestamp,
                    event_type=mapped_event_type,
                    location_lat=location_lat,
                    location_lng=location_lng,
                    city=city,
                    address=city,  # 暂时用城市作为地址
                    reason=reason,
                    event_metadata=json.dumps(event_metadata),
                    usb_mount_path=usb_path,
                    total_duration=len(video_segments_data) * 60,  # 假设每个片段60秒
                    segment_count=len(video_segments_data)
                )
                db.add(event)
                db.flush()  # 获取event.id

                # 创建VideoSegment和VideoFile记录
                for idx, segment_data in enumerate(video_segments_data):
                    timestamp_str = segment_data["timestamp"]
                    videos = segment_data["videos"]

                    # 创建VideoSegment
                    video_segment = VideoSegment(
                        event_id=event.id,
                        segment_timestamp=timestamp_str,
                        segment_datetime=parse_segment_timestamp(timestamp_str),
                        duration=60,  # 默认60秒
                        sequence_order=idx,
                        relative_path=os.path.relpath(
                            os.path.dirname(list(videos.values())[0]), usb_path
                        ) if videos else None
                    )
                    db.add(video_segment)
                    db.flush()  # 获取segment.id

                    # 创建VideoFile记录
                    for camera_position, source_path in videos.items():
                        if not source_path or not os.path.exists(source_path):
                            continue

                        camera_type = camera_position_to_type(camera_position)
                        filename = os.path.basename(source_path)
                        file_path = os.path.relpath(source_path, usb_path)

                        # 获取文件大小
                        try:
                            file_size = os.path.getsize(source_path)
                        except OSError:
                            file_size = None

                        video_file = VideoFile(
                            segment_id=video_segment.id,
                            camera_position=camera_position,
                            camera_type=camera_type,
                            filename=filename,
                            file_path=file_path,
                            file_size=file_size
                        )
                        db.add(video_file)

                db.commit()
                event_id = event.id

                logger.info(f"成功导入事件 (新模型): {folder_name}, ID: {event_id}, 片段数: {len(video_segments_data)}")
                return {"imported": True, "event_id": event_id, "segments": len(video_segments_data)}

            except Exception as e:
                db.rollback()
                raise e
            finally:
                db.close()

        except Exception as e:
            logger.error(f"处理事件文件夹失败 (新模型) {folder_name}: {e}")
            return None

    def _collect_video_segments(self, event_folder_path: str) -> List[Dict]:
        """收集事件文件夹中的所有视频片段，按时间戳分组和排序"""
        segments = {}

        # 扫描所有mp4文件
        for filename in os.listdir(event_folder_path):
            if not filename.endswith('.mp4'):
                continue

            # 解析文件名: YYYY-MM-DD_HH-MM-SS-{camera}.mp4
            match = re.match(r'(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})-(\w+)\.mp4', filename)
            if not match:
                logger.warning(f"无法解析视频文件名: {filename}")
                continue

            timestamp_str = match.group(1)
            camera = match.group(2)
            file_path = os.path.join(event_folder_path, filename)

            if timestamp_str not in segments:
                segments[timestamp_str] = {
                    "timestamp": timestamp_str,
                    "videos": {}
                }

            segments[timestamp_str]["videos"][camera] = file_path

        # 按时间戳排序
        sorted_segments = sorted(segments.values(), key=lambda x: x["timestamp"])
        return sorted_segments