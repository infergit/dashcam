import os
import ffmpeg
import asyncio
from typing import List, Optional
from datetime import datetime

class ExportService:
    def __init__(self, output_dir: str = "exports"):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    async def export_single_video(
        self,
        input_path: str,
        output_path: str,
        start_time: Optional[float] = None,
        duration: Optional[float] = None,
        speed: float = 1.0
    ) -> str:
        """导出单个视频"""
        try:
            input_stream = ffmpeg.input(input_path)

            # 应用时间裁剪
            if start_time is not None:
                input_stream = input_stream.filter('ss', start_time)
            if duration is not None:
                input_stream = input_stream.filter('t', duration)

            # 应用速度调整
            if speed != 1.0:
                input_stream = input_stream.filter('setpts', f'{1/speed}*PTS')

            # 输出配置
            output = ffmpeg.output(
                input_stream,
                output_path,
                vcodec='libx264',
                acodec='aac',
                **{'crf': '23', 'preset': 'fast'}
            )

            # 执行导出
            await asyncio.create_subprocess_exec(
                *ffmpeg.compile(output, overwrite_output=True),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            return output_path

        except Exception as e:
            raise Exception(f"视频导出失败: {str(e)}")

    async def export_multi_view(
        self,
        video_paths: dict,
        output_path: str,
        layout: str = "2x2",
        start_time: Optional[float] = None,
        duration: Optional[float] = None,
        speed: float = 1.0
    ) -> str:
        """导出多视角合成视频"""
        try:
            inputs = []
            filters = []

            # 处理每个视角的视频
            positions = ['front', 'back', 'left', 'right']
            for i, pos in enumerate(positions):
                if pos in video_paths and video_paths[pos]:
                    input_stream = ffmpeg.input(video_paths[pos])

                    # 应用时间和速度调整
                    if start_time is not None:
                        input_stream = input_stream.filter('ss', start_time)
                    if duration is not None:
                        input_stream = input_stream.filter('t', duration)
                    if speed != 1.0:
                        input_stream = input_stream.filter('setpts', f'{1/speed}*PTS')

                    # 调整分辨率
                    scaled = input_stream.filter('scale', 640, 480)
                    inputs.append(scaled)

            if len(inputs) < 2:
                raise Exception("至少需要2个视角的视频")

            # 创建2x2布局
            if layout == "2x2" and len(inputs) >= 4:
                # 上排两个视频
                top = ffmpeg.filter(inputs[0], inputs[1], 'hstack')
                # 下排两个视频
                bottom = ffmpeg.filter(inputs[2], inputs[3], 'hstack')
                # 上下合并
                final = ffmpeg.filter(top, bottom, 'vstack')
            else:
                # 简单的横向排列
                final = ffmpeg.filter(*inputs[:2], 'hstack')

            # 输出
            output = ffmpeg.output(
                final,
                output_path,
                vcodec='libx264',
                acodec='aac',
                **{'crf': '23', 'preset': 'fast'}
            )

            # 执行导出
            process = await asyncio.create_subprocess_exec(
                *ffmpeg.compile(output, overwrite_output=True),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            await process.wait()
            return output_path

        except Exception as e:
            raise Exception(f"多视角视频导出失败: {str(e)}")

    def get_export_path(self, event_id: int, export_type: str) -> str:
        """生成导出文件路径"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"event_{event_id}_{export_type}_{timestamp}.mp4"
        return os.path.join(self.output_dir, filename)

export_service = ExportService()