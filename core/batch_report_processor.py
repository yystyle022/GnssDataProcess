"""
批量报告处理模块
用于批量处理测试数据、真值数据和时间文件，生成Excel报告
"""

import os
import re
import datetime
import openpyxl
import traceback
from pathlib import Path
from PySide6.QtCore import QObject, Signal, QThread
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QTextEdit,
    QFileDialog,
    QMessageBox,
    QProgressBar,
    QListWidget,
    QListWidgetItem,
    QGroupBox,
    QGridLayout,
    QDialog,
)
from core.report_backend import AnalysisReport


class HelpDialog(QDialog):
    """使用帮助对话框"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("批量报告处理 - 使用帮助")
        self.setFixedSize(600, 500)
        self.setup_ui()

    def setup_ui(self):
        """设置帮助界面"""
        layout = QVBoxLayout(self)

        # 标题
        title_label = QLabel("使用规则描述")
        title_label.setStyleSheet(
            "font-size: 14px; font-weight: bold; margin-bottom: 10px;"
        )
        layout.addWidget(title_label)

        # 帮助内容
        help_text = QTextEdit()
        help_text.setReadOnly(True)
        help_content = """
<h3>文件命名规则：</h3>
<ul>
<li><b>真值文件：</b>文件名称需要带有"真值"2个字</li>
<li><b>时间文件：</b>文件名称需要带有"时间"2个字</li>
<li><b>测试文件：</b>文件名称无特殊要求</li>
</ul>

<h3>时间文件格式：</h3>
<p>时间文件内的格式如下：</p>
<pre>
20250906 RTK
044057-045438 花地大道（空旷）
045806-050216 滨江林荫路
050216-051322 解放大桥高架下
052428-052826 沿江林荫路
052846-054559 内环高架下
054559-060228 CBD城市峡谷
060510-061404 新港东路（空旷）
061404-064830 出地库
064855-070651 新港东路一
070753-071223 广州环城高速（开阔）
071259-072034 南沙快速（开阔）
072152-072832 广台高速（开阔）
</pre>

<h3>格式说明：</h3>
<ul>
<li><b>第一行：</b>日期和类型，格式为"YYYYMMDD RTK"</li>
<li><b>后续行：</b>时间段-时间段 场景名称，时间格式为HHMMSS</li>
<li>每个时间段会生成一个独立的Excel报告文件</li>
</ul>

<h3>数据格式支持：</h3>
<p><b>目前只支持NMEA格式的数据</b></p>

<h3>误差补偿：</h3>
<ul>
<li><b>水平误差补偿：</b>正值表示向外补偿（单位：米）</li>
<li><b>垂直误差补偿：</b>正值表示向上补偿（单位：米）</li>
<li>误差补偿将应用于所有测试文件的精度计算中</li>
</ul>
        """
        help_text.setHtml(help_content)
        layout.addWidget(help_text)

        # 关闭按钮
        close_layout = QHBoxLayout()
        close_layout.addStretch()
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        close_layout.addWidget(close_btn)
        layout.addLayout(close_layout)


class BatchReportProcessor(QObject):
    """
    批量报告处理器
    """

    progress_updated = Signal(int)  # 进度更新信号
    status_updated = Signal(str)  # 状态更新信号
    finished = Signal()  # 完成信号
    error_occurred = Signal(str)  # 错误信号

    def __init__(self):
        super().__init__()
        self.test_files = []
        self.truth_files = []
        self.time_files = []
        self.output_dir = ""
        self.is_cancelled = False
        # 误差补偿配置
        self.horizontal_error = 0.0
        self.vertical_error = 0.0

    def set_files(
        self,
        test_files,
        truth_files,
        time_files,
        output_dir,
        horizontal_error=0.0,
        vertical_error=0.0,
    ):
        """设置处理文件和误差补偿"""
        self.test_files = test_files
        self.truth_files = truth_files
        self.time_files = time_files
        self.output_dir = output_dir
        self.horizontal_error = horizontal_error
        self.vertical_error = vertical_error

    def cancel_process(self):
        """取消处理"""
        self.is_cancelled = True

    def process_batch_reports(self):
        """批量处理报告"""
        try:
            total_tasks = len(self.time_files)
            if total_tasks == 0:
                self.error_occurred.emit("没有找到时间文件")
                return

            for i, time_file in enumerate(self.time_files):
                if self.is_cancelled:
                    break

                self.status_updated.emit(f"处理时间文件: {os.path.basename(time_file)}")

                # 解析时间文件
                time_segments = self.parse_time_file(time_file)
                if not time_segments:
                    self.status_updated.emit(f"时间文件格式错误: {time_file}")
                    continue

                # 为每个时间段生成报告
                self.process_time_segments(time_file, time_segments)

                # 更新进度
                progress = int((i + 1) / total_tasks * 100)
                self.progress_updated.emit(progress)

            self.status_updated.emit("批量处理完成")
            self.finished.emit()

        except Exception as e:
            self.error_occurred.emit(f"处理过程中发生错误: {str(e)}")

    def parse_time_file(self, time_file):
        """
        解析时间文件
        返回时间段列表: [(开始时间, 结束时间, 段名称), ...]
        """
        try:
            with open(time_file, "r", encoding="utf-8") as f:
                content = f.read().strip()

            lines = content.split("\n")
            if len(lines) < 2:
                return []

            # 第一行是日期，格式：20250905 RTK
            date_line = lines[0].strip()
            date_match = re.search(r"(\d{8})", date_line)
            if not date_match:
                return []

            date_str = date_match.group(1)

            # 解析时间段
            time_segments = []
            for line in lines[1:]:
                line = line.strip()
                if not line:
                    continue

                # 匹配时间段格式：021028-021550 广深奥高速（高速空旷）
                time_match = re.match(r"(\d{6})-(\d{6})\s+(.+)", line)
                if time_match:
                    start_time = time_match.group(1)
                    end_time = time_match.group(2)
                    segment_name = time_match.group(3)

                    # 转换为完整的日期时间
                    start_datetime = datetime.datetime.strptime(
                        f"{date_str}{start_time}", "%Y%m%d%H%M%S"
                    )
                    end_datetime = datetime.datetime.strptime(
                        f"{date_str}{end_time}", "%Y%m%d%H%M%S"
                    )

                    time_segments.append((start_datetime, end_datetime, segment_name))

            return time_segments

        except Exception as e:
            print(f"解析时间文件错误: {e}")
            return []

    def process_time_segments(self, time_file, time_segments):
        """处理时间段，生成Excel报告"""
        try:
            base_name = os.path.splitext(os.path.basename(time_file))[0]
            time_file_dir = os.path.dirname(time_file)

            # 找到对应的测试文件和真值文件
            test_file = self.find_matching_file(self.test_files, time_file_dir)
            truth_file = self.find_matching_file(self.truth_files, time_file_dir)

            if not test_file or not truth_file:
                self.status_updated.emit(
                    f"未找到匹配的测试文件或真值文件: {time_file_dir}"
                )
                return

            # 为每个时间段生成Excel
            for i, (start_time, end_time, segment_name) in enumerate(time_segments):
                if self.is_cancelled:
                    break

                self.status_updated.emit(f"处理时间段: {segment_name}")

                # 生成Excel文件名
                excel_filename = f"{base_name}_{i+1:02d}_{segment_name}.xlsx"
                # 清理文件名中的特殊字符
                excel_filename = re.sub(r'[<>:"/\\|?*（）]', "_", excel_filename)
                excel_path = os.path.join(time_file_dir, excel_filename)

                # 生成报告
                self.generate_segment_report(
                    test_file,
                    truth_file,
                    start_time,
                    end_time,
                    segment_name,
                    excel_path,
                )

        except Exception as e:
            print(f"处理时间段错误: {e}")

    def find_matching_file(self, file_list, directory):
        """在指定目录中查找匹配的文件"""
        for file_path in file_list:
            if os.path.dirname(file_path) == directory:
                return file_path

        # 如果在同一目录找不到，尝试在父目录或子目录中查找
        dir_name = os.path.basename(directory)
        for file_path in file_list:
            file_dir = os.path.dirname(file_path)
            if os.path.basename(file_dir) == dir_name:
                return file_path

        return None

    def generate_segment_report(
        self, test_file, truth_file, start_time, end_time, segment_name, excel_path
    ):
        """生成单个时间段的报告"""
        try:
            self.status_updated.emit(f"开始处理: {segment_name}")

            # 配置参数
            config = {
                "files": [test_file],
                "realfile": truth_file,
                "start_time": start_time.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": end_time.strftime("%Y-%m-%d %H:%M:%S"),
                "data_type": 0,  # NMEA类型
                "truth_data_type": 0,  # NMEA类型 - 修复了键名
                "route": segment_name,
                "name": segment_name,  # 添加缺失的name字段
                "report_mode": [4],  # 只生成表4的结果
                "path": os.path.dirname(test_file),
                # 添加缺失的配置参数
                "speed": 0.0,
                "distance": 0.0,
                "height": 0.0,
                "pitch_er": {test_file: 0.0},
                "roll_er": {test_file: 0.0},
                "yaw_er": {test_file: 0.0},
                # 应用误差补偿配置
                "vertical_dist": {test_file: self.vertical_error},
                "horizontal_dist": {test_file: self.horizontal_error},
            }

            # 创建报告分析器，传入配置参数
            analyzer = AnalysisReport(config)

            self.status_updated.emit(f"配置完成，开始解析文件: {segment_name}")

            # 设置时间范围
            analyzer.result_start_time = start_time.strftime("%H:%M:%S")
            analyzer.result_end_time = end_time.strftime("%H:%M:%S")
            analyzer.result_date = start_time.strftime("%Y-%m-%d")

            # 执行分析
            self.status_updated.emit(f"开始解析数据: {segment_name}")
            analyzer.do_resolver()

            self.status_updated.emit(f"数据解析完成，开始计算: {segment_name}")

            # 执行计算
            analyzer.computation()

            self.status_updated.emit(f"计算完成，生成Excel: {segment_name}")

            # 生成Excel报告（使用模式4格式）
            if hasattr(analyzer, "dests") and analyzer.dests:
                self.create_mode4_excel_report(
                    analyzer,
                    analyzer.dests,
                    excel_path,
                    segment_name,
                    start_time,
                    end_time,
                )
                self.status_updated.emit(f"Excel报告生成成功: {segment_name}")
            else:
                self.status_updated.emit(f"没有获取到分析结果: {segment_name}")

        except Exception as e:
            print(f"生成报告错误: {e}")
            traceback.print_exc()
            self.status_updated.emit(f"生成报告失败: {segment_name} - {str(e)}")

    def create_mode4_excel_report(
        self, analyzer, analysis_results, excel_path, segment_name, start_time, end_time
    ):
        """创建模式4格式的Excel报告"""
        try:
            # 创建新的工作簿
            wb = openpyxl.Workbook()
            # 删除默认的工作表
            wb.remove(wb.active)

            # 调用模式4方法生成报告
            analyzer.mode4(analysis_results, wb)

            # 保存Excel文件
            wb.save(excel_path)
            self.status_updated.emit(f"已生成模式4报告: {os.path.basename(excel_path)}")

        except Exception as e:
            print(f"创建模式4 Excel报告错误: {e}")
            traceback.print_exc()
            self.status_updated.emit(f"创建模式4 Excel报告失败: {str(e)}")

    def create_excel_report(
        self, analysis_results, excel_path, segment_name, start_time, end_time
    ):
        """创建Excel报告（保留原有方法作为备用）"""
        try:
            # 创建新的工作簿
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "报告分析结果"

            # 添加标题信息
            ws["A1"] = "时间段报告分析"
            ws["A2"] = f"时间段: {segment_name}"
            ws["A3"] = f"开始时间: {start_time.strftime('%Y-%m-%d %H:%M:%S')}"
            ws["A4"] = f"结束时间: {end_time.strftime('%Y-%m-%d %H:%M:%S')}"
            ws["A5"] = ""

            # 添加表头
            headers = [
                "路线",
                "日期",
                "开始时间(UTC)",
                "结束时间(UTC)",
                "服务",
                "测试设备",
                "挂载点",
                "水平相同历元固定解精度_50%",
                "水平相同历元固定解精度_1δ(68%)",
                "水平相同历元固定解精度_2δ(95%)",
                "水平相同历元固定解精度_3δ(99%)",
                "水平相同历元固定解精度_RMS",
                "距离相同固定百分比",
                "距离所有固定百分比",
                "相同时刻列数",
                "所有相同时刻列数",
            ]

            # 写入表头
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=6, column=col, value=header)

            # 写入数据
            if analysis_results:
                print(f"分析结果数量: {len(analysis_results)}")
                print(f"第一个结果的类型: {type(analysis_results[0])}")
                if len(analysis_results) > 0:
                    print(
                        f"第一个结果的键: {analysis_results[0].keys() if isinstance(analysis_results[0], dict) else '不是字典'}"
                    )

                row = 7
                for result_dict in analysis_results:
                    # 检查result_dict的结构
                    if isinstance(result_dict, dict):
                        if "result" in result_dict:
                            result = result_dict["result"]
                        else:
                            result = result_dict
                    else:
                        result = {}

                    print(f"处理结果字典，类型: {type(result)}")
                    if isinstance(result, dict):
                        print(f"结果键: {list(result.keys())}")

                    # 提取文件名信息
                    file_info = (
                        result_dict.get("fname", "")
                        if isinstance(result_dict, dict)
                        else ""
                    )
                    service_info = self.extract_service_info(file_info)
                    device_info = self.extract_device_info(file_info)

                    data = [
                        segment_name,  # 路线
                        start_time.strftime("%Y-%m-%d"),  # 日期
                        start_time.strftime("%H:%M:%S"),  # 开始时间
                        end_time.strftime("%H:%M:%S"),  # 结束时间
                        service_info,  # 服务
                        device_info,  # 测试设备
                        "",  # 挂载点
                        result.get("same_hfix_precision0", ""),  # 50%
                        result.get("same_hfix_precision1", ""),  # 1δ(68%)
                        result.get("same_hfix_precision2", ""),  # 2δ(95%)
                        result.get("same_hfix_precision3", ""),  # 3δ(99%)
                        result.get("same_hfix_precision_rms", ""),  # RMS
                        result.get(
                            "distance_same_fix_percent", ""
                        ),  # 距离相同固定百分比
                        result.get(
                            "distance_all_fix_percent", ""
                        ),  # 距离所有固定百分比
                        result.get("same_time_col_numbers", ""),  # 相同时刻列数
                        result.get("all_same_time_col_numbers", ""),  # 所有相同时刻列数
                    ]

                    for col, value in enumerate(data, 1):
                        ws.cell(row=row, column=col, value=value)
                    row += 1

            # 保存Excel文件
            wb.save(excel_path)
            self.status_updated.emit(f"已生成报告: {os.path.basename(excel_path)}")

        except Exception as e:
            print(f"创建Excel报告错误: {e}")
            traceback.print_exc()
            self.status_updated.emit(f"创建Excel报告失败: {str(e)}")

    def extract_service_info(self, filename):
        """从文件名提取服务信息"""
        import re

        if not filename:
            return ""

        service_patterns = [
            r"六分",
            r"千寻",
            r"中移",
            r"腾讯",
            r"真点",
            r"迅腾",
            r"华测",
        ]

        for pattern in service_patterns:
            if pattern in filename:
                return pattern
        return ""

    def extract_device_info(self, filename):
        """从文件名提取设备信息"""
        import re

        if not filename:
            return ""

        device_patterns = [r"F9", r"982", r"385", r"69", r"pbox", r"A9P", r"1010"]

        for pattern in device_patterns:
            if pattern in filename:
                return pattern
        return ""


class BatchReportWidget(QWidget):
    """
    批量报告处理界面
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.processor = BatchReportProcessor()
        self.processor_thread = None
        self.setup_ui()
        self.connect_signals()

    def setup_ui(self):
        """设置界面"""
        layout = QVBoxLayout(self)

        # 标题和帮助按钮区域
        title_layout = QHBoxLayout()
        title_label = QLabel("批量报告处理")
        title_label.setStyleSheet("font-size: 16px; font-weight: bold; margin: 10px;")
        title_layout.addWidget(title_label)

        # 帮助按钮
        self.help_btn = QPushButton("?")
        self.help_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #2196F3;
                color: white;
                border: none;
                border-radius: 12px;
                font-size: 12px;
                font-weight: bold;
                width: 24px;
                height: 24px;
                max-width: 24px;
                max-height: 24px;
            }
            QPushButton:hover {
                background-color: #1976D2;
            }
        """
        )
        self.help_btn.setToolTip("点击查看使用帮助")
        title_layout.addWidget(self.help_btn)
        title_layout.addStretch()

        layout.addLayout(title_layout)

        # 文件选择区域
        file_group = QGroupBox("文件选择")
        file_layout = QGridLayout(file_group)

        # 选择目录
        file_layout.addWidget(QLabel("选择数据目录:"), 0, 0)
        self.dir_edit = QLineEdit()
        file_layout.addWidget(self.dir_edit, 0, 1)
        self.dir_btn = QPushButton("浏览")
        file_layout.addWidget(self.dir_btn, 0, 2)

        # 扫描按钮
        self.scan_btn = QPushButton("扫描文件")
        file_layout.addWidget(self.scan_btn, 1, 0, 1, 3)

        layout.addWidget(file_group)

        # 误差补偿配置区域
        error_group = QGroupBox("误差补偿配置")
        error_layout = QGridLayout(error_group)

        # 水平误差补偿
        error_layout.addWidget(QLabel("水平误差补偿(m):"), 0, 0)
        self.horizontal_error_edit = QLineEdit("0.0")
        self.horizontal_error_edit.setPlaceholderText("默认0.0，正值表示向外补偿")
        error_layout.addWidget(self.horizontal_error_edit, 0, 1)

        # 垂直误差补偿
        error_layout.addWidget(QLabel("垂直误差补偿(m):"), 1, 0)
        self.vertical_error_edit = QLineEdit("0.0")
        self.vertical_error_edit.setPlaceholderText("默认0.0，正值表示向上补偿")
        error_layout.addWidget(self.vertical_error_edit, 1, 1)

        # 说明标签
        note_label = QLabel("注：误差补偿值将应用于所有测试文件的精度计算中")
        note_label.setStyleSheet("color: gray; font-size: 12px;")
        error_layout.addWidget(note_label, 2, 0, 1, 2)

        layout.addWidget(error_group)

        # 文件列表区域
        list_group = QGroupBox("扫描到的文件")
        list_layout = QVBoxLayout(list_group)

        # 测试数据文件
        list_layout.addWidget(QLabel("测试数据文件:"))
        self.test_files_list = QListWidget()
        self.test_files_list.setMaximumHeight(100)
        list_layout.addWidget(self.test_files_list)

        # 真值数据文件
        list_layout.addWidget(QLabel("真值数据文件 (文件名包含'真值'):"))
        self.truth_files_list = QListWidget()
        self.truth_files_list.setMaximumHeight(100)
        list_layout.addWidget(self.truth_files_list)

        # 时间文件
        list_layout.addWidget(QLabel("时间文件 (文件名包含'时间'):"))
        self.time_files_list = QListWidget()
        self.time_files_list.setMaximumHeight(100)
        list_layout.addWidget(self.time_files_list)

        layout.addWidget(list_group)

        # 处理控制区域
        control_group = QGroupBox("处理控制")
        control_layout = QVBoxLayout(control_group)

        # 进度条
        self.progress_bar = QProgressBar()
        control_layout.addWidget(self.progress_bar)

        # 状态显示
        self.status_text = QTextEdit()
        self.status_text.setMaximumHeight(100)
        self.status_text.setReadOnly(True)
        control_layout.addWidget(self.status_text)

        # 按钮
        button_layout = QHBoxLayout()
        self.start_btn = QPushButton("开始处理")
        self.cancel_btn = QPushButton("取消处理")
        self.cancel_btn.setEnabled(False)

        button_layout.addWidget(self.start_btn)
        button_layout.addWidget(self.cancel_btn)
        button_layout.addStretch()

        control_layout.addLayout(button_layout)
        layout.addWidget(control_group)

    def connect_signals(self):
        """连接信号"""
        self.help_btn.clicked.connect(self.show_help)
        self.dir_btn.clicked.connect(self.select_directory)
        self.scan_btn.clicked.connect(self.scan_files)
        self.start_btn.clicked.connect(self.start_processing)
        self.cancel_btn.clicked.connect(self.cancel_processing)

        # 处理器信号
        self.processor.progress_updated.connect(self.progress_bar.setValue)
        self.processor.status_updated.connect(self.add_status_message)
        self.processor.finished.connect(self.processing_finished)
        self.processor.error_occurred.connect(self.show_error)

    def show_help(self):
        """显示使用帮助"""
        help_dialog = HelpDialog(self)
        help_dialog.exec()

    def select_directory(self):
        """选择目录"""
        directory = QFileDialog.getExistingDirectory(self, "选择数据目录")
        if directory:
            self.dir_edit.setText(directory)

    def scan_files(self):
        """扫描文件"""
        directory = self.dir_edit.text()
        if not directory or not os.path.isdir(directory):
            QMessageBox.warning(self, "警告", "请选择有效的目录")
            return

        # 清空列表
        self.test_files_list.clear()
        self.truth_files_list.clear()
        self.time_files_list.clear()

        # 扫描文件
        test_files = []
        truth_files = []
        time_files = []

        for root, dirs, files in os.walk(directory):
            for file in files:
                file_path = os.path.join(root, file)
                filename = file.lower()

                # 根据文件名识别文件类型
                if "真值" in file:
                    truth_files.append(file_path)
                elif "时间" in file:
                    time_files.append(file_path)
                elif file.endswith((".txt", ".log", ".nmea")):
                    # 排除真值和时间文件，其他作为测试数据
                    if "真值" not in file and "时间" not in file:
                        test_files.append(file_path)

        # 显示文件列表
        for file in test_files:
            item = QListWidgetItem(os.path.relpath(file, directory))
            item.setData(256, file)  # 存储完整路径
            self.test_files_list.addItem(item)

        for file in truth_files:
            item = QListWidgetItem(os.path.relpath(file, directory))
            item.setData(256, file)  # 存储完整路径
            self.truth_files_list.addItem(item)

        for file in time_files:
            item = QListWidgetItem(os.path.relpath(file, directory))
            item.setData(256, file)  # 存储完整路径
            self.time_files_list.addItem(item)

        self.add_status_message(
            f"扫描完成: 测试文件{len(test_files)}个，真值文件{len(truth_files)}个，时间文件{len(time_files)}个"
        )

    def get_files_from_list(self, list_widget):
        """从列表控件获取文件路径"""
        files = []
        for i in range(list_widget.count()):
            item = list_widget.item(i)
            files.append(item.data(256))
        return files

    def start_processing(self):
        """开始处理"""
        test_files = self.get_files_from_list(self.test_files_list)
        truth_files = self.get_files_from_list(self.truth_files_list)
        time_files = self.get_files_from_list(self.time_files_list)

        if not test_files or not truth_files or not time_files:
            QMessageBox.warning(
                self, "警告", "请确保已扫描到测试文件、真值文件和时间文件"
            )
            return

        # 获取误差补偿配置
        try:
            horizontal_error = float(self.horizontal_error_edit.text() or "0.0")
            vertical_error = float(self.vertical_error_edit.text() or "0.0")
        except ValueError:
            QMessageBox.warning(self, "警告", "误差补偿值必须是有效的数字")
            return

        # 设置文件和误差补偿
        output_dir = self.dir_edit.text()
        self.processor.set_files(
            test_files,
            truth_files,
            time_files,
            output_dir,
            horizontal_error,
            vertical_error,
        )

        # 显示配置信息
        if horizontal_error != 0.0 or vertical_error != 0.0:
            self.add_status_message(
                f"应用误差补偿: 水平={horizontal_error}m, 垂直={vertical_error}m"
            )

        # 创建处理线程
        self.processor_thread = QThread()
        self.processor.moveToThread(self.processor_thread)

        # 连接线程信号
        self.processor_thread.started.connect(self.processor.process_batch_reports)
        self.processor.finished.connect(self.processor_thread.quit)
        self.processor_thread.finished.connect(self.processor_thread.deleteLater)

        # 启动线程
        self.processor_thread.start()

        # 更新界面状态
        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress_bar.setValue(0)
        self.add_status_message("开始批量处理...")

    def cancel_processing(self):
        """取消处理"""
        self.processor.cancel_process()
        self.add_status_message("正在取消处理...")

    def processing_finished(self):
        """处理完成"""
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.progress_bar.setValue(100)
        QMessageBox.information(self, "完成", "批量报告处理完成")

    def show_error(self, error_message):
        """显示错误"""
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        QMessageBox.critical(self, "错误", error_message)

    def add_status_message(self, message):
        """添加状态消息"""
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.status_text.append(f"[{timestamp}] {message}")
