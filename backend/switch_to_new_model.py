#!/usr/bin/env python3
"""
切换到新数据模型的脚本
"""

import os
import shutil
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def switch_to_new_model():
    """切换到新的三表模型"""
    try:
        logger.info("开始切换到新的三表模型...")

        # 1. 备份原文件
        files_to_backup = [
            "app/models/database.py",
            "app/services/tesla_scanner.py",
            "app/api/admin.py"
        ]

        for file_path in files_to_backup:
            if os.path.exists(file_path):
                backup_path = f"{file_path}.backup"
                shutil.copy2(file_path, backup_path)
                logger.info(f"备份文件: {file_path} -> {backup_path}")

        # 2. 替换为新文件
        replacements = [
            ("app/models/database_new.py", "app/models/database.py"),
            ("app/services/tesla_scanner_new.py", "app/services/tesla_scanner.py"),
            ("app/api/admin_new.py", "app/api/admin.py")
        ]

        for source, target in replacements:
            if os.path.exists(source):
                shutil.copy2(source, target)
                logger.info(f"替换文件: {source} -> {target}")
            else:
                logger.warning(f"源文件不存在: {source}")

        logger.info("✅ 切换到新模型完成！")
        logger.info("请重启后端服务以应用更改。")

        return True

    except Exception as e:
        logger.error(f"切换失败: {e}")
        return False

def rollback_to_old_model():
    """回滚到旧模型"""
    try:
        logger.info("开始回滚到旧模型...")

        backup_files = [
            "app/models/database.py.backup",
            "app/services/tesla_scanner.py.backup",
            "app/api/admin.py.backup"
        ]

        target_files = [
            "app/models/database.py",
            "app/services/tesla_scanner.py",
            "app/api/admin.py"
        ]

        for backup_file, target_file in zip(backup_files, target_files):
            if os.path.exists(backup_file):
                shutil.copy2(backup_file, target_file)
                logger.info(f"恢复文件: {backup_file} -> {target_file}")
            else:
                logger.warning(f"备份文件不存在: {backup_file}")

        logger.info("✅ 回滚到旧模型完成！")
        return True

    except Exception as e:
        logger.error(f"回滚失败: {e}")
        return False

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法:")
        print("  python switch_to_new_model.py new    # 切换到新模型")
        print("  python switch_to_new_model.py old    # 回滚到旧模型")
        sys.exit(1)

    action = sys.argv[1].lower()

    if action == "new":
        success = switch_to_new_model()
    elif action == "old":
        success = rollback_to_old_model()
    else:
        print("无效参数，请使用 'new' 或 'old'")
        sys.exit(1)

    if success:
        print("操作成功完成！")
        exit(0)
    else:
        print("操作失败！")
        exit(1)