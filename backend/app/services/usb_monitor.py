import os
import time
import subprocess
import threading
from typing import List, Dict, Optional
import logging
from pathlib import Path
import json
from datetime import datetime
from app.services.tesla_scanner import TeslaScanner

logger = logging.getLogger(__name__)

class USBMonitor:
    def __init__(self, scan_interval: int = 2):
        self.scan_interval = scan_interval
        self.is_monitoring = False
        self.known_devices = set()
        self.scanner = TeslaScanner()
        self._monitor_thread = None

    def get_mounted_volumes(self) -> List[Dict]:
        """获取所有已挂载的存储设备"""
        volumes = []

        try:
            # macOS 使用 df 命令获取挂载点
            if os.name == 'posix' and os.uname().sysname == 'Darwin':
                result = subprocess.run(['df', '-h'], capture_output=True, text=True)
                if result.returncode == 0:
                    lines = result.stdout.strip().split('\n')[1:]  # 跳过标题行
                    for line in lines:
                        if '/Volumes/' in line:
                            # 处理可能包含空格的挂载点
                            parts = line.split()
                            if len(parts) >= 6:
                                # 找到 /Volumes/ 的位置
                                volumes_index = None
                                for i, part in enumerate(parts):
                                    if '/Volumes/' in part:
                                        volumes_index = i
                                        break

                                if volumes_index is not None:
                                    # 重新组合挂载点路径（可能包含空格）
                                    mount_point = ' '.join(parts[volumes_index:])
                                    volumes.append({
                                        'device': parts[0],
                                        'size': parts[1],
                                        'used': parts[2],
                                        'available': parts[3],
                                        'mount_point': mount_point,
                                        'name': os.path.basename(mount_point)
                                    })
                                    logger.info(f"发现挂载设备: {mount_point}")

            # Linux 使用 lsblk
            elif os.name == 'posix':
                result = subprocess.run(['lsblk', '-J', '-o', 'NAME,SIZE,MOUNTPOINT,LABEL'],
                                      capture_output=True, text=True)
                if result.returncode == 0:
                    data = json.loads(result.stdout)
                    for device in data.get('blockdevices', []):
                        self._extract_mountpoints(device, volumes)

        except Exception as e:
            logger.error(f"获取挂载设备失败: {e}")

        return volumes

    def _extract_mountpoints(self, device: Dict, volumes: List[Dict]):
        """递归提取挂载点信息"""
        if device.get('mountpoint'):
            volumes.append({
                'device': f"/dev/{device['name']}",
                'size': device.get('size', 'Unknown'),
                'mount_point': device['mountpoint'],
                'name': device.get('label', device['name'])
            })

        # 处理分区
        for child in device.get('children', []):
            self._extract_mountpoints(child, volumes)

    def is_tesla_dashcam_usb(self, mount_point: str) -> bool:
        """检查是否为特斯拉行车记录仪USB"""
        tesla_folders = ['TeslaCam', 'SentryClips', 'SavedClips', 'RecentClips']

        for folder in tesla_folders:
            if os.path.exists(os.path.join(mount_point, folder)):
                logger.info(f"发现特斯拉行车记录仪USB: {mount_point}")
                return True
        return False

    def start_monitoring(self):
        """开始监控USB设备"""
        if self.is_monitoring:
            return

        self.is_monitoring = True
        self._monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._monitor_thread.start()
        logger.info("USB监控已启动")

    def stop_monitoring(self):
        """停止监控USB设备"""
        self.is_monitoring = False
        if self._monitor_thread:
            self._monitor_thread.join()
        logger.info("USB监控已停止")

    def _monitor_loop(self):
        """监控循环"""
        while self.is_monitoring:
            try:
                current_volumes = self.get_mounted_volumes()
                current_devices = {vol['mount_point'] for vol in current_volumes}

                # 检查新插入的设备
                new_devices = current_devices - self.known_devices
                for mount_point in new_devices:
                    logger.info(f"检测到新设备: {mount_point}")
                    if self.is_tesla_dashcam_usb(mount_point):
                        logger.info(f"开始扫描特斯拉行车记录仪: {mount_point}")
                        threading.Thread(
                            target=self.scanner.scan_and_import,
                            args=(mount_point,),
                            daemon=True
                        ).start()

                # 检查移除的设备
                removed_devices = self.known_devices - current_devices
                for mount_point in removed_devices:
                    logger.info(f"设备已移除: {mount_point}")

                self.known_devices = current_devices
                time.sleep(self.scan_interval)

            except Exception as e:
                logger.error(f"USB监控错误: {e}")
                time.sleep(self.scan_interval)

    def manual_scan(self, path: str = None) -> Dict:
        """手动扫描指定路径或所有挂载设备"""
        if path:
            if self.is_tesla_dashcam_usb(path):
                return self.scanner.scan_and_import(path)
            else:
                return {"error": "不是有效的特斯拉行车记录仪USB"}

        # 扫描所有挂载设备
        volumes = self.get_mounted_volumes()
        results = []

        for volume in volumes:
            if self.is_tesla_dashcam_usb(volume['mount_point']):
                result = self.scanner.scan_and_import(volume['mount_point'])
                results.append({
                    'device': volume,
                    'scan_result': result
                })

        return {"scanned_devices": results}

# 全局实例
usb_monitor = USBMonitor()