from sqlalchemy import create_engine, Column, Integer, String, DateTime, Float, Text, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from datetime import datetime

SQLITE_DATABASE_URL = "sqlite:///./database.db"

engine = create_engine(SQLITE_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class Event(Base):
    """事件表 - 每个事件对应一个文件夹（如：2024-02-20_15-01-28）"""
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True)
    # 事件基本信息
    event_folder = Column(String, unique=True, index=True)  # 2024-02-20_15-01-28
    timestamp = Column(DateTime, index=True)                # 事件发生时间
    event_type = Column(String, index=True)                 # collision, emergency_brake, manual, sentry

    # GPS和位置信息
    location_lat = Column(Float, nullable=True)
    location_lng = Column(Float, nullable=True)
    city = Column(String, nullable=True)
    address = Column(String, nullable=True)

    # 触发原因和元数据
    reason = Column(String, nullable=True)                   # user_interaction_honk, sentry_mode_alert等
    event_metadata = Column(Text, nullable=True)             # 原始event.json数据

    # USB信息
    usb_mount_path = Column(String, nullable=True)           # USB挂载路径

    # 统计信息
    total_duration = Column(Integer, default=0)              # 总时长(秒)
    segment_count = Column(Integer, default=0)               # 时间片段数量

    # 创建和更新时间
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # 关系
    video_segments = relationship("VideoSegment", back_populates="event", cascade="all, delete-orphan")

class VideoSegment(Base):
    """视频片段表 - 每个时间片段（如：2024-02-20_14-50-51）"""
    __tablename__ = "video_segments"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id"), nullable=False, index=True)

    # 时间片段信息
    segment_timestamp = Column(String, nullable=False)       # 2024-02-20_14-50-51
    segment_datetime = Column(DateTime, nullable=False)      # 解析后的时间
    duration = Column(Integer, default=60)                   # 片段时长(秒)，通常60秒
    sequence_order = Column(Integer, default=0)              # 在事件中的顺序

    # USB路径信息
    relative_path = Column(String, nullable=True)            # 相对于USB根目录的路径

    # 关系
    event = relationship("Event", back_populates="video_segments")
    video_files = relationship("VideoFile", back_populates="segment", cascade="all, delete-orphan")

class VideoFile(Base):
    """视频文件表 - 单个摄像头视频文件"""
    __tablename__ = "video_files"

    id = Column(Integer, primary_key=True, index=True)
    segment_id = Column(Integer, ForeignKey("video_segments.id"), nullable=False, index=True)

    # 摄像头信息
    camera_position = Column(String, nullable=False)         # front, back, left_repeater, right_repeater
    camera_type = Column(String, nullable=False)             # front, back, left, right (规范化后)

    # 文件信息
    filename = Column(String, nullable=False)                # 2024-02-20_14-50-51-front.mp4
    file_path = Column(String, nullable=False)               # 相对于USB的完整路径
    file_size = Column(Integer, nullable=True)               # 文件大小（字节）

    # 关系
    segment = relationship("VideoSegment", back_populates="video_files")

# 兼容性：保留旧的Event类作为视图或迁移用途
class LegacyEvent(Base):
    """旧版事件表 - 用于数据迁移和兼容性"""
    __tablename__ = "legacy_events"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    event_type = Column(String, index=True)
    location_lat = Column(Float, nullable=True)
    location_lng = Column(Float, nullable=True)
    address = Column(String, nullable=True)
    event_folder = Column(String, nullable=True)
    usb_mount_path = Column(String, nullable=True)
    video_segments = Column(Text, nullable=True)  # JSON
    front_video = Column(String, nullable=True)
    back_video = Column(String, nullable=True)
    left_video = Column(String, nullable=True)
    right_video = Column(String, nullable=True)
    duration = Column(Integer, default=60)
    city = Column(String, nullable=True)
    reason = Column(String, nullable=True)
    event_metadata = Column(Text, nullable=True)

def create_tables():
    """创建所有表"""
    Base.metadata.create_all(bind=engine)

def get_db():
    """获取数据库会话"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# 辅助函数
def camera_position_to_type(position: str) -> str:
    """将摄像头位置映射为标准类型"""
    mapping = {
        'front': 'front',
        'back': 'back',
        'left_repeater': 'left',
        'right_repeater': 'right'
    }
    return mapping.get(position, position)

def parse_segment_timestamp(timestamp_str: str) -> datetime:
    """解析时间片段字符串为datetime对象"""
    try:
        return datetime.strptime(timestamp_str, '%Y-%m-%d_%H-%M-%S')
    except ValueError:
        # 如果解析失败，返回当前时间
        return datetime.utcnow()

def parse_event_folder(folder_name: str) -> datetime:
    """解析事件文件夹名称为datetime对象"""
    try:
        return datetime.strptime(folder_name, '%Y-%m-%d_%H-%M-%S')
    except ValueError:
        return datetime.utcnow()