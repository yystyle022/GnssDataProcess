"""
定位状态预览GUI组件
用于显示NMEA文件的定位轨迹和状态
"""

import os
import sys
from typing import Dict, List
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QFileDialog,
    QMessageBox,
    QProgressBar,
    QTextEdit,
    QScrollArea,
    QFrame,
    QGridLayout,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QPainter, QPen, QBrush, QColor, QFont

# 设置matplotlib日志级别，避免调试信息输出
import logging

logging.getLogger("matplotlib").setLevel(logging.WARNING)

import matplotlib.pyplot as plt
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import matplotlib

matplotlib.use("Qt5Agg")

# 导入分析模块
sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
from core.positioning_preview import PositioningPreviewAnalyzer


class AnalysisThread(QThread):
    """分析线程"""

    finished = Signal(dict)
    progress = Signal(str)

    def __init__(self, file_path: str):
        super().__init__()
        self.file_path = file_path
        self.analyzer = PositioningPreviewAnalyzer()

    def run(self):
        try:
            self.progress.emit("正在解析NMEA文件...")
            result = self.analyzer.analyze_file(self.file_path)
            self.finished.emit(result)
        except Exception as e:
            self.finished.emit(
                {"success": False, "message": f"分析失败: {str(e)}", "data": []}
            )


class TrajectoryCanvas(FigureCanvas):
    """轨迹显示画布"""

    def __init__(self, parent=None):
        # 设置为方形画布
        self.fig = Figure(figsize=(8, 8))
        super().__init__(self.fig)
        self.setParent(parent)
        self.ax = self.fig.add_subplot(111)
        # 设置画布保持正方形比例
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setup_plot()

        # 启用鼠标滚轮缩放功能
        self.enable_zoom()

    def enable_zoom(self):
        """启用鼠标滚轮缩放功能"""

        def on_scroll(event):
            if event.inaxes != self.ax:
                return

            # 获取当前坐标轴范围
            xlim = self.ax.get_xlim()
            ylim = self.ax.get_ylim()

            # 获取鼠标位置
            xdata = event.xdata
            ydata = event.ydata

            if xdata is None or ydata is None:
                return

            # 缩放因子
            zoom_factor = 0.9 if event.step > 0 else 1.1

            # 计算新的范围
            x_left = xlim[0]
            x_right = xlim[1]
            y_bottom = ylim[0]
            y_top = ylim[1]

            # 以鼠标位置为中心进行缩放
            new_x_left = xdata - (xdata - x_left) * zoom_factor
            new_x_right = xdata + (x_right - xdata) * zoom_factor
            new_y_bottom = ydata - (ydata - y_bottom) * zoom_factor
            new_y_top = ydata + (y_top - ydata) * zoom_factor

            # 设置新的坐标轴范围
            self.ax.set_xlim(new_x_left, new_x_right)
            self.ax.set_ylim(new_y_bottom, new_y_top)

            # 刷新画布
            self.draw()

        # 连接滚轮事件
        self.mpl_connect("scroll_event", on_scroll)

        # 添加拖拽平移功能
        self.press = None

        def on_press(event):
            if event.inaxes != self.ax:
                return
            self.press = (event.xdata, event.ydata)

        def on_motion(event):
            if self.press is None or event.inaxes != self.ax:
                return

            dx = event.xdata - self.press[0]
            dy = event.ydata - self.press[1]

            xlim = self.ax.get_xlim()
            ylim = self.ax.get_ylim()

            self.ax.set_xlim(xlim[0] - dx, xlim[1] - dx)
            self.ax.set_ylim(ylim[0] - dy, ylim[1] - dy)

            self.draw()

        def on_release(event):
            self.press = None

        # 连接鼠标事件
        self.mpl_connect("button_press_event", on_press)
        self.mpl_connect("motion_notify_event", on_motion)
        self.mpl_connect("button_release_event", on_release)

    def setup_plot(self):
        """设置绘图区域"""
        self.ax.set_xlabel("经度 (Longitude)", fontsize=10)
        self.ax.set_ylabel("纬度 (Latitude)", fontsize=10)
        self.ax.set_title("定位轨迹预览", fontsize=12, fontweight="bold")
        self.ax.grid(True, alpha=0.3)
        # 设置坐标轴等比例，保持方形显示
        self.ax.set_aspect("equal", adjustable="box")

        # 设置中文字体
        plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei"]
        plt.rcParams["axes.unicode_minus"] = False

    def plot_trajectory(self, data: List[Dict]):
        """绘制轨迹"""
        self.ax.clear()
        self.setup_plot()

        if not data:
            self.ax.text(
                0.5,
                0.5,
                "没有数据",
                ha="center",
                va="center",
                transform=self.ax.transAxes,
                fontsize=16,
            )
            self.draw()
            return

        # 按质量状态分组
        quality_groups = {}
        for point in data:
            quality = point["quality"]
            if quality not in quality_groups:
                quality_groups[quality] = {"lats": [], "lons": []}
            quality_groups[quality]["lats"].append(point["latitude"])
            quality_groups[quality]["lons"].append(point["longitude"])

        # 定义颜色和标签
        analyzer = PositioningPreviewAnalyzer()

        # 绘制各质量状态的点
        for quality in sorted(quality_groups.keys()):
            color = analyzer.get_quality_color(quality)
            name = analyzer.get_quality_name(quality)
            lats = quality_groups[quality]["lats"]
            lons = quality_groups[quality]["lons"]

            self.ax.scatter(
                lons,
                lats,
                c=color,
                s=8,
                alpha=0.8,
                label=f"{name} ({len(lats)}点)",
                edgecolors="black",
                linewidth=0.3,
            )

        # 添加图例
        if quality_groups:
            self.ax.legend(loc="upper right", fontsize=9)

            # 设置坐标轴范围
            all_lats = [point["latitude"] for point in data]
            all_lons = [point["longitude"] for point in data]

            if all_lats and all_lons:
                lat_range = max(all_lats) - min(all_lats)
                lon_range = max(all_lons) - min(all_lons)

                # 添加边距（缩小边距以允许更紧密的缩放）
                margin = max(lat_range, lon_range) * 0.02

                self.ax.set_xlim(min(all_lons) - margin, max(all_lons) + margin)
                self.ax.set_ylim(min(all_lats) - margin, max(all_lats) + margin)

        self.draw()


class PositioningPreviewWidget(QWidget):
    """定位状态预览主窗口"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("定位状态预览")
        self.setMinimumSize(1000, 700)
        self.current_file_path = ""
        self.analysis_thread = None
        self.init_ui()

    def init_ui(self):
        """初始化用户界面"""
        layout = QVBoxLayout()

        # 顶部文件选择区域
        top_layout = QHBoxLayout()

        # 文件选择
        file_label = QLabel("选择NMEA文件:")
        file_label.setFixedWidth(100)
        top_layout.addWidget(file_label)

        self.file_path_label = QLabel("未选择文件")
        self.file_path_label.setStyleSheet(
            "QLabel { border: 1px solid #ccc; padding: 5px; }"
        )
        top_layout.addWidget(self.file_path_label)

        self.browse_btn = QPushButton("浏览")
        self.browse_btn.setFixedWidth(80)
        self.browse_btn.clicked.connect(self.browse_file)
        top_layout.addWidget(self.browse_btn)

        self.preview_btn = QPushButton("开始预览")
        self.preview_btn.setFixedWidth(100)
        self.preview_btn.setEnabled(False)
        self.preview_btn.clicked.connect(self.start_preview)
        top_layout.addWidget(self.preview_btn)

        layout.addLayout(top_layout)

        # 轨迹显示画布（紧挨着文件选择行，设为方形）
        self.canvas = TrajectoryCanvas()
        # 设置画布为方形
        self.canvas.setMinimumSize(600, 600)
        self.canvas.setMaximumSize(800, 800)
        layout.addWidget(self.canvas)

        # 进度显示
        self.progress_label = QLabel("")
        layout.addWidget(self.progress_label)

        # 状态信息显示
        self.info_text = QTextEdit()
        self.info_text.setMaximumHeight(120)
        self.info_text.setReadOnly(True)
        layout.addWidget(self.info_text)

        self.setLayout(layout)

        # 设置样式
        self.setStyleSheet(
            """
            QWidget {
                font-family: "Microsoft YaHei", Arial, sans-serif;
            }
            QPushButton {
                padding: 8px 15px;
                background-color: #4CAF50;
                color: white;
                border: none;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
            QPushButton:disabled {
                background-color: #cccccc;
                color: #666666;
            }
            QLabel {
                font-size: 12px;
            }
        """
        )

    def browse_file(self):
        """浏览文件"""
        file_dialog = QFileDialog()
        file_path, _ = file_dialog.getOpenFileName(
            self,
            "选择NMEA文件",
            "",
            "NMEA文件 (*.nmea *.gga *.txt *.log);;所有文件 (*.*)",
        )

        if file_path:
            self.current_file_path = file_path
            self.file_path_label.setText(os.path.basename(file_path))
            self.preview_btn.setEnabled(True)
            self.info_text.clear()

    def start_preview(self):
        """开始预览"""
        if not self.current_file_path or not os.path.exists(self.current_file_path):
            QMessageBox.warning(self, "警告", "请先选择有效的NMEA文件!")
            return

        # 禁用按钮
        self.preview_btn.setEnabled(False)
        self.browse_btn.setEnabled(False)

        # 启动分析线程
        self.analysis_thread = AnalysisThread(self.current_file_path)
        self.analysis_thread.progress.connect(self.update_progress)
        self.analysis_thread.finished.connect(self.on_analysis_finished)
        self.analysis_thread.start()

    def update_progress(self, message: str):
        """更新进度"""
        self.progress_label.setText(message)

    def on_analysis_finished(self, result: Dict):
        """分析完成处理"""
        # 重新启用按钮
        self.preview_btn.setEnabled(True)
        self.browse_btn.setEnabled(True)
        self.progress_label.setText("")

        if result["success"]:
            # 显示轨迹
            self.canvas.plot_trajectory(result["data"])

            # 显示统计信息
            info_text = f"文件: {os.path.basename(self.current_file_path)}\n"
            info_text += f"总定位点数: {result['total_points']}\n"
            info_text += "各状态统计:\n"

            analyzer = PositioningPreviewAnalyzer()
            for quality, count in sorted(result["stats"].items()):
                name = analyzer.get_quality_name(quality)
                percentage = (count / result["total_points"]) * 100
                info_text += f"  {name}: {count}点 ({percentage:.1f}%)\n"

            self.info_text.setText(info_text)

            QMessageBox.information(self, "成功", result["message"])
        else:
            QMessageBox.warning(self, "错误", result["message"])
            self.info_text.setText(f"分析失败: {result['message']}")


def main():
    """测试函数"""
    from PySide6.QtWidgets import QApplication
    import sys

    app = QApplication(sys.argv)
    window = PositioningPreviewWidget()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
