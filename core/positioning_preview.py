"""
定位状态预览分析模块
用于解析NMEA文件并提取经纬度和定位状态信息
"""

import os
import re
from io import BytesIO
from typing import List, Dict, Tuple, Optional
from datetime import datetime, time
from pynmeagps import NMEAReader


class PositioningPreviewAnalyzer:
    """定位状态预览分析器"""

    def __init__(self):
        self.positioning_data: List[Dict] = []

    @staticmethod
    def errorhandler(err):
        """错误处理函数"""
        pass

    def parse_positioning_data(self, file_path: str) -> List[Dict]:
        """
        解析NMEA文件，提取定位状态和坐标信息

        Args:
            file_path: NMEA文件路径

        Returns:
            List[Dict]: 包含时间、经纬度、定位状态的数据列表
        """
        positioning_data = []

        try:
            with open(file_path, "rb") as f:
                content = f.read()

            # 提取GGA和RMC消息
            gga_rmc_match = (
                b"\r\n".join(
                    re.compile(
                        rb"\$?\w{2}GGA,[\w,.-]*?\*\w+|\$?\w{2}RMC,[\w,.-]*?\*\w+"
                    ).findall(content)
                )
                + b"\r\n"
            )

            if not gga_rmc_match.strip():
                return positioning_data

            gga_rmc_match_io = BytesIO(gga_rmc_match)
            nmr = NMEAReader(
                gga_rmc_match_io,
                validate=2,
                nmeaonly=False,
                quitonerror=1,
                errorhandler=self.errorhandler,
            )

            for raw, msg in nmr:
                if (
                    msg is None
                    or (not hasattr(msg, "time"))
                    or (not isinstance(msg.time, time))
                ):
                    continue

                if msg.msgID == "GGA":
                    if msg.lat != "" and msg.lon != "" and msg.quality != "":
                        lat = msg.lat
                        lon = msg.lon
                        quality = int(msg.quality)

                        # 构建数据点
                        data_point = {
                            "time": msg.time.strftime("%H:%M:%S.%f")[:-3],  # 保留毫秒
                            "latitude": float(lat),
                            "longitude": float(lon),
                            "quality": quality,
                            "timestamp": msg.time,
                        }
                        positioning_data.append(data_point)

        except Exception as e:
            print(f"解析文件 {file_path} 时出错: {e}")

        return positioning_data

    def get_quality_color(self, quality: int) -> str:
        """
        根据定位状态返回对应颜色

        Args:
            quality: 定位质量状态

        Returns:
            str: 颜色代码
        """
        color_map = {
            0: "#800080",  # 紫色 - 无效定位
            1: "#FFFF00",  # 黄色 - GPS定位
            2: "#808080",  # 灰色 - DGPS定位
            3: "#FFA500",  # 橘黄色 - PPS定位
            4: "#00FF00",  # 绿色 - RTK固定解
            5: "#0000FF",  # 蓝色 - RTK浮点解
            6: "#FF0000",  # 红色 - 估算定位
        }
        return color_map.get(quality, "#000000")  # 默认黑色

    def get_quality_name(self, quality: int) -> str:
        """
        根据定位状态返回对应名称

        Args:
            quality: 定位质量状态

        Returns:
            str: 状态名称
        """
        name_map = {
            0: "无效定位",
            1: "GPS定位",
            2: "DGPS定位",
            3: "PPS定位",
            4: "RTK固定解",
            5: "RTK浮点解",
            6: "估算定位",
        }
        return name_map.get(quality, "未知状态")

    def analyze_file(self, file_path: str) -> Dict:
        """
        分析单个文件的定位数据

        Args:
            file_path: 文件路径

        Returns:
            Dict: 分析结果
        """
        self.positioning_data = self.parse_positioning_data(file_path)

        if not self.positioning_data:
            return {"success": False, "message": "未找到有效的定位数据", "data": []}

        # 统计各状态的数量
        quality_stats = {}
        for point in self.positioning_data:
            quality = point["quality"]
            if quality not in quality_stats:
                quality_stats[quality] = 0
            quality_stats[quality] += 1

        return {
            "success": True,
            "message": f"成功解析 {len(self.positioning_data)} 个定位点",
            "data": self.positioning_data,
            "stats": quality_stats,
            "total_points": len(self.positioning_data),
        }
