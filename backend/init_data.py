from app.models.database import SessionLocal, create_tables, Event
from datetime import datetime, timedelta
import json

def init_sample_data():
    """初始化示例数据"""
    create_tables()

    db = SessionLocal()

    # 检查是否已有数据
    if db.query(Event).count() > 0:
        print("数据已存在，跳过初始化")
        db.close()
        return

    # 创建示例事件数据
    sample_events = [
        {
            "timestamp": datetime.now() - timedelta(days=1, hours=2),
            "event_type": "collision",
            "location_lat": 39.9042,
            "location_lng": 116.4074,
            "address": "北京市朝阳区建国门外大街",
            "front_video": "2024-09-23_14-30-15-front.mp4",
            "back_video": "2024-09-23_14-30-15-back.mp4",
            "left_video": "2024-09-23_14-30-15-left.mp4",
            "right_video": "2024-09-23_14-30-15-right.mp4",
            "duration": 60,
            "event_metadata": json.dumps({"severity": "high", "speed": 45})
        },
        {
            "timestamp": datetime.now() - timedelta(days=2, hours=5),
            "event_type": "emergency_brake",
            "location_lat": 39.9889,
            "location_lng": 116.3975,
            "address": "北京市西城区西单北大街",
            "front_video": "2024-09-22_11-15-32-front.mp4",
            "back_video": "2024-09-22_11-15-32-back.mp4",
            "left_video": "2024-09-22_11-15-32-left.mp4",
            "right_video": "2024-09-22_11-15-32-right.mp4",
            "duration": 45,
            "event_metadata": json.dumps({"brake_force": 0.8, "speed": 35})
        },
        {
            "timestamp": datetime.now() - timedelta(days=3, hours=1),
            "event_type": "manual",
            "location_lat": 39.9163,
            "location_lng": 116.3972,
            "address": "北京市西城区复兴门内大街",
            "front_video": "2024-09-21_16-45-18-front.mp4",
            "back_video": "2024-09-21_16-45-18-back.mp4",
            "left_video": "2024-09-21_16-45-18-left.mp4",
            "right_video": "2024-09-21_16-45-18-right.mp4",
            "duration": 90,
            "event_metadata": json.dumps({"user_note": "有趣的路况"})
        },
        {
            "timestamp": datetime.now() - timedelta(days=4, hours=8),
            "event_type": "sentry",
            "location_lat": 39.9075,
            "location_lng": 116.3974,
            "address": "北京市西城区宣武门外大街",
            "front_video": "2024-09-20_09-20-05-front.mp4",
            "back_video": "2024-09-20_09-20-05-back.mp4",
            "left_video": "2024-09-20_09-20-05-left.mp4",
            "right_video": "2024-09-20_09-20-05-right.mp4",
            "duration": 120,
            "event_metadata": json.dumps({"alert_type": "movement_detected"})
        }
    ]

    # 插入数据
    for event_data in sample_events:
        event = Event(**event_data)
        db.add(event)

    db.commit()
    db.close()

    print(f"成功创建 {len(sample_events)} 条示例事件数据")

if __name__ == "__main__":
    init_sample_data()