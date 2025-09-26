#!/usr/bin/env python3
"""
数据迁移脚本：从旧的单表模型迁移到新的三表关系模型
"""

import os
import json
import logging
from datetime import datetime
from sqlalchemy.orm import Session

# 导入新旧模型
from app.models.database import Event as OldEvent, SessionLocal as OldSessionLocal, engine as old_engine
from app.models.database_new import (
    Event, VideoSegment, VideoFile, LegacyEvent,
    SessionLocal, create_tables,
    camera_position_to_type, parse_segment_timestamp, parse_event_folder
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def backup_old_data():
    """备份旧数据到legacy_events表"""
    logger.info("开始备份旧数据...")

    # 创建新表结构
    create_tables()

    # 获取旧数据
    old_db = OldSessionLocal()
    new_db = SessionLocal()

    try:
        old_events = old_db.query(OldEvent).all()
        logger.info(f"找到 {len(old_events)} 条旧事件记录")

        for old_event in old_events:
            # 复制到legacy表
            legacy_event = LegacyEvent(
                id=old_event.id,
                timestamp=old_event.timestamp,
                event_type=old_event.event_type,
                location_lat=old_event.location_lat,
                location_lng=old_event.location_lng,
                address=old_event.address,
                event_folder=old_event.event_folder,
                usb_mount_path=getattr(old_event, 'usb_mount_path', None),
                video_segments=old_event.video_segments,
                front_video=old_event.front_video,
                back_video=old_event.back_video,
                left_video=old_event.left_video,
                right_video=old_event.right_video,
                duration=old_event.duration,
                city=old_event.city,
                reason=old_event.reason,
                event_metadata=old_event.event_metadata
            )
            new_db.add(legacy_event)

        new_db.commit()
        logger.info("旧数据备份完成")

    except Exception as e:
        new_db.rollback()
        logger.error(f"备份失败: {e}")
        raise
    finally:
        old_db.close()
        new_db.close()

def migrate_to_new_structure():
    """将旧数据迁移到新的三表结构"""
    logger.info("开始迁移到新结构...")

    new_db = SessionLocal()

    try:
        # 从legacy表读取数据
        legacy_events = new_db.query(LegacyEvent).all()
        migrated_count = 0

        for legacy_event in legacy_events:
            try:
                # 创建新的Event记录
                new_event = Event(
                    event_folder=legacy_event.event_folder or f"legacy_{legacy_event.id}",
                    timestamp=legacy_event.timestamp or datetime.utcnow(),
                    event_type=legacy_event.event_type or 'unknown',
                    location_lat=legacy_event.location_lat,
                    location_lng=legacy_event.location_lng,
                    city=legacy_event.city,
                    address=legacy_event.address,
                    reason=legacy_event.reason,
                    event_metadata=legacy_event.event_metadata,
                    usb_mount_path=legacy_event.usb_mount_path,
                    total_duration=legacy_event.duration or 60,
                    segment_count=1  # 旧记录假设只有1个片段
                )
                new_db.add(new_event)
                new_db.flush()  # 获取event.id

                # 解析video_segments JSON（如果存在）
                segments_data = []
                if legacy_event.video_segments:
                    try:
                        segments_data = json.loads(legacy_event.video_segments)
                        if not isinstance(segments_data, list):
                            segments_data = [segments_data] if segments_data else []
                    except (json.JSONDecodeError, TypeError):
                        segments_data = []

                # 如果没有segments数据，使用兼容性字段创建一个片段
                if not segments_data and any([
                    legacy_event.front_video,
                    legacy_event.back_video,
                    legacy_event.left_video,
                    legacy_event.right_video
                ]):
                    # 从事件文件夹推断时间戳
                    if legacy_event.event_folder:
                        timestamp_str = legacy_event.event_folder
                    else:
                        timestamp_str = legacy_event.timestamp.strftime('%Y-%m-%d_%H-%M-%S') if legacy_event.timestamp else '1970-01-01_00-00-00'

                    segments_data = [{
                        "timestamp": timestamp_str,
                        "videos": {
                            "front": legacy_event.front_video,
                            "back": legacy_event.back_video,
                            "left": legacy_event.left_video,
                            "right": legacy_event.right_video
                        }
                    }]

                # 创建VideoSegment和VideoFile记录
                for idx, segment_data in enumerate(segments_data):
                    timestamp_str = segment_data.get("timestamp", "unknown")
                    videos = segment_data.get("videos", {})

                    # 创建VideoSegment
                    video_segment = VideoSegment(
                        event_id=new_event.id,
                        segment_timestamp=timestamp_str,
                        segment_datetime=parse_segment_timestamp(timestamp_str),
                        duration=60,  # 默认60秒
                        sequence_order=idx
                    )
                    new_db.add(video_segment)
                    new_db.flush()  # 获取segment.id

                    # 创建VideoFile记录
                    for camera_position, filename in videos.items():
                        if filename:
                            camera_type = camera_position_to_type(camera_position)

                            video_file = VideoFile(
                                segment_id=video_segment.id,
                                camera_position=camera_position,
                                camera_type=camera_type,
                                filename=filename,
                                file_path=filename  # 旧记录中可能是相对路径
                            )
                            new_db.add(video_file)

                migrated_count += 1

            except Exception as e:
                logger.error(f"迁移事件 {legacy_event.id} 失败: {e}")
                continue

        new_db.commit()
        logger.info(f"成功迁移 {migrated_count} 条事件记录")

    except Exception as e:
        new_db.rollback()
        logger.error(f"迁移失败: {e}")
        raise
    finally:
        new_db.close()

def verify_migration():
    """验证迁移结果"""
    logger.info("验证迁移结果...")

    new_db = SessionLocal()

    try:
        events_count = new_db.query(Event).count()
        segments_count = new_db.query(VideoSegment).count()
        files_count = new_db.query(VideoFile).count()
        legacy_count = new_db.query(LegacyEvent).count()

        logger.info(f"迁移结果:")
        logger.info(f"  - 事件数量: {events_count}")
        logger.info(f"  - 视频片段数量: {segments_count}")
        logger.info(f"  - 视频文件数量: {files_count}")
        logger.info(f"  - 备份记录数量: {legacy_count}")

        # 验证关系完整性
        orphaned_segments = new_db.query(VideoSegment).filter(
            ~VideoSegment.event_id.in_(
                new_db.query(Event.id)
            )
        ).count()

        orphaned_files = new_db.query(VideoFile).filter(
            ~VideoFile.segment_id.in_(
                new_db.query(VideoSegment.id)
            )
        ).count()

        if orphaned_segments > 0:
            logger.warning(f"发现 {orphaned_segments} 个孤立的视频片段")
        if orphaned_files > 0:
            logger.warning(f"发现 {orphaned_files} 个孤立的视频文件")

        if orphaned_segments == 0 and orphaned_files == 0:
            logger.info("✅ 迁移完整性验证通过")

    finally:
        new_db.close()

def main():
    """主迁移流程"""
    logger.info("开始数据模型迁移...")

    try:
        # 步骤1：备份旧数据
        backup_old_data()

        # 步骤2：迁移到新结构
        migrate_to_new_structure()

        # 步骤3：验证迁移
        verify_migration()

        logger.info("🎉 数据迁移完成！")
        logger.info("注意：旧数据已备份到 legacy_events 表，请确认新模型工作正常后再删除。")

    except Exception as e:
        logger.error(f"迁移失败: {e}")
        return 1

    return 0

if __name__ == "__main__":
    exit(main())