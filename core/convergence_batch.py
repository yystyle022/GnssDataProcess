import os
import re
from io import BytesIO
from typing import List, Dict, Tuple
import pandas as pd
from pynmeagps import NMEAReader
from openpyxl.styles import Font, Alignment, PatternFill

GAP_RESET_SECONDS = 10  # 时间跳变重置阈值（秒）


class BatchConvergenceAnalyzer:
    """与独立脚本 batch_convergence_analyzer.py 逻辑保持一致，供GUI调用"""

    def __init__(self) -> None:
        self.folder_results: Dict[str, List[Dict]] = {}
        self.file_results: Dict[str, List[Dict]] = {}

    @staticmethod
    def format_time_display(t: str) -> str:
        """将形如 'HHMMSS' 或 'HHMMSS.xxx' 的时间字符串格式化为 'HHMMSS.xxx'（保留3位小数）。
        如果输入为空或无法解析，返回 'Unknown'。
        逻辑：
        1. 提取主时间部分（只保留数字），左侧补零到6位（小时2+分钟2+秒2）。
        2. 小数部分截取前三位，不足补零。若没有小数则补 '000'。
        """
        if not t:
            return "Unknown"
        t = t.strip()
        if not t:
            return "Unknown"
        if '.' in t:
            main, frac = t.split('.', 1)
        else:
            main, frac = t, ''
        # 只保留数字
        main = re.sub(r'\D', '', main)
        if not main:
            return "Unknown"
        main = main.zfill(6)[:6]
        frac = re.sub(r'\D', '', frac)[:3]
        frac = frac.ljust(3, '0')
        return f"{main}.{frac}"

    @staticmethod
    def calculate_gga_time_difference(start_time_str: str, end_time_str: str):
        """
        计算两个 GGA 时间差（单位：秒，保留毫秒）。
        时间格式: HHMMSS 或 HHMMSS.sss
        跨午夜自动加 24h。
        解析失败返回 None。
        """

        def parse(t: str):
            if not t:
                return None
            t = t.strip()
            if '.' in t:
                main, frac = t.split('.', 1)
                frac_val = float('0.' + ''.join(ch for ch in frac if ch.isdigit()))
            else:
                main, frac_val = t, 0.0
            main = main.zfill(6)
            if len(main) < 6 or not main.isdigit():
                return None
            hh = int(main[0:2]);
            mm = int(main[2:4]);
            ss = int(main[4:6])
            if not (0 <= hh < 24 and 0 <= mm < 60 and 0 <= ss < 60):
                return None
            return hh * 3600 + mm * 60 + ss + frac_val

        try:
            s = parse(start_time_str)
            e = parse(end_time_str)
            if s is None or e is None:
                return None
            if e < s:  # 跨午夜
                e += 24 * 3600
            return round(e - s, 3)  # 保留毫秒，可按需要改成不 round
        except Exception:
            return None

    @staticmethod
    def parse_gga_file_content(file_path: str):
        transitions: List[Tuple[str, str]] = []
        try:
            with open(file_path, "rb") as f:
                content = f.read()
            gga_rmc_match = (b"\r\n".join(re.compile(rb"\$?\w{2}GGA,[\w,.-]*?\*\w+").findall(content)) + b"\r\n")
            if not gga_rmc_match.strip():
                return transitions
            gga_rmc_match_io = BytesIO(gga_rmc_match)
            nmr = NMEAReader(gga_rmc_match_io, validate=2, nmeaonly=False, quitonerror=0)
            start_time = None
            status_4_start_time = None
            status_4_duration = 0
            last_status = None
            last_time = None
            seen_zero = False
            group_active = False
            zero_run_start_time = None
            for _, parsed in nmr:
                try:
                    if hasattr(parsed, "msgID") and parsed.msgID in ["GGA", "GNGGA", "GPGGA", ]:
                        timestamp = getattr(parsed, "time", None)
                        quality = getattr(parsed, "quality", None)
                        if timestamp is not None and quality is not None:
                            time_str = timestamp.strftime("%H%M%S.%f")[:-3]
                            status = int(quality)
                            time_diff = 0
                            if last_time is not None:
                                td = BatchConvergenceAnalyzer.calculate_gga_time_difference(last_time, time_str)
                                time_diff = td if td is not None else 0
                            if last_time is not None and time_diff >= GAP_RESET_SECONDS:
                                start_time = None
                                group_active = False
                                seen_zero = True
                                status_4_start_time = None
                                status_4_duration = 0
                                zero_run_start_time = None
                            if group_active and last_status == 0 and status != 0 and zero_run_start_time is not None:
                                zero_block_duration = (BatchConvergenceAnalyzer.calculate_gga_time_difference(zero_run_start_time, time_str) or 0)
                                if zero_block_duration >= 10:
                                    start_time = None
                                    group_active = False
                                    seen_zero = True
                                zero_run_start_time = None
                            if not group_active:
                                if not seen_zero:
                                    if status == 0:
                                        seen_zero = True
                                else:
                                    if status != 0:
                                        start_time = time_str
                                        group_active = True
                                        status_4_start_time = None
                                        status_4_duration = 0
                            else:
                                if status == 0:
                                    if zero_run_start_time is None:
                                        zero_run_start_time = time_str
                                        zero_run_duration = 0
                                    else:
                                        zero_run_duration = (BatchConvergenceAnalyzer.calculate_gga_time_difference(zero_run_start_time, time_str) or 0)
                                    status_4_start_time = None
                                    status_4_duration = 0
                                    if zero_run_duration >= 10:
                                        start_time = None
                                        group_active = False
                                        seen_zero = True
                                        zero_run_start_time = None
                                elif status == 4:
                                    if status_4_start_time is None:
                                        status_4_start_time = time_str
                                        status_4_duration = 0
                                    elif last_status == 4:
                                        status_4_duration += time_diff
                                    else:
                                        status_4_start_time = time_str
                                        status_4_duration = 0
                                    if status_4_duration >= 10 and start_time is not None:
                                        end_time = status_4_start_time
                                        transitions.append((start_time, end_time))
                                        start_time = None
                                        group_active = False
                                        seen_zero = False
                                        status_4_start_time = None
                                        status_4_duration = 0
                                        zero_run_start_time = None
                                else:
                                    status_4_start_time = None
                                    status_4_duration = 0
                                    zero_run_start_time = None
                            last_status = status
                            last_time = time_str
                except Exception:
                    continue
        except Exception:
            pass
        return transitions

    def process_folder_data(self, base_path: str):
        all_items = os.listdir(base_path)
        folder_names = []
        for item in all_items:
            item_path = os.path.join(base_path, item)
            if os.path.isdir(item_path):
                files = [
                    f
                    for f in os.listdir(item_path)
                    if f.lower().endswith((".gga", ".txt", ".log", ".nmea"))
                ]
                if files:
                    folder_names.append(item)
                    self.folder_results[item] = []
        for folder_name in folder_names:
            folder_path = os.path.join(base_path, folder_name)
            files = [f for f in os.listdir(folder_path) if f.lower().endswith((".gga", ".txt", ".log", ".nmea"))]
            for filename in files:
                file_path = os.path.join(folder_path, filename)
                if not os.path.isfile(file_path):
                    continue
                transitions = self.parse_gga_file_content(file_path)
                if transitions:
                    start_time, end_time = transitions[0]
                    time_diff = self.calculate_gga_time_difference(start_time, end_time)
                    if time_diff is not None:
                        # 改为保留 3 位小数显示（HHMMSS.xxx）
                        start_display = self.format_time_display(start_time)
                        end_display = self.format_time_display(end_time)
                        time_label = f"{start_display}--{end_display}"
                        self.folder_results[folder_name].append({"time_label": time_label, "duration": time_diff})
                else:
                    self.folder_results[folder_name].append({"time_label": "未收敛", "duration": 0})


    def process_single_files(self, base_path: str):
        all_files = os.listdir(base_path)
        supported_ext = (".txt", ".nmea", ".gga", ".log")
        single_files = [
            f
            for f in all_files
            if os.path.isfile(os.path.join(base_path, f))
               and f.lower().endswith(supported_ext)
        ]
        single_files = [
            f
            for f in single_files
            if not os.path.exists(os.path.join(base_path, f.split(".")[0]))
        ]
        for filename in single_files:
            file_path = os.path.join(base_path, filename)
            if filename not in self.file_results:
                self.file_results[filename] = []
            transitions = self.parse_gga_file_content(file_path)
            for start_time, end_time in transitions:
                time_diff = self.calculate_gga_time_difference(start_time, end_time)
                if time_diff is not None:
                    # 改为保留 3 位小数显示（HHMMSS.xxx）
                    start_display = self.format_time_display(start_time)
                    end_display = self.format_time_display(end_time)
                    time_label = f"{start_display}--{end_display}"
                    status_text = f"{time_diff}s"
                    if time_diff > 60:
                        if "F9P" in filename:
                            status_text += "未固定" if time_diff > 120 else "未定位"
                        else:
                            status_text += "未定位"
                    self.file_results[filename].append(
                        {
                            "time_label": time_label,
                            "duration": time_diff,
                            "status_text": status_text,
                        }
                    )

    def run_analysis(self, data_folder_path: str, output_path: str):
        if not os.path.isdir(data_folder_path):
            raise FileNotFoundError(f"{data_folder_path} 不是有效文件夹")
        self.folder_results.clear()
        self.file_results.clear()
        self.process_folder_data(data_folder_path)
        self.process_single_files(data_folder_path)
        self.export_to_excel_simple(output_path)

    def export_to_excel_simple(self, output_path: str):
        max_rows = 0
        for folder_name in self.folder_results:
            max_rows = max(max_rows, len(self.folder_results[folder_name]))
        for filename in self.file_results:
            max_rows = max(max_rows, len(self.file_results[filename]))
        if max_rows == 0:
            raise ValueError("没有找到任何收敛数据")
        data = []
        for i in range(max_rows):
            row = {"次数": i + 1}
            for folder_name in sorted(self.folder_results.keys()):
                if i < len(self.folder_results[folder_name]):
                    result = self.folder_results[folder_name][i]
                    row[folder_name] = result["time_label"]
                    duration = result["duration"]
                    row[f"{folder_name}_time"] = (duration if isinstance(duration, (int, float)) and duration > 0 else "")
                else:
                    row[folder_name] = ""
                    row[f"{folder_name}_time"] = ""
            for filename in sorted(self.file_results.keys()):
                if i < len(self.file_results[filename]):
                    result = self.file_results[filename][i]
                    row[filename] = result["time_label"]
                    duration = result["duration"]
                    row[f"{filename}_time"] = (duration if isinstance(duration, (int, float)) and duration > 0 else "")
                else:
                    row[filename] = ""
                    row[f"{filename}_time"] = ""
            data.append(row)
        df = pd.DataFrame(data)
        time_columns = [c for c in df.columns if c.endswith("_time")]
        avg_row = {"次数": "平均值"}
        for col in df.columns:
            if col != "次数" and not col.endswith("_time"):
                avg_row[col] = ""
        for col in time_columns:
            numeric_values = pd.to_numeric(df[col], errors="coerce")
            valid_values = numeric_values[numeric_values > 0]
            avg_value = valid_values.mean() if len(valid_values) > 0 else 0
            avg_row[col] = f"{avg_value:.2f}" if avg_value > 0 else ""
        df = pd.concat([df, pd.DataFrame([avg_row])], ignore_index=True)

        with pd.ExcelWriter(output_path, engine="openpyxl") as writer:

            df.to_excel(writer, sheet_name="收敛时间统计", index=False)
            worksheet = writer.sheets["收敛时间统计"]
            for col_idx, col_name in enumerate(df.columns, 1):
                if col_name.endswith("_time"):
                    worksheet.cell(row=1, column=col_idx).value = "收敛时间(S)"
            font = Font(name="等线")
            alignment = Alignment(horizontal="center", vertical="center")
            for row in worksheet.iter_rows():
                for cell in row:
                    cell.font = font
                    cell.alignment = alignment
            header_font = Font(name="等线", bold=True)
            header_fill = PatternFill(start_color="D9E2F3", end_color="D9E2F3", fill_type="solid")
            for cell in worksheet[1]:
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = alignment
            for column in worksheet.columns:
                max_length = 0
                column_letter = column[0].column_letter
                for cell in column:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                adjusted_width = min(max_length + 2, 30)
                worksheet.column_dimensions[column_letter].width = adjusted_width
