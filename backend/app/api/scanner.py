from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict, List
from app.services.usb_monitor import usb_monitor
import logging

logger = logging.getLogger(__name__)
router = APIRouter()

class ScanRequest(BaseModel):
    path: Optional[str] = None
    auto_start_monitoring: bool = True

class ScanStatus(BaseModel):
    is_monitoring: bool
    scan_in_progress: bool
    last_scan_result: Optional[Dict] = None

# 全局状态存储
scan_status = {
    "is_monitoring": False,
    "scan_in_progress": False,
    "last_scan_result": None
}

@router.get("/scanner/status", response_model=ScanStatus)
async def get_scanner_status():
    """获取扫描器状态"""
    return ScanStatus(
        is_monitoring=usb_monitor.is_monitoring,
        scan_in_progress=scan_status["scan_in_progress"],
        last_scan_result=scan_status["last_scan_result"]
    )

@router.post("/scanner/start-monitoring")
async def start_monitoring():
    """启动USB监控"""
    try:
        usb_monitor.start_monitoring()
        scan_status["is_monitoring"] = True
        return {"message": "USB监控已启动", "status": "success"}
    except Exception as e:
        logger.error(f"启动监控失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/scanner/stop-monitoring")
async def stop_monitoring():
    """停止USB监控"""
    try:
        usb_monitor.stop_monitoring()
        scan_status["is_monitoring"] = False
        return {"message": "USB监控已停止", "status": "success"}
    except Exception as e:
        logger.error(f"停止监控失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/scanner/manual-scan")
async def manual_scan(request: ScanRequest, background_tasks: BackgroundTasks):
    """手动扫描"""
    if scan_status["scan_in_progress"]:
        raise HTTPException(status_code=409, detail="扫描正在进行中")

    try:
        scan_status["scan_in_progress"] = True

        # 在后台执行扫描
        background_tasks.add_task(
            execute_scan,
            request.path
        )

        return {
            "message": "扫描已启动",
            "status": "started"
        }

    except Exception as e:
        scan_status["scan_in_progress"] = False
        logger.error(f"启动扫描失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/scanner/devices")
async def get_connected_devices():
    """获取已连接的存储设备"""
    try:
        devices = usb_monitor.get_mounted_volumes()
        tesla_devices = []

        for device in devices:
            if usb_monitor.is_tesla_dashcam_usb(device['mount_point']):
                tesla_devices.append({
                    **device,
                    'is_tesla_dashcam': True
                })
            else:
                tesla_devices.append({
                    **device,
                    'is_tesla_dashcam': False
                })

        return {
            "total_devices": len(devices),
            "tesla_devices": len([d for d in tesla_devices if d['is_tesla_dashcam']]),
            "devices": tesla_devices
        }

    except Exception as e:
        logger.error(f"获取设备列表失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

async def execute_scan(path: Optional[str] = None):
    """执行扫描任务"""
    try:
        logger.info(f"开始执行扫描任务，路径: {path}")

        result = usb_monitor.manual_scan(path)

        scan_status["last_scan_result"] = {
            "timestamp": str(datetime.now()),
            "path": path,
            "result": result
        }

        logger.info(f"扫描完成: {result}")

    except Exception as e:
        logger.error(f"扫描任务失败: {e}")
        scan_status["last_scan_result"] = {
            "timestamp": str(datetime.now()),
            "path": path,
            "error": str(e)
        }
    finally:
        scan_status["scan_in_progress"] = False

# 导入datetime
from datetime import datetime