import os
import re
import mmap
import math
import time
import psutil
import openpyxl
import datetime
import traceback
import numpy as np
import polars as pl
import plotly.io as pio
from io import BytesIO
import plotly.express as px
from functools import reduce
from pynmeagps import NMEAReader
from multiprocessing import Pool
import plotly.graph_objects as go
from collections import defaultdict
from openpyxl.styles.colors import Color
from PySide6.QtCore import QObject, Signal
from core.current_background import FunctionGroup
from openpyxl.styles import Border, Side, PatternFill, Alignment, Font

data_type = {
    0: "nmea",
    1: "float",
    2: "float",
}

# 颜色
colors = [
    PatternFill(
        start_color=Color(rgb="E9FAD9"),
        end_color=Color(rgb="E9FAD9"),
        fill_type="solid",
    ),  # 浅绿松石
    PatternFill(
        start_color=Color(rgb="FFFACD"),
        end_color=Color(rgb="FFFACD"),
        fill_type="solid",
    ),  # 柠檬 chiffon
    PatternFill(
        start_color=Color(rgb="BDD7EE"),
        end_color=Color(rgb="BDD7EE"),
        fill_type="solid",
    ),  # 淡蓝
    PatternFill(
        start_color=Color(rgb="D3D3D3"),
        end_color=Color(rgb="D3D3D3"),
        fill_type="solid",
    ),  # 浅灰色
    PatternFill(
        start_color=Color(rgb="FFFFFF"),
        end_color=Color(rgb="FFFFFF"),
        fill_type="solid",
    ),  # 白色
    PatternFill(
        start_color=Color(rgb="E6E6FA"),
        end_color=Color(rgb="E6E6FA"),
        fill_type="solid",
    ),  # 淡紫色
]

# 颜色字典
color_mapping = {
    "生产": colors[2],
    "千寻": colors[0],
    "中移": colors[1],
    "腾讯": colors[3],
    "UAT": colors[5],
}

# 标题字体
equal_spacing_font = Font(name="等线", bold=True)

# 内容字体
spacing_font = Font(name="等线")
red_spacing_font = Font(name="等线", color="FF0000")

# 正则匹配
spl1 = re.compile(
    r"(?P<date>\d{8})_(?P<number>\d+)-(?P<device>[A-Za-z0-9]+)-(?P<enri>[\u4e00-\u9fa5A-Za-z0-9]+)-(?P<mountp>[A-Za-z0-9]+)(?:[-_](?P<part5>[\w-]+))?\.(?P<extension>txt|NMEA|nmea)"
)
enri_pattern = r"-(?=[^-]*?(六分|千寻|中移|腾讯|真点|迅腾|华测))([^-\n]*?)-"
device_pattern = (
    r"-(?=.*?(F9|982|385|69|pbox|A9P|1010))([a-zA-Z0-9\u4e00-\u9fa5]+?)([^-\n]*?)-"
)
mountp_pattern = r"-(GREC|AUTO|GNSS|BDS|GR|ORION)([a-zA-Z0-9_]*)-?"


class AnalysisReport(QObject):
    """
    测试报告分析类
    """

    message = Signal(dict)
    finished = Signal()
    canceled = Signal()

    def __init__(self, config, parentid=None, parent=None, tmp=None):
        """
        @param config:
        @param parentid:
        @param parent:
        @param tmp:
        """
        super().__init__(parent)
        self.config = config
        self.result = None
        self.truth_df = None
        self.test_df = None
        self.result_date = None
        self.result_start_time = None
        self.result_end_time = None
        self.dests = None
        self.cancel_message_sent = False
        self.is_canceled = False  # 初始化取消标志
        if parentid:
            self.parentid = psutil.Process(parentid)
        else:
            self.parentid = psutil.Process(os.getpid())

    def cancel(self):
        """
        设置取消标志的方法
        """
        self.is_canceled = True

    def check_cancel(self):
        """
        检查是否取消
        """
        if self.is_canceled:
            if not self.cancel_message_sent:
                self.canceled.emit()  # 发射取消信号
                self.cancel_message_sent = True
            raise Exception("任务已取消")  # 抛出异常，确保任务立即停止

    def do_resolver(self):
        """
        处理真值和测试文件，转换为数据表
        @return:
        """
        print("开始处理真值文件......")
        print(self.config)
        args = []
        a = time.time()
        # 检查是否取消操作
        self.check_cancel()
        truth_args = (
            self.config.get("realfile"),
            datetime.datetime.strptime(
                self.config.get("start_time"), "%Y-%m-%d %H:%M:%S"
            ),
        )
        if self.config.get("truth_data_type") == 0:
            self.truth_df = AnalysisReport.analyze_nmea_file(truth_args)
        elif (
            self.config.get("truth_data_type") == 1
            or self.config.get("truth_data_type") == 2
        ):
            self.truth_df = AnalysisReport.analyze_float_file(
                self.config.get("realfile"),
                datetime.datetime.strptime(
                    self.config.get("start_time"), "%Y-%m-%d %H:%M:%S"
                ).date(),
            )
        else:
            raise Exception("真值数据类型选择错误,请选择nmea类型或者float类型测试数据")
        b = time.time()
        print(f"处理真值文件完成：{truth_args[0]},用时：{(b - a):.2f}秒")
        # 删除不再需要的变量
        del truth_args
        # 检查是否取消操作
        self.check_cancel()
        print(f"开始处理测试文件......")
        for file in self.config["files"]:
            testargs = (
                file,
                datetime.datetime.strptime(
                    self.config.get("start_time"), "%Y-%m-%d %H:%M:%S"
                ),
            )
            if self.config.get("data_type") == 0:
                self.test_df = AnalysisReport.analyze_nmea_file(testargs)
            elif self.config.get("data_type") == 1 or self.config.get("data_type") == 2:
                self.test_df = AnalysisReport.analyze_float_file(
                    file,
                    datetime.datetime.strptime(
                        self.config.get("start_time"), "%Y-%m-%d %H:%M:%S"
                    ).date(),
                )
            else:
                raise Exception(
                    "测试数据类型选择错误,请选择nmea类型或者float类型测试数据"
                )
            args.append((os.getpid(), file, self.config, self.truth_df, self.test_df))
            # 清除内存
            del testargs  # 删除不再需要的变量
        # 检查是否取消操作
        self.check_cancel()
        # 释放内存
        del self.truth_df, self.test_df
        self.dests = args

        # 处理固定解和浮点解的共同时间点
        same_time_points = None
        float_time_points = None

        if 1 in self.config.get("report_mode") and self.config.get("data_type") == 0:
            same_time_points = self.join_df_dt()

        # 如果选择了浮点精度模式，获取浮点解的共同时间点
        if 6 in self.config.get("report_mode") and self.config.get("data_type") == 0:
            float_time_points = self.join_df_dt_float()

        # 将时间点添加到每个元组
        if same_time_points is not None or float_time_points is not None:
            if same_time_points is not None and float_time_points is not None:
                # 两个都有
                self.dests = [
                    dest + (same_time_points, float_time_points) for dest in self.dests
                ]
            elif same_time_points is not None:
                # 只有固定解时间点
                self.dests = [dest + (same_time_points,) for dest in self.dests]
            else:
                # 只有浮点解时间点
                self.dests = [dest + (None, float_time_points) for dest in self.dests]
        # 检查是否取消操作
        self.check_cancel()
        c = time.time()
        print(f"处理测试文件完成,用时：{(c - a):.2f}秒")

    def run(self):
        """
        主运行函数方法
        """
        # 执行错误标记
        mistake = False
        # 获取开始时间
        start1_time = time.time()
        try:
            # 文件解析
            self.check_cancel()  # 检查是否取消操作
            self.do_resolver()

            # 执行计算
            self.check_cancel()  # 检查是否取消操作
            self.result = self.computation()

            # 保存结果为 Excel 文件
            self.check_cancel()  # 检查是否取消操作
            file_path = self.to_xlsx()

            # 发送成功消息
            self.check_cancel()  # 检查是否取消操作
            self.message.emit({"file": file_path})

        except Exception as e:
            mistake = True
            # 捕获异常并获取错误信息和代码行数
            error_message = traceback.format_exc()
            if isinstance(e, Exception) and str(e) == "任务已取消":
                # 捕获任务取消异常并忽略错误
                print("任务被取消，停止执行")
            else:
                # 捕获其他异常并发送错误信息
                if not self.is_canceled:
                    self.message.emit({"msg": f"任务执行失败: {str(e)}"})
                    print(f"任务执行失败: {error_message}")
        finally:
            # 获取结束时间
            end1_time = time.time()
            # 计算执行时间
            execution_time = end1_time - start1_time
            if self.is_canceled:
                print("本次任务已取消，未进行计算！")
            elif mistake:
                print("本次任务计算失败!")
            else:
                print(f"本次数据处理成功，用时：{execution_time:.2f} 秒")
            # 删除 result 或其他不再使用的对象
            del self.result
            # 确保任务完成信号被发射
            self.finished.emit()

    def join_df_dt(self):
        """
        获取共同时间点
        @return: DataFrame 包含共同的时间点
        """
        if not self.dests:
            raise ValueError("没有测试数据，无法提取共同的时间历元！")
        # 提取每个 DataFrame 的 dt 列，并过滤 quality 为 4 的行，转换为 LazyFrame
        filtered_dfs = [
            data_truple[4]
            .lazy()
            .filter(pl.col("quality").cast(float) == 4)
            .select(pl.col("dt"))
            for data_truple in self.dests
        ]
        # 只有一个 DataFrame 时直接返回
        if len(filtered_dfs) == 1:
            return filtered_dfs[0].collect()

        def join_dfs(left, right):
            """
            使用 reduce 对多个 LazyFrame 进行内连接
            @param left:
            @param right:
            @return:
            """
            merged = left.join(right, on="dt", how="inner")
            return merged

        # reduce 对 filtered_dfs 列表中的所有 LazyFrame 进行 join 操作
        join_dt_test_df = reduce(join_dfs, filtered_dfs)
        # 清理内存
        del filtered_dfs
        # 检查是否取消操作
        self.check_cancel()
        # collect() 执行计算并返回共同时间点的 DataFrame
        return join_dt_test_df.collect()

    def join_df_dt_float(self):
        """
        获取浮点解的共同时间点
        @return: DataFrame 包含共同的时间点
        """
        if not self.dests:
            raise ValueError("没有测试数据，无法提取共同的时间历元！")
        # 提取每个 DataFrame 的 dt 列，并过滤 quality 为 5 的行，转换为 LazyFrame
        filtered_dfs = [
            data_truple[4]
            .lazy()
            .filter(pl.col("quality").cast(float) == 5)
            .select(pl.col("dt"))
            for data_truple in self.dests
        ]
        # 只有一个 DataFrame 时直接返回
        if len(filtered_dfs) == 1:
            return filtered_dfs[0].collect()

        def join_dfs(left, right):
            """
            使用 reduce 对多个 LazyFrame 进行内连接
            @param left:
            @param right:
            @return:
            """
            merged = left.join(right, on="dt", how="inner")
            return merged

        # reduce 对 filtered_dfs 列表中的所有 LazyFrame 进行 join 操作
        join_dt_test_df = reduce(join_dfs, filtered_dfs)
        # 清理内存
        del filtered_dfs
        # 检查是否取消操作
        self.check_cancel()
        # collect() 执行计算并返回共同时间点的 DataFrame
        return join_dt_test_df.collect()

    @staticmethod
    def computation_process(args):
        """
        数据处理方法
        @param args:
        @return:
        """
        result = {}
        df_list = []
        parentid, source, config, truth_df, test_df, *optional = args
        test_df = test_df.unique(subset=["dt", "lat", "lon"], keep="first")
        # truth_df.write_csv(r"C:\Users\15878\Desktop\truth_df.csv")
        # test_df.write_csv(r"C:\Users\15878\Desktop\test_df.csv")
        same_time_df = optional[0] if optional else None
        float_time_df = optional[1] if len(optional) > 1 else None  # 浮点解时间点
        speed = float(config.get("speed") or 0.0)
        distance = float(config.get("distance") or 0.0) / 100
        height = float(config.get("height") or 0.0) / 100

        # 姿态误差补偿值
        pitch_er = float(config.get("pitch_er").get(source) or 0.0)
        roll_er = float(config.get("roll_er").get(source) or 0.0)
        yaw_er = float(config.get("yaw_er").get(source) or 0.0)

        # 距离误差补偿值
        vertical_dist = float(config.get("vertical_dist", {}).get(source, 0))
        horizontal_dist = float(config.get("horizontal_dist", {}).get(source, 0))

        # 报告类型
        data_type = config.get("data_type")
        truth_data_type = config.get("truth_data_type")
        report_mode = config.get("report_mode")
        file_name = os.path.splitext(os.path.split(source)[-1])[0]
        fileds = spl1.match(os.path.split(source)[-1])
        spd_err_df = None
        if fileds is None:
            match = re.search(r"\d{8}", os.path.split(source)[-1])
            date = match.group() if match else ""
        else:
            dic = fileds.groupdict()
            date = dic.get("date", "")

        print(f"开始计算：{source}")
        sort_rd = truth_df.rename(
            {
                "lat": "lat_right",
                "lon": "lon_right",
                "hei": "hei_right",
                "alt": "alt_right",
                "quality": "quality_right",
                "diffage": "diffage_right",
                "numSV": "numSV_right",
                "spd": "spd_right",
                "cog": "cog_right",
                "pitch": "pitch_right",
                "roll": "roll_right",
                "yaw": "yaw_right",
                "ev": "ev_right",
                "nv": "nv_right",
                "dv": "dv_right",
                "gpstime": "gpstime_right",
            }
        )
        print(f"开始转换二进制数据")
        for col_name in sort_rd.columns:
            dtype = sort_rd[col_name].dtype
            if dtype == pl.Binary:
                # 将二进制转换为字符串
                sort_rd = sort_rd.with_columns(
                    pl.col(col_name).cast(str).alias(col_name)
                )

        # 在时间区间内的数据
        try:
            start_time = datetime.datetime.strptime(
                config["start_time"], "%Y-%m-%d %H:%M:%S"
            )
            end_time = datetime.datetime.strptime(
                config["end_time"], "%Y-%m-%d %H:%M:%S"
            )
            end_time = end_time + datetime.timedelta(seconds=1)
        except Exception as e:
            raise Exception("你填写的起始时间是错误的，请检查后重新填写！")

        try:
            select_dt = test_df.filter(
                (test_df["dt"] >= start_time) & (test_df["dt"] < end_time)
            )
        except Exception as e:
            raise Exception(f"你填写的起始时间区域内,数据筛选出现问题：{e}")

        if select_dt.is_empty():
            raise ValueError(
                f"在起始时间 {start_time} 到 {end_time} 时间段内没有找到数据，请检查您的起始时间是否正确！"
            )

        result["config"] = config
        result["source"] = source  # 添加source字段
        result["date"] = date
        result["name"] = config["name"]
        result["route"] = config["route"]
        result["start_time"] = datetime.datetime.strptime(
            config.get("start_time"), "%Y-%m-%d %H:%M:%S"
        ).strftime("%Y-%m-%d %H:%M:%S.%f")
        result["end_time"] = datetime.datetime.strptime(
            config.get("end_time"), "%Y-%m-%d %H:%M:%S"
        ).strftime("%Y-%m-%d %H:%M:%S.%f")

        if data_type == 0:
            # 过滤quality
            print("开始计算定位状态百分比！")
            quality_data = select_dt.filter(
                (pl.col("quality").is_not_null()) & (pl.col("quality").cast(str) != "")
            )
            if not quality_data.is_empty():
                # df_list = quality_data.select(pl.col('dt').alias('时间'), pl.col('quality').cast(int).alias(f'{file_name}-定位状态'))
                # df_list.append(df_list)
                # 固定率
                result["fix_rate"] = round(
                    quality_data.filter(pl.col("quality") == "4").shape[0]
                    / quality_data.shape[0]
                    * 100,
                    2,
                )
                # 伪距
                result["pseudodistance_rate"] = round(
                    quality_data.filter(pl.col("quality") == "2").shape[0]
                    / quality_data.shape[0]
                    * 100,
                    2,
                )
                # 浮点
                result["float_rate"] = round(
                    quality_data.filter(pl.col("quality") == "5").shape[0]
                    / quality_data.shape[0]
                    * 100,
                    2,
                )
                # 单点
                result["single_rate"] = round(
                    quality_data.filter(pl.col("quality") == "1").shape[0]
                    / quality_data.shape[0]
                    * 100,
                    2,
                )
                # 组合导航
                result["ntegrated_rate"] = round(
                    quality_data.filter(pl.col("quality") == "3").shape[0]
                    / quality_data.shape[0]
                    * 100,
                    2,
                )
            else:
                result["fix_rate"] = "-"
                result["pseudodistance_rate"] = "-"
                result["float_rate"] = "-"
                result["single_rate"] = "-"
                result["ntegrated_rate"] = "-"

            print("开始计算差分龄期！")
            # 差分龄期计算
            dfagg = select_dt.filter(
                (pl.col("diffage").is_not_null()) & (pl.col("diffage").cast(str) != "")
            )
            if not dfagg.is_empty():
                try:
                    result["diffage=1"] = round(
                        dfagg.filter((pl.col("diffage").cast(float) == 1)).shape[0]
                        / (dfagg.shape[0] or 1)
                        * 100,
                        2,
                    )
                    result["diffage<=2"] = round(
                        dfagg.filter((pl.col("diffage").cast(float) <= 2)).shape[0]
                        / (dfagg.shape[0] or 1)
                        * 100,
                        2,
                    )
                    result["diffage>10"] = round(
                        dfagg.filter(pl.col("diffage").cast(float) > 10).shape[0]
                        / (dfagg.shape[0] or 1)
                        * 100,
                        2,
                    )
                    result["max"] = round(dfagg["diffage"].cast(float).max(), 2)
                except Exception as e:
                    raise Exception(f"差分龄期计算时出现错误：{e}")
            else:
                result["diffage=1"] = "-"
                result["diffage<=2"] = "-"
                result["diffage>10"] = "-"
                result["max"] = "-"
        else:
            result["fix_rate"] = "-"
            result["pseudodistance_rate"] = "-"
            result["float_rate"] = "-"
            result["single_rate"] = "-"
            result["ntegrated_rate"] = "-"
            result["diffage=1"] = "-"
            result["diffage<=2"] = "-"
            result["diffage>10"] = "-"
            result["max"] = "-"

        print("开始连接数据表！")
        # 连表,真值与测试数据内连接
        join_data = select_dt.join(sort_rd, on="dt", how="inner")
        # join_data.write_csv(r"C:\Users\15878\Desktop\join_data.csv")
        # 判断连表的数据是否为空
        if join_data.is_empty():
            raise ValueError(
                f"当前文件:{file_name}与真值文件合并数据失败，请检查时间点是否相同，或者查看数据格式是否符合要求！"
            )
        # 计算高程误差
        join_data = join_data.with_columns(
            (
                pl.col("alt").cast(float)
                - pl.col("alt_right").cast(float)
                - vertical_dist
            ).alias(f"{file_name}-高程误差")
        )

        print("开始计算所有解数据！")
        # 所有解数据
        jd = join_data.with_columns(
            pl.col("lat").cast(float),
            pl.col("lon").cast(float),
            pl.col("alt").cast(float),
            pl.col("lat_right").cast(float),
            pl.col("lon_right").cast(float),
            pl.col("alt_right").cast(float),
        )[
            [
                "lat",
                "lon",
                "alt",
                "lat_right",
                "lon_right",
                "alt_right",
                "yaw_right",
                "dt",
            ]
        ].map_rows(
            calculate_enu_error
        )

        # 水平所有解
        jda = (jd["column_3"] - horizontal_dist).abs().sort()
        result["hall_precision0"] = round(jda[int(jda.shape[0] * 0.50)], 3)
        result["hall_precision1"] = round(jda[int(jda.shape[0] * 0.68)], 3)
        result["hall_precision2"] = round(jda[int(jda.shape[0] * 0.95)], 3)
        result["hall_precision3"] = round(jda[int(jda.shape[0] * 0.99)], 3)
        result["hall_precision_rms"] = str(round(math.sqrt(jda.pow(2).mean()), 3))

        # 高程所有解
        hs = join_data[f"{file_name}-高程误差"].abs().sort()
        result["vall_precision0"] = round(hs[int(join_data.shape[0] * 0.50)], 3)
        result["vall_precision1"] = round(hs[int(join_data.shape[0] * 0.68)], 3)
        result["vall_precision2"] = round(hs[int(join_data.shape[0] * 0.95)], 3)
        result["vall_precision3"] = round(hs[int(join_data.shape[0] * 0.99)], 3)
        result["vall_precision_rms"] = round(math.sqrt(hs.pow(2).mean()), 3)

        if 5 in report_mode:
            # 高程误差图数据
            hei_err_df = join_data.select(pl.col("dt"), pl.col(f"{file_name}-高程误差"))
            df_list.append(hei_err_df)

            # 计算水平、东、北、天和水平误差,并添加到列表
            mix_err_df = jd.select(
                pl.col("column_6").alias("dt"),
                pl.col("column_0").alias("Error_East"),
                pl.col("column_1").alias("Error_North"),
                pl.col("column_2").alias("Error_Up"),
                pl.col("column_4").alias("Error_X"),
                pl.col("column_5").alias("Error_Y"),
                ((pl.col("column_3") - horizontal_dist).abs()).alias(
                    f"{file_name}-水平误差"
                ),
            )

            # 添加水平误差数据到列表
            df_list.append(mix_err_df.select(["dt", f"{file_name}-水平误差"]))

        # 模式3和模式4
        if 3 in report_mode or 4 in report_mode or 5 in report_mode:
            # 过滤横向误差为空的
            x_jd = jd.filter(pl.col("column_4").is_not_null())
            if not x_jd.is_empty():
                # 横向所有解
                lon = jd["column_4"].abs().sort()
                result["nshall_precision0"] = round(lon[int(lon.shape[0] * 0.50)], 3)
                result["nshall_precision1"] = round(lon[int(lon.shape[0] * 0.68)], 3)
                result["nshall_precision2"] = round(lon[int(lon.shape[0] * 0.95)], 3)
                result["nshall_precision3"] = round(lon[int(lon.shape[0] * 0.99)], 3)
                result["nshall_precision_rms"] = str(
                    round(math.sqrt(lon.pow(2).mean()), 3)
                )
            else:
                result["nshall_precision0"] = "-"
                result["nshall_precision1"] = "-"
                result["nshall_precision2"] = "-"
                result["nshall_precision3"] = "-"
                result["nshall_precision_rms"] = "-"

            # 过滤纵向误差为空的
            y_jd = jd.filter(pl.col("column_5").is_not_null())
            if not y_jd.is_empty():
                # 纵向所有解
                lat = jd["column_5"].abs().sort()
                result["wehall_precision0"] = round(lat[int(lat.shape[0] * 0.50)], 3)
                result["wehall_precision1"] = round(lat[int(lat.shape[0] * 0.68)], 3)
                result["wehall_precision2"] = round(lat[int(lat.shape[0] * 0.95)], 3)
                result["wehall_precision3"] = round(lat[int(lat.shape[0] * 0.99)], 3)
                result["wehall_precision_rms"] = str(
                    round(math.sqrt(lat.pow(2).mean()), 3)
                )
            else:
                result["wehall_precision0"] = "-"
                result["wehall_precision1"] = "-"
                result["wehall_precision2"] = "-"
                result["wehall_precision3"] = "-"
                result["wehall_precision_rms"] = "-"

        # 判断测试数据为NMEA格式
        if data_type == 0:
            # 判断是否是模式一
            if 1 in report_mode:
                # 判断相同历元的时间表是否为空
                if same_time_df is not None and not same_time_df.is_empty():
                    same_time_df = same_time_df.filter(
                        (same_time_df["dt"] >= start_time)
                        & (same_time_df["dt"] < end_time)
                    )
                    # 判断填写的时间段内相同历元的时间表是否为空
                    if not same_time_df.is_empty():
                        # 组合表
                        same_join_df = join_data.join(
                            same_time_df, on="dt", how="inner"
                        )
                        # 判断组合表是否为空
                        if not same_join_df.is_empty():
                            same_join_df = same_join_df.with_columns(
                                (
                                    pl.col("alt").cast(float)
                                    - pl.col("alt_right").cast(float)
                                    - vertical_dist
                                ).alias("hei_err")
                            )
                            # 相同固定-相同的固定历元数量
                            result["same_time_col_numbers"] = same_join_df.shape[0]

                            # 相同固定-过滤大于高程固定错误阈值数据
                            filter_hei_same_join_df = same_join_df.filter(
                                pl.col("hei_err").cast(float).abs() > height
                            )

                            # 相同固定-高程固定错误率计算
                            result["height_same_fix_percent"] = round(
                                (
                                    filter_hei_same_join_df.shape[0]
                                    / result["same_time_col_numbers"]
                                )
                                * 100,
                                3,
                            )

                            # 相同固定-相同历元高程固定解
                            shs = same_join_df["hei_err"].abs().sort()
                            result["same_vfix_precision0"] = round(
                                shs[int(shs.shape[0] * 0.50)], 3
                            )
                            result["same_vfix_precision1"] = round(
                                shs[int(shs.shape[0] * 0.68)], 3
                            )
                            result["same_vfix_precision2"] = round(
                                shs[int(shs.shape[0] * 0.95)], 3
                            )
                            result["same_vfix_precision3"] = round(
                                shs[int(shs.shape[0] * 0.99)], 3
                            )
                            result["same_vfix_precision_rms"] = str(
                                round(math.sqrt(shs.pow(2).mean()), 3)
                            )

                            # 相同固定-相同历元水平固定解
                            sjd = same_join_df.with_columns(
                                pl.col("lat").fill_null(0).cast(float),
                                pl.col("lon").fill_null(0).cast(float),
                                pl.col("alt").fill_null(0).cast(float),
                                pl.col("lat_right").fill_null(0).cast(float),
                                pl.col("lon_right").fill_null(0).cast(float),
                                pl.col("alt_right").fill_null(0).cast(float),
                            )[
                                [
                                    "lat",
                                    "lon",
                                    "alt",
                                    "lat_right",
                                    "lon_right",
                                    "alt_right",
                                    "yaw_right",
                                    "dt",
                                ]
                            ].map_rows(
                                calculate_enu_error
                            )

                            # 相同固定-过滤水平固定解大于水平阈值的数据
                            filter_sjd = sjd.filter(
                                (pl.col("column_3").cast(float) - horizontal_dist).abs()
                                > distance
                            )

                            # 相同固定-水平固定错误率
                            result["distance_same_fix_percent"] = round(
                                (filter_sjd.shape[0] / result["same_time_col_numbers"])
                                * 100,
                                3,
                            )

                            # 相同固定-水平固定解
                            sd = (sjd["column_3"] - horizontal_dist).abs().sort()
                            result["same_hfix_precision0"] = round(
                                sd[int(sd.shape[0] * 0.50)], 3
                            )
                            result["same_hfix_precision1"] = round(
                                sd[int(sd.shape[0] * 0.68)], 3
                            )
                            result["same_hfix_precision2"] = round(
                                sd[int(sd.shape[0] * 0.95)], 3
                            )
                            result["same_hfix_precision3"] = round(
                                sd[int(sd.shape[0] * 0.99)], 3
                            )
                            result["same_hfix_precision_rms"] = str(
                                round(math.sqrt(sd.pow(2).mean()), 3)
                            )
                        else:
                            result["same_time_col_numbers"] = "-"
                            result["height_same_fix_percent"] = "-"
                            result["distance_same_fix_percent"] = "-"
                            result["same_vfix_precision0"] = "-"
                            result["same_vfix_precision1"] = "-"
                            result["same_vfix_precision2"] = "-"
                            result["same_vfix_precision3"] = "-"
                            result["same_vfix_precision_rms"] = "-"
                            result["same_hfix_precision0"] = "-"
                            result["same_hfix_precision1"] = "-"
                            result["same_hfix_precision2"] = "-"
                            result["same_hfix_precision3"] = "-"
                            result["same_hfix_precision_rms"] = "-"
                    else:
                        result["same_time_col_numbers"] = "-"
                        result["height_same_fix_percent"] = "-"
                        result["distance_same_fix_percent"] = "-"
                        result["same_time_col_numbers"] = "-"
                        result["same_vfix_precision0"] = "-"
                        result["same_vfix_precision1"] = "-"
                        result["same_vfix_precision2"] = "-"
                        result["same_vfix_precision3"] = "-"
                        result["same_vfix_precision_rms"] = "-"
                        result["same_hfix_precision0"] = "-"
                        result["same_hfix_precision1"] = "-"
                        result["same_hfix_precision2"] = "-"
                        result["same_hfix_precision3"] = "-"
                        result["same_hfix_precision_rms"] = "-"
                else:
                    result["same_time_col_numbers"] = "-"
                    result["height_same_fix_percent"] = "-"
                    result["distance_same_fix_percent"] = "-"
                    result["same_time_col_numbers"] = "-"
                    result["same_vfix_precision0"] = "-"
                    result["same_vfix_precision1"] = "-"
                    result["same_vfix_precision2"] = "-"
                    result["same_vfix_precision3"] = "-"
                    result["same_vfix_precision_rms"] = "-"
                    result["same_hfix_precision0"] = "-"
                    result["same_hfix_precision1"] = "-"
                    result["same_hfix_precision2"] = "-"
                    result["same_hfix_precision3"] = "-"
                    result["same_hfix_precision_rms"] = "-"
            else:
                result["same_time_col_numbers"] = "-"
                result["height_same_fix_percent"] = "-"
                result["distance_same_fix_percent"] = "-"
                result["same_time_col_numbers"] = "-"
                result["same_vfix_precision0"] = "-"
                result["same_vfix_precision1"] = "-"
                result["same_vfix_precision2"] = "-"
                result["same_vfix_precision3"] = "-"
                result["same_vfix_precision_rms"] = "-"
                result["same_hfix_precision0"] = "-"
                result["same_hfix_precision1"] = "-"
                result["same_hfix_precision2"] = "-"
                result["same_hfix_precision3"] = "-"
                result["same_hfix_precision_rms"] = "-"
        else:
            result["same_time_col_numbers"] = "-"
            result["height_same_fix_percent"] = "-"
            result["distance_same_fix_percent"] = "-"
            result["same_vfix_precision0"] = "-"
            result["same_vfix_precision1"] = "-"
            result["same_vfix_precision2"] = "-"
            result["same_vfix_precision3"] = "-"
            result["same_vfix_precision_rms"] = "-"
            result["same_hfix_precision0"] = "-"
            result["same_hfix_precision1"] = "-"
            result["same_hfix_precision2"] = "-"
            result["same_hfix_precision3"] = "-"
            result["same_hfix_precision_rms"] = "-"

        print("开始计算固定解数据！")
        # 判断测试数据为NMEA格式
        if data_type == 0:

            # 固定解数据计算
            jds = join_data.filter(pl.col("quality").cast(float) == 4)
            if not jds.is_empty():

                # 总固定历元数
                result["all_same_time_col_numbers"] = jds.shape[0]
                # 过滤出高程大于固定阈值的数据
                filter_height_df = jds.filter(
                    pl.col(f"{file_name}-高程误差").abs() > height
                )
                # 总固定-高程固定错误率
                result["height_all_fix_percent"] = round(
                    (filter_height_df.shape[0] / result["all_same_time_col_numbers"])
                    * 100,
                    3,
                )

                # 高程固定解
                hs = jds[f"{file_name}-高程误差"].abs().sort()
                result["vfix_precision0"] = round(hs[int(hs.shape[0] * 0.50)], 3)
                result["vfix_precision1"] = round(hs[int(hs.shape[0] * 0.68)], 3)
                result["vfix_precision2"] = round(hs[int(hs.shape[0] * 0.95)], 3)
                result["vfix_precision3"] = round(hs[int(hs.shape[0] * 0.99)], 3)
                result["vfix_precision_rms"] = str(
                    round(math.sqrt(hs.pow(2).mean()), 3)
                )

                jd = jds.with_columns(
                    pl.col("lat").fill_null(0).cast(float),
                    pl.col("lon").fill_null(0).cast(float),
                    pl.col("alt").fill_null(0).cast(float),
                    pl.col("lat_right").fill_null(0).cast(float),
                    pl.col("lon_right").fill_null(0).cast(float),
                    pl.col("alt_right").fill_null(0).cast(float),
                )[
                    [
                        "lat",
                        "lon",
                        "alt",
                        "lat_right",
                        "lon_right",
                        "alt_right",
                        "yaw_right",
                        "dt",
                    ]
                ].map_rows(
                    calculate_enu_error
                )

                # 过滤出大于水平固定阈值的数据
                filter_distance_jdf = jd.filter(
                    (pl.col("column_3").cast(float) - horizontal_dist).abs() > distance
                )

                # 总固定-水平固定错误率
                result["distance_all_fix_percent"] = round(
                    (filter_distance_jdf.shape[0] / result["all_same_time_col_numbers"])
                    * 100,
                    3,
                )

                # 水平固定解
                jdf = (jd["column_3"] - horizontal_dist).abs().sort()
                result["hfix_precision0"] = round(jdf[int(jdf.shape[0] * 0.50)], 3)
                result["hfix_precision1"] = round(jdf[int(jdf.shape[0] * 0.68)], 3)
                result["hfix_precision2"] = round(jdf[int(jdf.shape[0] * 0.95)], 3)
                result["hfix_precision3"] = round(jdf[int(jdf.shape[0] * 0.99)], 3)
                result["hfix_precision_rms"] = str(
                    round(math.sqrt(jdf.pow(2).mean()), 3)
                )

                # 模式3和模式4
                if 3 in report_mode or 4 in report_mode:
                    # 过滤横向误差为空的
                    x_jd = jd.filter(pl.col("column_4").is_not_null())
                    if not x_jd.is_empty():
                        # 横向固定解
                        lonf = jd["column_4"].abs().sort()
                        result["nshfix_precision0"] = round(
                            lonf[int(lonf.shape[0] * 0.50)], 3
                        )
                        result["nshfix_precision1"] = round(
                            lonf[int(lonf.shape[0] * 0.68)], 3
                        )
                        result["nshfix_precision2"] = round(
                            lonf[int(lonf.shape[0] * 0.95)], 3
                        )
                        result["nshfix_precision3"] = round(
                            lonf[int(lonf.shape[0] * 0.99)], 3
                        )
                        result["nshfix_precision_rms"] = str(
                            round(math.sqrt(lonf.pow(2).mean()), 3)
                        )
                    else:
                        result["nshfix_precision0"] = "-"
                        result["nshfix_precision1"] = "-"
                        result["nshfix_precision2"] = "-"
                        result["nshfix_precision3"] = "-"
                        result["nshfix_precision_rms"] = "-"

                    # 过滤横向误差为空的
                    y_jd = jd.filter(pl.col("column_5").is_not_null())
                    if not y_jd.is_empty():
                        # 纵向固定解
                        latf = jd["column_5"].abs().sort()
                        result["wehfix_precision0"] = round(
                            latf[int(latf.shape[0] * 0.50)], 3
                        )
                        result["wehfix_precision1"] = round(
                            latf[int(latf.shape[0] * 0.68)], 3
                        )
                        result["wehfix_precision2"] = round(
                            latf[int(latf.shape[0] * 0.95)], 3
                        )
                        result["wehfix_precision3"] = round(
                            latf[int(latf.shape[0] * 0.99)], 3
                        )
                        result["wehfix_precision_rms"] = str(
                            round(math.sqrt(latf.pow(2).mean()), 3)
                        )
                    else:
                        result["wehfix_precision0"] = "-"
                        result["wehfix_precision1"] = "-"
                        result["wehfix_precision2"] = "-"
                        result["wehfix_precision3"] = "-"
                        result["wehfix_precision_rms"] = "-"

            else:
                # 总固定历元数
                result["all_same_time_col_numbers"] = "-"
                result["height_all_fix_percent"] = "-"
                result["distance_all_fix_percent"] = "-"

                # 水平固定解
                result["hfix_precision0"] = "-"
                result["hfix_precision1"] = "-"
                result["hfix_precision2"] = "-"
                result["hfix_precision3"] = "-"
                result["hfix_precision_rms"] = "-"

                # 高程固定解
                result["vfix_precision0"] = "-"
                result["vfix_precision1"] = "-"
                result["vfix_precision2"] = "-"
                result["vfix_precision3"] = "-"
                result["vfix_precision_rms"] = "-"

                # 模式3和模式4
                if 3 in report_mode or 4 in report_mode:
                    # 横向固定解
                    result["nshfix_precision0"] = "-"
                    result["nshfix_precision1"] = "-"
                    result["nshfix_precision2"] = "-"
                    result["nshfix_precision3"] = "-"
                    result["nshfix_precision_rms"] = "-"

                    # 纵向固定解
                    result["wehfix_precision0"] = "-"
                    result["wehfix_precision1"] = "-"
                    result["wehfix_precision2"] = "-"
                    result["wehfix_precision3"] = "-"
                    result["wehfix_precision_rms"] = "-"

            # 浮点解数据计算（新增）
            print("开始计算浮点解数据！")
            # 判断是否需要计算浮点精度
            if 6 in report_mode:
                # 判断是否是浮点精度模式且有浮点解时间点
                if float_time_df is not None and not float_time_df.is_empty():
                    float_time_df = float_time_df.filter(
                        (float_time_df["dt"] >= start_time)
                        & (float_time_df["dt"] < end_time)
                    )
                    # 判断填写的时间段内相同历元的浮点解时间表是否为空
                    if not float_time_df.is_empty():
                        # 组合表 - 浮点解
                        float_join_df = join_data.join(
                            float_time_df, on="dt", how="inner"
                        )
                        # 判断组合表是否为空
                        if not float_join_df.is_empty():
                            float_join_df = float_join_df.with_columns(
                                (
                                    pl.col("alt").cast(float)
                                    - pl.col("alt_right").cast(float)
                                    - vertical_dist
                                ).alias("hei_err")
                            )
                            # 相同浮点-相同的浮点历元数量
                            result["float_same_time_col_numbers"] = float_join_df.shape[
                                0
                            ]

                            # 相同浮点-过滤大于高程浮点错误阈值数据
                            filter_hei_float_join_df = float_join_df.filter(
                                pl.col("hei_err").cast(float).abs() > height
                            )

                            # 相同浮点-高程浮点错误率计算
                            result["height_same_float_percent"] = round(
                                (
                                    filter_hei_float_join_df.shape[0]
                                    / result["float_same_time_col_numbers"]
                                )
                                * 100,
                                3,
                            )

                            # 相同浮点-相同历元高程浮点解
                            fhs = float_join_df["hei_err"].abs().sort()
                            result["same_vfloat_precision0"] = round(
                                fhs[int(fhs.shape[0] * 0.50)], 3
                            )
                            result["same_vfloat_precision1"] = round(
                                fhs[int(fhs.shape[0] * 0.68)], 3
                            )
                            result["same_vfloat_precision2"] = round(
                                fhs[int(fhs.shape[0] * 0.95)], 3
                            )
                            result["same_vfloat_precision3"] = round(
                                fhs[int(fhs.shape[0] * 0.99)], 3
                            )
                            result["same_vfloat_precision_rms"] = str(
                                round(math.sqrt(fhs.pow(2).mean()), 3)
                            )

                            # 相同浮点-相同历元水平浮点解
                            fjd = float_join_df.with_columns(
                                pl.col("lat").fill_null(0).cast(float),
                                pl.col("lon").fill_null(0).cast(float),
                                pl.col("alt").fill_null(0).cast(float),
                                pl.col("lat_right").fill_null(0).cast(float),
                                pl.col("lon_right").fill_null(0).cast(float),
                                pl.col("alt_right").fill_null(0).cast(float),
                            )[
                                [
                                    "lat",
                                    "lon",
                                    "alt",
                                    "lat_right",
                                    "lon_right",
                                    "alt_right",
                                    "yaw_right",
                                    "dt",
                                ]
                            ].map_rows(
                                calculate_enu_error
                            )

                            # 相同浮点-过滤水平浮点解大于水平阈值的数据
                            filter_fjd = fjd.filter(
                                (pl.col("column_3").cast(float) - horizontal_dist).abs()
                                > distance
                            )

                            # 相同浮点-水平浮点错误率
                            result["distance_same_float_percent"] = round(
                                (
                                    filter_fjd.shape[0]
                                    / result["float_same_time_col_numbers"]
                                )
                                * 100,
                                3,
                            )

                            # 相同浮点-水平浮点解
                            fsd = (fjd["column_3"] - horizontal_dist).abs().sort()
                            result["same_hfloat_precision0"] = round(
                                fsd[int(fsd.shape[0] * 0.50)], 3
                            )
                            result["same_hfloat_precision1"] = round(
                                fsd[int(fsd.shape[0] * 0.68)], 3
                            )
                            result["same_hfloat_precision2"] = round(
                                fsd[int(fsd.shape[0] * 0.95)], 3
                            )
                            result["same_hfloat_precision3"] = round(
                                fsd[int(fsd.shape[0] * 0.99)], 3
                            )
                            result["same_hfloat_precision_rms"] = str(
                                round(math.sqrt(fsd.pow(2).mean()), 3)
                            )

                            # 新增浮点解精度计算：速度、航向、横向、纵向、俯仰、横滚
                            
                            # 速度浮点解精度
                            if "vel" in float_join_df.columns:
                                speed_err = float_join_df["vel"].abs()
                                result["speed_float_precision0"] = round(speed_err[int(speed_err.shape[0] * 0.50)], 3)
                                result["speed_float_precision1"] = round(speed_err[int(speed_err.shape[0] * 0.68)], 3)
                                result["speed_float_precision2"] = round(speed_err[int(speed_err.shape[0] * 0.95)], 3)
                                result["speed_float_precision3"] = round(speed_err[int(speed_err.shape[0] * 0.99)], 3)
                                result["speed_float_precision_rms"] = str(round(math.sqrt(speed_err.pow(2).mean()), 3))
                            else:
                                result["speed_float_precision0"] = "-"
                                result["speed_float_precision1"] = "-"
                                result["speed_float_precision2"] = "-"
                                result["speed_float_precision3"] = "-"
                                result["speed_float_precision_rms"] = "-"

                            # 航向浮点解精度
                            if "yaw" in float_join_df.columns and "yaw_right" in float_join_df.columns:
                                heading_err = (float_join_df["yaw"] - float_join_df["yaw_right"]).abs()
                                result["heading_float_precision0"] = round(heading_err[int(heading_err.shape[0] * 0.50)], 3)
                                result["heading_float_precision1"] = round(heading_err[int(heading_err.shape[0] * 0.68)], 3)
                                result["heading_float_precision2"] = round(heading_err[int(heading_err.shape[0] * 0.95)], 3)
                                result["heading_float_precision3"] = round(heading_err[int(heading_err.shape[0] * 0.99)], 3)
                                result["heading_float_precision_rms"] = str(round(math.sqrt(heading_err.pow(2).mean()), 3))
                            else:
                                result["heading_float_precision0"] = "-"
                                result["heading_float_precision1"] = "-"
                                result["heading_float_precision2"] = "-"
                                result["heading_float_precision3"] = "-"
                                result["heading_float_precision_rms"] = "-"

                            # 横向浮点解精度（ENU坐标系中的E方向）
                            lateral_err = fjd["column_0"].abs()  # E方向误差
                            result["lateral_float_precision0"] = round(lateral_err[int(lateral_err.shape[0] * 0.50)], 3)
                            result["lateral_float_precision1"] = round(lateral_err[int(lateral_err.shape[0] * 0.68)], 3)
                            result["lateral_float_precision2"] = round(lateral_err[int(lateral_err.shape[0] * 0.95)], 3)
                            result["lateral_float_precision3"] = round(lateral_err[int(lateral_err.shape[0] * 0.99)], 3)
                            result["lateral_float_precision_rms"] = str(round(math.sqrt(lateral_err.pow(2).mean()), 3))

                            # 纵向浮点解精度（ENU坐标系中的N方向）
                            longitudinal_err = fjd["column_1"].abs()  # N方向误差
                            result["longitudinal_float_precision0"] = round(longitudinal_err[int(longitudinal_err.shape[0] * 0.50)], 3)
                            result["longitudinal_float_precision1"] = round(longitudinal_err[int(longitudinal_err.shape[0] * 0.68)], 3)
                            result["longitudinal_float_precision2"] = round(longitudinal_err[int(longitudinal_err.shape[0] * 0.95)], 3)
                            result["longitudinal_float_precision3"] = round(longitudinal_err[int(longitudinal_err.shape[0] * 0.99)], 3)
                            result["longitudinal_float_precision_rms"] = str(round(math.sqrt(longitudinal_err.pow(2).mean()), 3))

                            # 俯仰浮点解精度
                            if "pitch" in float_join_df.columns and "pitch_right" in float_join_df.columns:
                                pitch_err = (float_join_df["pitch"] - float_join_df["pitch_right"]).abs()
                                result["pitch_float_precision0"] = round(pitch_err[int(pitch_err.shape[0] * 0.50)], 3)
                                result["pitch_float_precision1"] = round(pitch_err[int(pitch_err.shape[0] * 0.68)], 3)
                                result["pitch_float_precision2"] = round(pitch_err[int(pitch_err.shape[0] * 0.95)], 3)
                                result["pitch_float_precision3"] = round(pitch_err[int(pitch_err.shape[0] * 0.99)], 3)
                                result["pitch_float_precision_rms"] = str(round(math.sqrt(pitch_err.pow(2).mean()), 3))
                            else:
                                result["pitch_float_precision0"] = "-"
                                result["pitch_float_precision1"] = "-"
                                result["pitch_float_precision2"] = "-"
                                result["pitch_float_precision3"] = "-"
                                result["pitch_float_precision_rms"] = "-"

                            # 横滚浮点解精度
                            if "roll" in float_join_df.columns and "roll_right" in float_join_df.columns:
                                roll_err = (float_join_df["roll"] - float_join_df["roll_right"]).abs()
                                result["roll_float_precision0"] = round(roll_err[int(roll_err.shape[0] * 0.50)], 3)
                                result["roll_float_precision1"] = round(roll_err[int(roll_err.shape[0] * 0.68)], 3)
                                result["roll_float_precision2"] = round(roll_err[int(roll_err.shape[0] * 0.95)], 3)
                                result["roll_float_precision3"] = round(roll_err[int(roll_err.shape[0] * 0.99)], 3)
                                result["roll_float_precision_rms"] = str(round(math.sqrt(roll_err.pow(2).mean()), 3))
                            else:
                                result["roll_float_precision0"] = "-"
                                result["roll_float_precision1"] = "-"
                                result["roll_float_precision2"] = "-"
                                result["roll_float_precision3"] = "-"
                                result["roll_float_precision_rms"] = "-"
                        else:
                            # 浮点解为空时的默认值
                            result["float_same_time_col_numbers"] = "-"
                            result["height_same_float_percent"] = "-"
                            result["distance_same_float_percent"] = "-"
                            result["same_vfloat_precision0"] = "-"
                            result["same_vfloat_precision1"] = "-"
                            result["same_vfloat_precision2"] = "-"
                            result["same_vfloat_precision3"] = "-"
                            result["same_vfloat_precision_rms"] = "-"
                            result["same_hfloat_precision0"] = "-"
                            result["same_hfloat_precision1"] = "-"
                            result["same_hfloat_precision2"] = "-"
                            result["same_hfloat_precision3"] = "-"
                            result["same_hfloat_precision_rms"] = "-"
                            # 新增字段的默认值
                            result["speed_float_precision0"] = "-"
                            result["speed_float_precision1"] = "-"
                            result["speed_float_precision2"] = "-"
                            result["speed_float_precision3"] = "-"
                            result["speed_float_precision_rms"] = "-"
                            result["heading_float_precision0"] = "-"
                            result["heading_float_precision1"] = "-"
                            result["heading_float_precision2"] = "-"
                            result["heading_float_precision3"] = "-"
                            result["heading_float_precision_rms"] = "-"
                            result["lateral_float_precision0"] = "-"
                            result["lateral_float_precision1"] = "-"
                            result["lateral_float_precision2"] = "-"
                            result["lateral_float_precision3"] = "-"
                            result["lateral_float_precision_rms"] = "-"
                            result["longitudinal_float_precision0"] = "-"
                            result["longitudinal_float_precision1"] = "-"
                            result["longitudinal_float_precision2"] = "-"
                            result["longitudinal_float_precision3"] = "-"
                            result["longitudinal_float_precision_rms"] = "-"
                            result["pitch_float_precision0"] = "-"
                            result["pitch_float_precision1"] = "-"
                            result["pitch_float_precision2"] = "-"
                            result["pitch_float_precision3"] = "-"
                            result["pitch_float_precision_rms"] = "-"
                            result["roll_float_precision0"] = "-"
                            result["roll_float_precision1"] = "-"
                            result["roll_float_precision2"] = "-"
                            result["roll_float_precision3"] = "-"
                            result["roll_float_precision_rms"] = "-"
                    else:
                        # 时间范围内无浮点解数据时的默认值
                        result["float_same_time_col_numbers"] = "-"
                        result["height_same_float_percent"] = "-"
                        result["distance_same_float_percent"] = "-"
                        result["same_vfloat_precision0"] = "-"
                        result["same_vfloat_precision1"] = "-"
                        result["same_vfloat_precision2"] = "-"
                        result["same_vfloat_precision3"] = "-"
                        result["same_vfloat_precision_rms"] = "-"
                        result["same_hfloat_precision0"] = "-"
                        result["same_hfloat_precision1"] = "-"
                        result["same_hfloat_precision2"] = "-"
                        result["same_hfloat_precision3"] = "-"
                        result["same_hfloat_precision_rms"] = "-"
                        # 新增字段的默认值
                        result["speed_float_precision0"] = "-"
                        result["speed_float_precision1"] = "-"
                        result["speed_float_precision2"] = "-"
                        result["speed_float_precision3"] = "-"
                        result["speed_float_precision_rms"] = "-"
                        result["heading_float_precision0"] = "-"
                        result["heading_float_precision1"] = "-"
                        result["heading_float_precision2"] = "-"
                        result["heading_float_precision3"] = "-"
                        result["heading_float_precision_rms"] = "-"
                        result["lateral_float_precision0"] = "-"
                        result["lateral_float_precision1"] = "-"
                        result["lateral_float_precision2"] = "-"
                        result["lateral_float_precision3"] = "-"
                        result["lateral_float_precision_rms"] = "-"
                        result["longitudinal_float_precision0"] = "-"
                        result["longitudinal_float_precision1"] = "-"
                        result["longitudinal_float_precision2"] = "-"
                        result["longitudinal_float_precision3"] = "-"
                        result["longitudinal_float_precision_rms"] = "-"
                        result["pitch_float_precision0"] = "-"
                        result["pitch_float_precision1"] = "-"
                        result["pitch_float_precision2"] = "-"
                        result["pitch_float_precision3"] = "-"
                        result["pitch_float_precision_rms"] = "-"
                        result["roll_float_precision0"] = "-"
                        result["roll_float_precision1"] = "-"
                        result["roll_float_precision2"] = "-"
                        result["roll_float_precision3"] = "-"
                        result["roll_float_precision_rms"] = "-"
                else:
                    # 无浮点解时间点时的默认值
                    result["float_same_time_col_numbers"] = "-"
                    result["height_same_float_percent"] = "-"
                    result["distance_same_float_percent"] = "-"
                    result["same_vfloat_precision0"] = "-"
                    result["same_vfloat_precision1"] = "-"
                    result["same_vfloat_precision2"] = "-"
                    result["same_vfloat_precision3"] = "-"
                    result["same_vfloat_precision_rms"] = "-"
                    result["same_hfloat_precision0"] = "-"
                    result["same_hfloat_precision1"] = "-"
                    result["same_hfloat_precision2"] = "-"
                    result["same_hfloat_precision3"] = "-"
                    result["same_hfloat_precision_rms"] = "-"
                    # 新增字段的默认值
                    result["speed_float_precision0"] = "-"
                    result["speed_float_precision1"] = "-"
                    result["speed_float_precision2"] = "-"
                    result["speed_float_precision3"] = "-"
                    result["speed_float_precision_rms"] = "-"
                    result["heading_float_precision0"] = "-"
                    result["heading_float_precision1"] = "-"
                    result["heading_float_precision2"] = "-"
                    result["heading_float_precision3"] = "-"
                    result["heading_float_precision_rms"] = "-"
                    result["lateral_float_precision0"] = "-"
                    result["lateral_float_precision1"] = "-"
                    result["lateral_float_precision2"] = "-"
                    result["lateral_float_precision3"] = "-"
                    result["lateral_float_precision_rms"] = "-"
                    result["longitudinal_float_precision0"] = "-"
                    result["longitudinal_float_precision1"] = "-"
                    result["longitudinal_float_precision2"] = "-"
                    result["longitudinal_float_precision3"] = "-"
                    result["longitudinal_float_precision_rms"] = "-"
                    result["pitch_float_precision0"] = "-"
                    result["pitch_float_precision1"] = "-"
                    result["pitch_float_precision2"] = "-"
                    result["pitch_float_precision3"] = "-"
                    result["pitch_float_precision_rms"] = "-"
                    result["roll_float_precision0"] = "-"
                    result["roll_float_precision1"] = "-"
                    result["roll_float_precision2"] = "-"
                    result["roll_float_precision3"] = "-"
                    result["roll_float_precision_rms"] = "-"
                    result["same_hfloat_precision0"] = "-"
                    result["same_hfloat_precision1"] = "-"
                    result["same_hfloat_precision2"] = "-"
                    result["same_hfloat_precision3"] = "-"
                    result["same_hfloat_precision_rms"] = "-"
            else:
                # 未选择浮点精度模式时的默认值
                result["float_same_time_col_numbers"] = "-"
                result["height_same_float_percent"] = "-"
                result["distance_same_float_percent"] = "-"
                result["same_vfloat_precision0"] = "-"
                result["same_vfloat_precision1"] = "-"
                result["same_vfloat_precision2"] = "-"
                result["same_vfloat_precision3"] = "-"
                result["same_vfloat_precision_rms"] = "-"
                result["same_hfloat_precision0"] = "-"
                result["same_hfloat_precision1"] = "-"
                result["same_hfloat_precision2"] = "-"
                result["same_hfloat_precision3"] = "-"
                result["same_hfloat_precision_rms"] = "-"

            print("开始计算失锁数据！")

            # 失锁计算
            jd = join_data.filter((pl.col("quality").cast(float) == 6))
            if not jd.is_empty():

                # 高程失锁精度
                hs = jd[f"{file_name}-高程误差"].abs().sort()
                result["vlock_precision0"] = round(hs[int(hs.shape[0] * 0.50)], 3)
                result["vlock_precision1"] = round(hs[int(hs.shape[0] * 0.68)], 3)
                result["vlock_precision2"] = round(hs[int(hs.shape[0] * 0.95)], 3)
                result["vlock_precision3"] = round(hs[int(hs.shape[0] * 0.99)], 3)
                result["vlock_precision_rms"] = str(
                    round(math.sqrt(hs.pow(2).mean()), 3)
                )

                # 计算水平、东、北、天等方向的误差
                jdm = jd.with_columns(
                    pl.col("lat").fill_null(0).cast(float),
                    pl.col("lon").fill_null(0).cast(float),
                    pl.col("alt").fill_null(0).cast(float),
                    pl.col("lat_right").fill_null(0).cast(float),
                    pl.col("lon_right").fill_null(0).cast(float),
                    pl.col("alt_right").fill_null(0).cast(float),
                )[
                    [
                        "lat",
                        "lon",
                        "alt",
                        "lat_right",
                        "lon_right",
                        "alt_right",
                        "yaw_right",
                        "dt",
                    ]
                ].map_rows(
                    calculate_enu_error
                )

                # 水平失锁精度
                jdlc = (jdm["column_3"] - horizontal_dist).abs().sort()
                result["hlock_precision0"] = round(jdlc[int(jdlc.shape[0] * 0.50)], 3)
                result["hlock_precision1"] = round(jdlc[int(jdlc.shape[0] * 0.68)], 3)
                result["hlock_precision2"] = round(jdlc[int(jdlc.shape[0] * 0.95)], 3)
                result["hlock_precision3"] = round(jdlc[int(jdlc.shape[0] * 0.99)], 3)
                result["hlock_precision_rms"] = str(
                    round(math.sqrt(jdlc.pow(2).mean()), 3)
                )

                # 模式3和模式4
                if 3 in report_mode or 4 in report_mode:
                    # 过滤横向误差为空的
                    x_jd = jdm.filter(pl.col("column_4").is_not_null())
                    if not x_jd.is_empty():
                        # 横向失锁精度
                        lonlc = jdm["column_4"].abs().sort()
                        result["nshlock_precision0"] = round(
                            lonlc[int(lonlc.shape[0] * 0.50)], 3
                        )
                        result["nshlock_precision1"] = round(
                            lonlc[int(lonlc.shape[0] * 0.68)], 3
                        )
                        result["nshlock_precision2"] = round(
                            lonlc[int(lonlc.shape[0] * 0.95)], 3
                        )
                        result["nshlock_precision3"] = round(
                            lonlc[int(lonlc.shape[0] * 0.99)], 3
                        )
                        result["nshlock_precision_rms"] = str(
                            round(math.sqrt(lonlc.pow(2).mean()), 3)
                        )
                    else:
                        result["nshlock_precision0"] = "-"
                        result["nshlock_precision1"] = "-"
                        result["nshlock_precision2"] = "-"
                        result["nshlock_precision3"] = "-"
                        result["nshlock_precision_rms"] = "-"

                    # 过滤横向误差为空的
                    y_jd = jdm.filter(pl.col("column_5").is_not_null())
                    if not y_jd.is_empty():
                        # 纵向失锁精度
                        latlc = jdm["column_5"].abs().sort()
                        result["wehlock_precision0"] = round(
                            latlc[int(latlc.shape[0] * 0.50)], 3
                        )
                        result["wehlock_precision1"] = round(
                            latlc[int(latlc.shape[0] * 0.68)], 3
                        )
                        result["wehlock_precision2"] = round(
                            latlc[int(latlc.shape[0] * 0.95)], 3
                        )
                        result["wehlock_precision3"] = round(
                            latlc[int(latlc.shape[0] * 0.99)], 3
                        )
                        result["wehlock_precision_rms"] = str(
                            round(math.sqrt(latlc.pow(2).mean()), 3)
                        )
                    else:
                        result["wehlock_precision0"] = "-"
                        result["wehlock_precision1"] = "-"
                        result["wehlock_precision2"] = "-"
                        result["wehlock_precision3"] = "-"
                        result["wehlock_precision_rms"] = "-"
            else:
                # 水平失锁精度
                result["hlock_precision0"] = "-"
                result["hlock_precision1"] = "-"
                result["hlock_precision2"] = "-"
                result["hlock_precision3"] = "-"
                result["hlock_precision_rms"] = "-"

                # 高程失锁精度
                result["vlock_precision0"] = "-"
                result["vlock_precision1"] = "-"
                result["vlock_precision2"] = "-"
                result["vlock_precision3"] = "-"
                result["vlock_precision_rms"] = "-"

                # 模式3和模式4
                if 3 in report_mode or 4 in report_mode:
                    # 横向失锁精度
                    result["nshlock_precision0"] = "-"
                    result["nshlock_precision1"] = "-"
                    result["nshlock_precision2"] = "-"
                    result["nshlock_precision3"] = "-"
                    result["nshlock_precision_rms"] = "-"

                    # 纵向失锁精度
                    result["wehlock_precision0"] = "-"
                    result["wehlock_precision1"] = "-"
                    result["wehlock_precision2"] = "-"
                    result["wehlock_precision3"] = "-"
                    result["wehlock_precision_rms"] = "-"

        elif data_type == 1 or data_type == 2:
            result["all_same_time_col_numbers"] = "-"
            result["height_all_fix_percent"] = "-"
            result["distance_all_fix_percent"] = "-"

            result["hfix_precision0"] = "-"
            result["hfix_precision1"] = "-"
            result["hfix_precision2"] = "-"
            result["hfix_precision3"] = "-"
            result["hfix_precision_rms"] = "-"

            result["vfix_precision0"] = "-"
            result["vfix_precision1"] = "-"
            result["vfix_precision2"] = "-"
            result["vfix_precision3"] = "-"
            result["vfix_precision_rms"] = "-"

            result["hlock_precision0"] = "-"
            result["hlock_precision1"] = "-"
            result["hlock_precision2"] = "-"
            result["hlock_precision3"] = "-"
            result["hlock_precision_rms"] = "-"

            result["vlock_precision0"] = "-"
            result["vlock_precision1"] = "-"
            result["vlock_precision2"] = "-"
            result["vlock_precision3"] = "-"
            result["vlock_precision_rms"] = "-"

            # 模式3和模式4
            if 3 in report_mode or 4 in report_mode:
                # 横向固定解
                result["nshfix_precision0"] = "-"
                result["nshfix_precision1"] = "-"
                result["nshfix_precision2"] = "-"
                result["nshfix_precision3"] = "-"
                result["nshfix_precision_rms"] = "-"

                # 纵向固定解
                result["wehfix_precision0"] = "-"
                result["wehfix_precision1"] = "-"
                result["wehfix_precision2"] = "-"
                result["wehfix_precision3"] = "-"
                result["wehfix_precision_rms"] = "-"

                # 横向失锁精度
                result["nshlock_precision0"] = "-"
                result["nshlock_precision1"] = "-"
                result["nshlock_precision2"] = "-"
                result["nshlock_precision3"] = "-"
                result["nshlock_precision_rms"] = "-"

                # 纵向失锁精度
                result["wehlock_precision0"] = "-"
                result["wehlock_precision1"] = "-"
                result["wehlock_precision2"] = "-"
                result["wehlock_precision3"] = "-"
                result["wehlock_precision_rms"] = "-"
        else:
            raise Exception(
                f"当前数据类型为：{data_type} 不支持计算航向数据，只支持nmea和float和float+类型数据"
            )

        print("开始计算速度相关数据！")

        # 模式2、模式3、模式4、模式5
        if 2 in report_mode or 3 in report_mode or 4 in report_mode or 5 in report_mode:
            # 速度
            jd = join_data.filter(
                (pl.col("spd").is_not_null())
                & (pl.col("spd").cast(str) != "")
                & (pl.col("spd_right").is_not_null())
                & (pl.col("spd_right").cast(str) != "")
            )
            if not jd.is_empty():
                jd = jd.with_columns(
                    (pl.col("spd").cast(float) - pl.col("spd_right").cast(float)).alias(
                        f"{file_name}-速度误差"
                    )
                )
                # 速度所有解
                spd = jd[f"{file_name}-速度误差"].abs().sort()
                result["spd_all_precision0"] = round(spd[int(spd.shape[0] * 0.50)], 3)
                result["spd_all_precision1"] = round(spd[int(spd.shape[0] * 0.68)], 3)
                result["spd_all_precision2"] = round(spd[int(spd.shape[0] * 0.95)], 3)
                result["spd_all_precision3"] = round(spd[int(spd.shape[0] * 0.99)], 3)
                result["spd_all_precision_rms"] = str(
                    round(math.sqrt(spd.pow(2).mean()), 3)
                )

                # 计算速度误差
                spd_err_df = jd.select(pl.col("dt"), pl.col(f"{file_name}-速度误差"))
                if not spd_err_df.is_empty():
                    df_list.append(spd_err_df)

                if data_type == 0:
                    jdf = jd.filter((pl.col("quality").cast(float) == 4))
                    if not jdf.is_empty():
                        # 速度固定解
                        spd = jdf[f"{file_name}-速度误差"].abs().sort()
                        result["spd_fix_precision0"] = round(
                            spd[int(spd.shape[0] * 0.50)], 3
                        )
                        result["spd_fix_precision1"] = round(
                            spd[int(spd.shape[0] * 0.68)], 3
                        )
                        result["spd_fix_precision2"] = round(
                            spd[int(spd.shape[0] * 0.95)], 3
                        )
                        result["spd_fix_precision3"] = round(
                            spd[int(spd.shape[0] * 0.99)], 3
                        )
                        result["spd_fix_precision_rms"] = str(
                            round(math.sqrt(spd.pow(2).mean()), 3)
                        )
                    else:
                        result["spd_fix_precision0"] = "-"
                        result["spd_fix_precision1"] = "-"
                        result["spd_fix_precision2"] = "-"
                        result["spd_fix_precision3"] = "-"
                        result["spd_fix_precision_rms"] = "-"

                    jdl = jd.filter(pl.col("quality").cast(float) == 6)
                    if not jdl.is_empty():
                        # 速度失锁精度
                        spd = jdl[f"{file_name}-速度误差"].abs().sort()
                        result["spd_lock_precision0"] = round(
                            spd[int(spd.shape[0] * 0.50)], 3
                        )
                        result["spd_lock_precision1"] = round(
                            spd[int(spd.shape[0] * 0.68)], 3
                        )
                        result["spd_lock_precision2"] = round(
                            spd[int(spd.shape[0] * 0.95)], 3
                        )
                        result["spd_lock_precision3"] = round(
                            spd[int(spd.shape[0] * 0.99)], 3
                        )
                        result["spd_lock_precision_rms"] = str(
                            round(math.sqrt(spd.pow(2).mean()), 3)
                        )
                    else:
                        result["spd_lock_precision0"] = "-"
                        result["spd_lock_precision1"] = "-"
                        result["spd_lock_precision2"] = "-"
                        result["spd_lock_precision3"] = "-"
                        result["spd_lock_precision_rms"] = "-"

                elif data_type == 1 or data_type == 2:
                    result["spd_fix_precision0"] = "-"
                    result["spd_fix_precision1"] = "-"
                    result["spd_fix_precision2"] = "-"
                    result["spd_fix_precision3"] = "-"
                    result["spd_fix_precision_rms"] = "-"

                    result["spd_lock_precision0"] = "-"
                    result["spd_lock_precision1"] = "-"
                    result["spd_lock_precision2"] = "-"
                    result["spd_lock_precision3"] = "-"
                    result["spd_lock_precision_rms"] = "-"
                else:
                    raise Exception(
                        f"当前数据类型为：{data_type} 不支持计算速度数据，只支持nmea和float类型数据"
                    )
            else:
                result["spd_all_precision0"] = "-"
                result["spd_all_precision1"] = "-"
                result["spd_all_precision2"] = "-"
                result["spd_all_precision3"] = "-"
                result["spd_all_precision_rms"] = "-"

                result["spd_fix_precision0"] = "-"
                result["spd_fix_precision1"] = "-"
                result["spd_fix_precision2"] = "-"
                result["spd_fix_precision3"] = "-"
                result["spd_fix_precision_rms"] = "-"

                result["spd_lock_precision0"] = "-"
                result["spd_lock_precision1"] = "-"
                result["spd_lock_precision2"] = "-"
                result["spd_lock_precision3"] = "-"
                result["spd_lock_precision_rms"] = "-"

            print("开始计算航向相关数据！")
            # 航向
            data = join_data.filter(
                (pl.col("yaw").is_not_null())
                & (pl.col("yaw").cast(str) != "")
                & (pl.col("yaw_right").is_not_null())
                & (pl.col("yaw_right").cast(str) != "")
            )
            if not data.is_empty():
                # 航向所有解
                # 判断真值和测试值都为NMEA格式
                if truth_data_type == 0 and data_type == 0:
                    try:
                        data = data.filter(pl.col("spd_right").cast(float) > speed)
                        if data.is_empty():
                            raise ValueError(
                                f"计算航向数据时，你的真值数据中，没有速度大于{speed}m/s 的数据，这会导致纯卫导情况下的heading失锁数据计算不正确！"
                            )
                    except:
                        print(
                            f"在真值筛选速度数据时为空，没有速度大于{speed}m/s 的数据，请检查真值内的速度数据是否正确！"
                        )
                yaw_error = (
                    pl.col("yaw").cast(float) - yaw_er - pl.col("yaw_right").cast(float)
                )
                data = data.with_columns(
                    [
                        pl.when(yaw_error > 180)
                        .then(yaw_error - 360)
                        .when(yaw_error < -180)
                        .then(yaw_error + 360)
                        .otherwise(yaw_error)
                        .alias(f"{file_name}-航向误差"),
                        yaw_error.abs().alias("a_b"),
                    ]
                )
                data = data.with_columns(abs(360 - pl.col("a_b")).alias("aa_b"))
                data = data.with_columns(
                    pl.min_horizontal(["a_b", "aa_b"]).alias("yaw_err")
                )
                n = data["yaw_err"].sort()
                # 计算航向所有解
                result["yaw_all_precision0"] = round(n[int(n.shape[0] * 0.50) - 1], 3)
                result["yaw_all_precision1"] = round(n[int(n.shape[0] * 0.68) - 1], 3)
                result["yaw_all_precision2"] = round(n[int(n.shape[0] * 0.95) - 1], 3)
                result["yaw_all_precision3"] = round(n[int(n.shape[0] * 0.99) - 1], 3)
                result["yaw_all_precision_rms"] = str(
                    round(math.sqrt(n.pow(2).mean()), 3)
                )

                # 计算航向误差
                yaw_err_df = data.select(pl.col("dt"), pl.col(f"{file_name}-航向误差"))
                if not yaw_err_df.is_empty():
                    df_list.append(yaw_err_df)

                # 测试数据格式为NMEA
                if data_type == 0:

                    # 航向过滤固定解
                    n = data.filter(pl.col("quality").cast(float) == 4)[
                        "yaw_err"
                    ].sort()

                    if not n.is_empty():
                        result["yaw_fix_precision0"] = round(
                            n[int(n.shape[0] * 0.50) - 1], 3
                        )
                        result["yaw_fix_precision1"] = round(
                            n[int(n.shape[0] * 0.68) - 1], 3
                        )
                        result["yaw_fix_precision2"] = round(
                            n[int(n.shape[0] * 0.95) - 1], 3
                        )
                        result["yaw_fix_precision3"] = round(
                            n[int(n.shape[0] * 0.99) - 1], 3
                        )
                        result["yaw_fix_precision_rms"] = str(
                            round(math.sqrt(n.pow(2).mean()), 3)
                        )
                    else:
                        result["yaw_fix_precision0"] = "-"
                        result["yaw_fix_precision1"] = "-"
                        result["yaw_fix_precision2"] = "-"
                        result["yaw_fix_precision3"] = "-"
                        result["yaw_fix_precision_rms"] = "-"

                    # 航向失锁精度
                    n = data.filter(pl.col("quality").cast(float) == 6)[
                        "yaw_err"
                    ].sort()

                    if not n.is_empty():
                        result["yaw_lock_precision0"] = round(
                            n[int(n.shape[0] * 0.50) - 1], 3
                        )
                        result["yaw_lock_precision1"] = round(
                            n[int(n.shape[0] * 0.68) - 1], 3
                        )
                        result["yaw_lock_precision2"] = round(
                            n[int(n.shape[0] * 0.95) - 1], 3
                        )
                        result["yaw_lock_precision3"] = round(
                            n[int(n.shape[0] * 0.99) - 1], 3
                        )
                        result["yaw_lock_precision_rms"] = str(
                            round(math.sqrt(n.pow(2).mean()), 3)
                        )
                    else:
                        result["yaw_lock_precision0"] = "-"
                        result["yaw_lock_precision1"] = "-"
                        result["yaw_lock_precision2"] = "-"
                        result["yaw_lock_precision3"] = "-"
                        result["yaw_lock_precision_rms"] = "-"

                elif data_type == 1 or data_type == 2:
                    result["yaw_fix_precision0"] = "-"
                    result["yaw_fix_precision1"] = "-"
                    result["yaw_fix_precision2"] = "-"
                    result["yaw_fix_precision3"] = "-"
                    result["yaw_fix_precision_rms"] = "-"

                    result["yaw_lock_precision0"] = "-"
                    result["yaw_lock_precision1"] = "-"
                    result["yaw_lock_precision2"] = "-"
                    result["yaw_lock_precision3"] = "-"
                    result["yaw_lock_precision_rms"] = "-"

                else:
                    raise Exception(
                        f"当前数据类型为：{data_type} 不支持计算航向数据，只支持nmea和float类型数据"
                    )
            else:
                result["yaw_all_precision0"] = "-"
                result["yaw_all_precision1"] = "-"
                result["yaw_all_precision2"] = "-"
                result["yaw_all_precision3"] = "-"
                result["yaw_all_precision_rms"] = "-"

                result["yaw_fix_precision0"] = "-"
                result["yaw_fix_precision1"] = "-"
                result["yaw_fix_precision2"] = "-"
                result["yaw_fix_precision3"] = "-"
                result["yaw_fix_precision_rms"] = "-"

                result["yaw_lock_precision0"] = "-"
                result["yaw_lock_precision1"] = "-"
                result["yaw_lock_precision2"] = "-"
                result["yaw_lock_precision3"] = "-"
                result["yaw_lock_precision_rms"] = "-"

        print("开始计算横滚相关数据！")
        # 报告为模式4
        if 4 in report_mode or 5 in report_mode:
            # 横滚 roll
            data = join_data.filter(
                (pl.col("roll").is_not_null())
                & (pl.col("roll").cast(str) != "")
                & (pl.col("roll_right").is_not_null())
                & (pl.col("roll_right").cast(str) != "")
            )
            if not data.is_empty():
                roll_error = (
                    pl.col("roll").cast(float)
                    - roll_er
                    - pl.col("roll_right").cast(float)
                )
                data = data.with_columns(
                    [
                        pl.when(roll_error > 180)
                        .then(roll_error - 360)
                        .when(roll_error < -180)
                        .then(roll_error + 360)
                        .otherwise(roll_error)
                        .alias(f"{file_name}-横滚角误差"),
                        roll_error.abs().alias("a_b"),
                    ]
                )
                data = data.with_columns(abs(360 - pl.col("a_b")).alias("aa_b"))
                data = data.with_columns(
                    pl.min_horizontal(["a_b", "aa_b"]).alias("roll_err")
                )
                n = data["roll_err"].sort()

                # 计算横滚所有解
                result["roll_all_precision0"] = round(n[int(n.shape[0] * 0.50)], 3)
                result["roll_all_precision1"] = round(n[int(n.shape[0] * 0.68)], 3)
                result["roll_all_precision2"] = round(n[int(n.shape[0] * 0.95)], 3)
                result["roll_all_precision3"] = round(n[int(n.shape[0] * 0.99)], 3)
                result["roll_all_precision_rms"] = str(
                    round(math.sqrt(n.pow(2).mean()), 3)
                )

                # 计算横滚误差
                roll_err_df = data.select(
                    pl.col("dt"), pl.col(f"{file_name}-横滚角误差")
                )
                if not roll_err_df.is_empty():
                    df_list.append(roll_err_df)

                # nmea格式数据
                if data_type == 0:

                    # 横滚角 固定解计算
                    n = data.filter(pl.col("quality").cast(float) == 4)[
                        "roll_err"
                    ].sort()

                    if not n.is_empty():
                        result["roll_fix_precision0"] = round(
                            n[int(n.shape[0] * 0.50)], 3
                        )
                        result["roll_fix_precision1"] = round(
                            n[int(n.shape[0] * 0.68)], 3
                        )
                        result["roll_fix_precision2"] = round(
                            n[int(n.shape[0] * 0.95)], 3
                        )
                        result["roll_fix_precision3"] = round(
                            n[int(n.shape[0] * 0.99)], 3
                        )
                        result["roll_fix_precision_rms"] = str(
                            round(math.sqrt(n.pow(2).mean()), 3)
                        )
                    else:
                        result["roll_fix_precision0"] = "-"
                        result["roll_fix_precision1"] = "-"
                        result["roll_fix_precision2"] = "-"
                        result["roll_fix_precision3"] = "-"
                        result["roll_fix_precision_rms"] = "-"

                    # 横滚角 失锁计算
                    n = data.filter(pl.col("quality").cast(float) == 6)[
                        "roll_err"
                    ].sort()

                    if not n.is_empty():
                        result["roll_lock_precision0"] = round(
                            n[int(n.shape[0] * 0.50)], 3
                        )
                        result["roll_lock_precision1"] = round(
                            n[int(n.shape[0] * 0.68)], 3
                        )
                        result["roll_lock_precision2"] = round(
                            n[int(n.shape[0] * 0.95)], 3
                        )
                        result["roll_lock_precision3"] = round(
                            n[int(n.shape[0] * 0.99)], 3
                        )
                        result["roll_lock_precision_rms"] = str(
                            round(math.sqrt(n.pow(2).mean()), 3)
                        )
                    else:
                        result["roll_lock_precision0"] = "-"
                        result["roll_lock_precision1"] = "-"
                        result["roll_lock_precision2"] = "-"
                        result["roll_lock_precision3"] = "-"
                        result["roll_lock_precision_rms"] = "-"

                elif data_type == 1 or data_type == 2:
                    result["roll_fix_precision0"] = "-"
                    result["roll_fix_precision1"] = "-"
                    result["roll_fix_precision2"] = "-"
                    result["roll_fix_precision3"] = "-"
                    result["roll_fix_precision_rms"] = "-"

                    result["roll_lock_precision0"] = "-"
                    result["roll_lock_precision1"] = "-"
                    result["roll_lock_precision2"] = "-"
                    result["roll_lock_precision3"] = "-"
                    result["roll_lock_precision_rms"] = "-"
                else:
                    raise Exception(
                        f"当前数据类型为：{data_type} 不支持计算横滚数据，只支持nmea和float类型数据"
                    )
            else:
                result["roll_all_precision0"] = "-"
                result["roll_all_precision1"] = "-"
                result["roll_all_precision2"] = "-"
                result["roll_all_precision3"] = "-"
                result["roll_all_precision_rms"] = "-"

                result["roll_fix_precision0"] = "-"
                result["roll_fix_precision1"] = "-"
                result["roll_fix_precision2"] = "-"
                result["roll_fix_precision3"] = "-"
                result["roll_fix_precision_rms"] = "-"

                result["roll_lock_precision0"] = "-"
                result["roll_lock_precision1"] = "-"
                result["roll_lock_precision2"] = "-"
                result["roll_lock_precision3"] = "-"
                result["roll_lock_precision_rms"] = "-"

            print("开始计算俯仰相关数据！")
            # 俯仰  pitch
            data = join_data.filter(
                (pl.col("pitch").is_not_null())
                & (pl.col("pitch").cast(str) != "")
                & (pl.col("pitch_right").is_not_null())
                & (pl.col("pitch_right").cast(str) != "")
            )
            # 判断过滤数据后是否为空
            if not data.is_empty():

                # 俯仰角所有解
                pitch_error = (
                    pl.col("pitch").cast(float)
                    - pitch_er
                    - pl.col("pitch_right").cast(float)
                )
                data = data.with_columns(
                    [
                        pl.when(pitch_error > 180)
                        .then(pitch_error - 360)
                        .when(pitch_error < -180)
                        .then(pitch_error + 360)
                        .otherwise(pitch_error)
                        .alias(f"{file_name}-俯仰角误差"),
                        pitch_error.abs().alias("a_b"),
                    ]
                )
                data = data.with_columns(abs(360 - pl.col("a_b")).alias("aa_b"))
                data = data.with_columns(
                    pl.min_horizontal(["a_b", "aa_b"]).alias("pitch_err")
                )

                # # 转化二进制列为普通列
                # for col_name in data.columns:
                #     dtype = data[col_name].dtype
                #     if dtype == pl.Binary:
                #         # 先将二进制转换为字符串，然后转换为浮点数
                #         data = data.with_columns(pl.col(col_name).cast(float).alias(col_name))
                #
                # data.write_csv(r'C:\Users\15878\Desktop\pitch.csv')

                n = data["pitch_err"].sort()
                result["pitch_all_precision0"] = round(n[int(n.shape[0] * 0.50)], 3)
                result["pitch_all_precision1"] = round(n[int(n.shape[0] * 0.68)], 3)
                result["pitch_all_precision2"] = round(n[int(n.shape[0] * 0.95)], 3)
                result["pitch_all_precision3"] = round(n[int(n.shape[0] * 0.99)], 3)
                result["pitch_all_precision_rms"] = str(
                    round(math.sqrt(n.pow(2).mean()), 3)
                )

                # 计算横滚误差
                pitch_err_df = data.select(
                    pl.col("dt"), pl.col(f"{file_name}-俯仰角误差")
                )
                if not pitch_err_df.is_empty():
                    df_list.append(pitch_err_df)

                if data_type == 0:

                    # 俯仰固定解
                    n = data.filter(pl.col("quality").cast(float) == 4)[
                        "pitch_err"
                    ].sort()
                    if not n.is_empty():
                        result["pitch_fix_precision0"] = round(
                            n[int(n.shape[0] * 0.50)], 3
                        )
                        result["pitch_fix_precision1"] = round(
                            n[int(n.shape[0] * 0.68)], 3
                        )
                        result["pitch_fix_precision2"] = round(
                            n[int(n.shape[0] * 0.95)], 3
                        )
                        result["pitch_fix_precision3"] = round(
                            n[int(n.shape[0] * 0.99)], 3
                        )
                        result["pitch_fix_precision_rms"] = str(
                            round(math.sqrt(n.pow(2).mean()), 3)
                        )
                    else:
                        result["pitch_fix_precision0"] = "-"
                        result["pitch_fix_precision1"] = "-"
                        result["pitch_fix_precision2"] = "-"
                        result["pitch_fix_precision3"] = "-"
                        result["pitch_fix_precision_rms"] = "-"

                    # 俯仰失锁精度
                    n = data.filter(pl.col("quality").cast(float) == 6)[
                        "pitch_err"
                    ].sort()
                    if not n.is_empty():
                        result["pitch_lock_precision0"] = round(
                            n[int(n.shape[0] * 0.50)], 3
                        )
                        result["pitch_lock_precision1"] = round(
                            n[int(n.shape[0] * 0.68)], 3
                        )
                        result["pitch_lock_precision2"] = round(
                            n[int(n.shape[0] * 0.95)], 3
                        )
                        result["pitch_lock_precision3"] = round(
                            n[int(n.shape[0] * 0.99)], 3
                        )
                        result["pitch_lock_precision_rms"] = str(
                            round(math.sqrt(n.pow(2).mean()), 3)
                        )
                    else:
                        result["pitch_lock_precision0"] = "-"
                        result["pitch_lock_precision1"] = "-"
                        result["pitch_lock_precision2"] = "-"
                        result["pitch_lock_precision3"] = "-"
                        result["pitch_lock_precision_rms"] = "-"

                elif data_type == 1 or data_type == 2:
                    result["pitch_fix_precision0"] = "-"
                    result["pitch_fix_precision1"] = "-"
                    result["pitch_fix_precision2"] = "-"
                    result["pitch_fix_precision3"] = "-"
                    result["pitch_fix_precision_rms"] = "-"

                    result["pitch_lock_precision0"] = "-"
                    result["pitch_lock_precision1"] = "-"
                    result["pitch_lock_precision2"] = "-"
                    result["pitch_lock_precision3"] = "-"
                    result["pitch_lock_precision_rms"] = "-"

                else:
                    raise Exception(
                        f"当前数据类型为：{data_type} 不支持计算横滚数据,只支持nmea和float类型数据"
                    )

            else:
                result["pitch_all_precision0"] = "-"
                result["pitch_all_precision1"] = "-"
                result["pitch_all_precision2"] = "-"
                result["pitch_all_precision3"] = "-"
                result["pitch_all_precision_rms"] = "-"

                result["pitch_fix_precision0"] = "-"
                result["pitch_fix_precision1"] = "-"
                result["pitch_fix_precision2"] = "-"
                result["pitch_fix_precision3"] = "-"
                result["pitch_fix_precision_rms"] = "-"

                result["pitch_lock_precision0"] = "-"
                result["pitch_lock_precision1"] = "-"
                result["pitch_lock_precision2"] = "-"
                result["pitch_lock_precision3"] = "-"
                result["pitch_lock_precision_rms"] = "-"

        print("开始计算误差数据表！")

        # 判断模式5
        if 5 in report_mode:
            print("开始计算pitch、roll、yaw数据!")
            new_join_data = join_data.with_columns(
                [
                    (
                        pl.when(
                            pl.col("pitch").is_null() | pl.col("pitch_right").is_null()
                        )
                        .then(None)
                        .otherwise(
                            pl.col("pitch").cast(float)
                            - pitch_er
                            - pl.col("pitch_right").cast(float)
                        )
                    ).alias("Error_pitch"),
                    (
                        pl.when(
                            pl.col("roll").is_null() | pl.col("roll_right").is_null()
                        )
                        .then(None)
                        .otherwise(
                            pl.col("roll").cast(float)
                            - roll_er
                            - pl.col("roll_right").cast(float)
                        )
                    ).alias("Error_roll"),
                    (
                        pl.when(pl.col("yaw").is_null() | pl.col("yaw_right").is_null())
                        .then(None)
                        .otherwise(
                            pl.col("yaw").cast(float)
                            - yaw_er
                            - pl.col("yaw_right").cast(float)
                        )
                    ).alias("Error_yaw"),
                ]
            )
            new_join_data = new_join_data.with_columns(
                [
                    pl.when(pl.col("Error_pitch") > 180)
                    .then(pl.col("Error_pitch") - 360)
                    .when(pl.col("Error_pitch") < -180)
                    .then(pl.col("Error_pitch") + 360)
                    .otherwise(pl.col("Error_pitch"))
                    .alias("Error_pitch"),
                    pl.when(pl.col("Error_roll") > 180)
                    .then(pl.col("Error_roll") - 360)
                    .when(pl.col("Error_roll") < -180)
                    .then(pl.col("Error_roll") + 360)
                    .otherwise(pl.col("Error_roll"))
                    .alias("Error_roll"),
                    pl.when(pl.col("Error_yaw") > 180)
                    .then(pl.col("Error_yaw") - 360)
                    .when(pl.col("Error_yaw") < -180)
                    .then(pl.col("Error_yaw") + 360)
                    .otherwise(pl.col("Error_yaw"))
                    .alias("Error_yaw"),
                ]
            )
            if data_type == 0:
                time_name = "UTC_time(s)"
                new_join_data = new_join_data.with_columns(
                    pl.col("dt")
                    .map_elements(
                        lambda x: f"{x.hour:02d}{x.minute:02d}{x.second:02d}.{x.microsecond // 1000:03d}"
                    )
                    .alias(time_name)
                )
            else:
                time_name = "GPS_Time(s)"
                new_join_data = new_join_data.with_columns(
                    pl.col("gpstime").alias(time_name).cast(str)
                )

            print("开始组合水平误差和速度误差数据表！")
            if spd_err_df is not None and not spd_err_df.is_empty():
                mix_err_df = (
                    mix_err_df.join(spd_err_df, on="dt", how="outer")
                    .with_columns(
                        [
                            pl.col(f"{file_name}-水平误差").alias("Error_Hor"),
                            pl.col(f"{file_name}-速度误差").alias("Error_Vel"),
                        ]
                    )
                    .drop("dt_right")
                )
            else:
                mix_err_df = mix_err_df.with_columns(
                    [
                        pl.col(f"{file_name}-水平误差").alias("Error_Hor"),
                        pl.lit(None).alias("Error_Vel"),
                    ]
                )

            # new_join_data.write_csv(r"C:\Users\15878\Desktop\new_join_data.csv")
            # mix_err_df.write_csv(r"C:\Users\15878\Desktop\mix_err_df.csv")

            print("开始汇总所有误差数据！")
            new_join_data = new_join_data.join(mix_err_df, on="dt", how="outer")
            # new_join_data.write_csv(r"C:\Users\15878\Desktop\new_join_data1.csv")

            print("挑选主数据表内的数据！")
            # 从主表内挑出要输出的数据
            new_join_data = new_join_data.select(
                pl.col(time_name),
                pl.col("lat").cast(float).alias("UUT_lat"),
                pl.col("lon").cast(float).alias("UUT_lon"),
                pl.col("hei").cast(float).alias("UUT_hei"),
                pl.col("numSV").cast(int).alias("UUT_satellites"),
                pl.col("quality").cast(int).alias("UUT_status"),
                pl.col("pitch").cast(float).round(3).alias("UUT_pitch"),
                pl.col("roll").cast(float).round(3).alias("UUT_roll"),
                pl.col("yaw").cast(float).round(3).alias("UUT_yaw"),
                pl.col("hei_right").cast(float).round(3).alias("Truth_hei"),
                pl.col("yaw_right").cast(float).round(3).alias("Truth_yaw"),
                pl.col(f"{file_name}-高程误差")
                .cast(float)
                .round(3)
                .alias("Error_High"),
                pl.col("Error_Hor").cast(float).round(3),
                pl.col("Error_East").cast(float).round(3),
                pl.col("Error_North").cast(float).round(3),
                pl.col("Error_Up").cast(float).round(3),
                pl.col("Error_X").cast(float).round(3),
                pl.col("Error_Y").cast(float).round(3),
                pl.col("Error_Vel").cast(float).round(3),
                pl.col("Error_pitch").cast(float).round(3),
                pl.col("Error_roll").cast(float).round(3),
                pl.col("Error_yaw").cast(float).round(3),
            )
            print("开始计算平均值！")
            # 高度误差平均值
            avg_hei = new_join_data["Error_High"].mean()
            avg_spd = new_join_data["Error_Vel"].mean()
            avg_pitch = new_join_data["Error_pitch"].mean()
            avg_roll = new_join_data["Error_roll"].mean()
            avg_yaw = new_join_data["Error_yaw"].mean()
            avg_hor = new_join_data["Error_Hor"].mean()
            avg_east = new_join_data["Error_East"].mean()
            avg_north = new_join_data["Error_North"].mean()
            avg_up = new_join_data["Error_Up"].mean()
            avg_x = new_join_data["Error_X"].mean()
            avg_y = new_join_data["Error_Y"].mean()

            # 平均值合成字典
            avg_dict = {
                "Error_Hor": avg_hor,
                "Error_East": avg_east,
                "Error_North": avg_north,
                "Error_Up": avg_up,
                "Error_X": avg_x,
                "Error_Y": avg_y,
                "Error_High": avg_hei,
                "Error_Vel": avg_spd,
                "Error_yaw": avg_yaw,
                "Error_roll": avg_roll,
                "Error_pitch": avg_pitch,
            }

            # 字典转列表
            avg_df = pl.DataFrame([avg_dict]).with_columns(
                pl.lit(None).alias(time_name),
                pl.lit(None).alias("UUT_lat"),
                pl.lit(None).alias("UUT_lon"),
                pl.lit(None).alias("UUT_hei"),
                pl.lit(None).alias("UUT_satellites"),
                pl.lit(None).alias("UUT_status"),
                pl.lit(None).alias("UUT_pitch"),
                pl.lit(None).alias("UUT_roll"),
                pl.lit(None).alias("UUT_yaw"),
                pl.lit(None).alias("Truth_hei"),
                pl.lit(None).alias("Truth_yaw"),
            )

            print("开始排序误差数据表内数据！")
            # 按照主表的列顺序进行排序
            avg_df = avg_df.select(new_join_data.columns)

            # 垂直拼接最后的数据表和平均值表
            result_df = pl.concat([new_join_data, avg_df], how="vertical")
            print("开始写入数据表！")
            # 输出列表到文件
            result_df.write_csv(
                os.path.join(
                    os.path.split(config["realfile"])[0], f"{file_name}_err_result.csv"
                )
            )

        print("开始计算失锁表格内的数据！")
        # 计算失锁数据
        if 4 in report_mode:
            AnalysisReport.read_islosing_lock(result, join_data, source)
        return {"source": source, "result": result, "df_list": df_list}

    @staticmethod
    def process_lose_lock_data(
        flag, time_long, start_time, end_time, df, config, filename
    ):
        """
        计算失锁数据
        @param flag: 失锁阶段标志
        @param time_long: 失锁时长
        @param start_time: 开始时间
        @param end_time: 结束时间
        @param df: 数据表
        @param config: 配置信息
        @param filename: 文件名
        @return: 返回字典，里面是计算的当前失锁阶段的各个数据
        """

        # 初始化数据
        lose_lock = {}
        speed = float(config.get("speed") or 0.0)
        pitch_er = float(config.get("pitch_er").get(filename) or 0.0)
        roll_er = float(config.get("roll_er").get(filename) or 0.0)
        yaw_er = float(config.get("yaw_er").get(filename) or 0.0)
        test_data_type = config.get("data_type")
        truth_data_type = config.get("truth_data_type")

        # 过滤对应的时间段
        filter_df = df.filter((pl.col("dt") >= start_time) & (pl.col("dt") < end_time))
        if not filter_df.is_empty() and filter_df.shape[0] >= float(time_long):
            lose_lock["flag"] = flag
            lose_lock["time"] = time_long

            # 下移一行
            lock_dis_df = filter_df.with_columns(
                pl.col("lat_right").shift(1).alias("lat_right_down"),
                pl.col("lon_right").shift(1).alias("lon_right_down"),
                pl.col("alt_right").shift(1).alias("alt_right_down"),
            )

            lock_dis_df = lock_dis_df.filter(pl.col("lat_right_down").is_not_null())

            # 计算水平失锁数据
            lock_dis_after_df = lock_dis_df.with_columns(
                pl.col("lat_right").cast(float),
                pl.col("lon_right").cast(float),
                pl.col("alt_right").cast(float),
                pl.col("lat_right_down").cast(float),
                pl.col("lon_right_down").cast(float),
                pl.col("alt_right_down").cast(float),
            )[
                [
                    "lat_right",
                    "lon_right",
                    "alt_right",
                    "lat_right_down",
                    "lon_right_down",
                    "alt_right_down",
                ]
            ].map_rows(
                FunctionGroup.euclidian_distance, return_dtype=pl.Float64
            )
            lose_lock["hoz_dis"] = lock_dis_after_df["map"].sum()

            # 计算失锁最大误差
            lock_er_df = filter_df.with_columns(
                pl.col("lat").cast(float),
                pl.col("lon").cast(float),
                pl.col("alt").cast(float),
                pl.col("lat_right").cast(float),
                pl.col("lon_right").cast(float),
                pl.col("alt_right").cast(float),
            )[["lat", "lon", "alt", "lat_right", "lon_right", "alt_right"]].map_rows(
                FunctionGroup.euclidian_distance, return_dtype=pl.Float64
            )
            lose_lock["hoz_err"] = lock_er_df["map"].max()

            # 检查hoz_err是否为None，避免除零错误和round错误
            if lose_lock["hoz_err"] is not None and lose_lock["hoz_dis"] != 0:
                lose_lock["hor_per"] = round(
                    lose_lock["hoz_err"] / lose_lock["hoz_dis"] * 100, 3
                )
                lose_lock["hor_err_rms"] = round(
                    math.sqrt(lock_er_df["map"].pow(2).mean()), 3
                )
            else:
                lose_lock["hor_per"] = "-"
                lose_lock["hor_err_rms"] = "-"
                if lose_lock["hoz_err"] is None:
                    lose_lock["hoz_err"] = "-"

            # 计算速度失锁数据
            filter_spd = filter_df.filter(
                (pl.col("spd").is_not_null())
                & (pl.col("spd_right").is_not_null())
                & (pl.col("spd").cast(str) != "")
                & (pl.col("spd_right").cast(str) != "")
            )
            if not filter_spd.is_empty():
                filter_spd = filter_spd.with_columns(
                    abs(
                        pl.col("spd").cast(float) - pl.col("spd_right").cast(float)
                    ).alias("difference4")
                )

                # 检查max值是否为None
                max_spd_diff = filter_spd["difference4"].max()
                if max_spd_diff is not None:
                    lose_lock["spd_err"] = round(max_spd_diff, 3)
                    lose_lock["spd_rms"] = str(
                        round(math.sqrt(filter_spd["difference4"].pow(2).mean()), 3)
                    )
                else:
                    lose_lock["spd_err"] = "-"
                    lose_lock["spd_rms"] = "-"
            else:
                lose_lock["spd_err"] = "-"
                lose_lock["spd_rms"] = "-"

            # # 计算高程失锁数据
            # lose_lock['hei_dis'] = round(lock_dis_df.with_columns(abs(pl.col('alt_right').cast(float) - pl.col('alt_right_down').cast(float)).alias('difference'))['difference'].sum(), 3)
            # lose_lock['hei_err'] = round(filter_df.with_columns(abs(pl.col('alt').cast(float) - pl.col('alt_right').cast(float)).alias('difference1'))['difference1'].max(), 3)
            # lose_lock['hei_per'] = round(lose_lock['hei_err'] / lose_lock['hei_dis'] * 100, 3)
            # lose_lock['hei_err_rms'] = round(math.sqrt(filter_df.with_columns(abs(pl.col('alt').cast(float) - pl.col('alt_right').cast(float)).alias('difference2'))['difference2'].pow(2).mean()), 3)

            # 计算航向失锁数据
            filter_yaw = filter_df.filter(
                (pl.col("yaw").is_not_null())
                & (pl.col("yaw_right").is_not_null())
                & (pl.col("yaw").cast(str) != "")
                & (pl.col("yaw_right").cast(str) != "")
            )
            if not filter_yaw.is_empty():
                try:
                    if truth_data_type == 0 and test_data_type == 0:
                        filter_yaw = filter_yaw.filter(
                            pl.col("spd_right").cast(float) > speed
                        )
                        if filter_yaw.is_empty():
                            raise ValueError(
                                f"你的真值数据中，没有速度大于{speed}m/s 的数据，这会导致纯卫导情况下的heading失锁数据计算不正确！"
                            )

                except:
                    print(
                        f"在真值筛选速度数据时为空，没有速度大于{speed}m/s 的数据，请检查真值内的速度数据是否正确！"
                    )

                # 检查filter_yaw是否为空，避免后续计算出错
                if not filter_yaw.is_empty():
                    filter_yaw = filter_yaw.with_columns(
                        abs(
                            pl.col("yaw").cast(float)
                            - yaw_er
                            - pl.col("yaw_right").cast(float)
                        ).alias("difference3")
                    )
                    filter_yaw = filter_yaw.with_columns(
                        abs(360 - pl.col("difference3")).alias("difference4")
                    )
                    yaw_difference = filter_yaw[
                        ["difference3", "difference4"]
                    ].min_horizontal()

                    # 检查yaw_difference.max()是否为None
                    max_yaw_diff = yaw_difference.max()
                    if max_yaw_diff is not None:
                        lose_lock["yaw_err"] = round(max_yaw_diff, 3)
                        lose_lock["yaw_rms"] = str(
                            round(math.sqrt(yaw_difference.pow(2).mean()), 3)
                        )
                    else:
                        lose_lock["yaw_err"] = "-"
                        lose_lock["yaw_rms"] = "-"
                else:
                    lose_lock["yaw_err"] = "-"
                    lose_lock["yaw_rms"] = "-"
            else:
                lose_lock["yaw_err"] = "-"
                lose_lock["yaw_rms"] = "-"

            # 计算横滚角失锁数据
            filter_roll = filter_df.filter(
                (pl.col("roll").is_not_null())
                & (pl.col("roll_right").is_not_null())
                & (pl.col("roll").cast(str) != "")
                & (pl.col("roll_right").cast(str) != "")
            )
            if not filter_roll.is_empty():
                filter_roll = filter_roll.with_columns(
                    abs(
                        pl.col("roll").cast(float)
                        - roll_er
                        - pl.col("roll_right").cast(float)
                    ).alias("difference5")
                )
                filter_roll = filter_roll.with_columns(
                    abs(360 - pl.col("difference5")).alias("difference6")
                )
                roll_difference = filter_roll[
                    ["difference5", "difference6"]
                ].min_horizontal()

                # 检查roll_difference.max()是否为None
                max_roll_diff = roll_difference.max()
                if max_roll_diff is not None:
                    lose_lock["roll_err"] = round(max_roll_diff, 3)
                    lose_lock["roll_rms"] = str(
                        round(math.sqrt(roll_difference.pow(2).mean()), 3)
                    )
                else:
                    lose_lock["roll_err"] = "-"
                    lose_lock["roll_rms"] = "-"
            else:
                lose_lock["roll_err"] = "-"
                lose_lock["roll_rms"] = "-"

            # 计算俯仰角失锁数据
            filter_pitch = filter_df.filter(
                (pl.col("pitch").is_not_null())
                & (pl.col("pitch_right").is_not_null())
                & (pl.col("pitch").cast(str) != "")
                & (pl.col("pitch_right").cast(str) != "")
            )
            if not filter_pitch.is_empty():
                filter_pitch = filter_pitch.with_columns(
                    abs(
                        pl.col("pitch").cast(float)
                        - pitch_er
                        - pl.col("pitch_right").cast(float)
                    ).alias("difference6")
                )
                filter_pitch = filter_pitch.with_columns(
                    abs(360 - pl.col("difference6")).alias("difference7")
                )
                pitch_difference = filter_pitch[
                    ["difference6", "difference7"]
                ].min_horizontal()

                # 检查pitch_difference.max()是否为None
                max_pitch_diff = pitch_difference.max()
                if max_pitch_diff is not None:
                    lose_lock["pitch_err"] = round(max_pitch_diff, 3)
                    lose_lock["pitch_rms"] = str(
                        round(math.sqrt(pitch_difference.pow(2).mean()), 3)
                    )
                else:
                    lose_lock["pitch_err"] = "-"
                    lose_lock["pitch_rms"] = "-"
            else:
                lose_lock["pitch_err"] = "-"
                lose_lock["pitch_rms"] = "-"

        return lose_lock

    @staticmethod
    def read_islosing_lock(result, df, filename):
        """
        统计出失锁的时间段
        @param result: 结果
        @param df: 数据表
        @param filename: 文件名
        @return:
        """

        # 过滤失锁数据
        segments = []
        previous_value = None
        current_start_time = None
        config = result.get("config")
        test_data_type = config.get("data_type", 5)

        # 判断测试数据的格式
        if test_data_type == 0:
            print("开始判断测试数据表内的数据状态是否有失锁!")
            # 第一个点和最后一个点定位状态都不是6
            if df["quality"][0] != "6" and df["quality"][-1] != "6":
                # print('1************************************************')
                for row in df.to_dicts():
                    current_value = row["quality"]
                    if previous_value is None:
                        if current_value != "6":
                            current_start_time = row["dt"]
                        previous_value = current_value
                        continue
                    if current_value == "6" and previous_value != "6":
                        current_start_time = row["dt"]
                    elif current_value != "6" and previous_value == "6":
                        end_time = row["dt"]
                        duration = (end_time - current_start_time).total_seconds()
                        if duration >= 10:
                            segments.append(
                                {
                                    "start_time": current_start_time,
                                    "end_time": end_time,
                                    "duration": duration,
                                }
                            )
                    previous_value = current_value

            # 第一个点是6，最后一个点不是6
            elif df["quality"][0] == "6" and df["quality"][-1] != "6":
                # print('2************************************************')
                for row in df.to_dicts():
                    current_value = row["quality"]
                    if previous_value is None:
                        current_start_time = row["dt"]
                        previous_value = current_value
                        continue
                    if current_value == "6" and previous_value != "6":
                        current_start_time = row["dt"]
                    elif current_value != "6" and previous_value == "6":
                        end_time = row["dt"]
                        duration = (end_time - current_start_time).total_seconds()
                        if duration >= 10:
                            segments.append(
                                {
                                    "start_time": current_start_time,
                                    "end_time": end_time,
                                    "duration": duration,
                                }
                            )
                    previous_value = current_value

            elif df["quality"][0] != "6" and df["quality"][-1] == "6":
                # print('3************************************************')
                for row in df.to_dicts():
                    current_value = row["quality"]
                    if previous_value is None:
                        if current_value != "6":
                            current_start_time = row["dt"]
                        previous_value = current_value
                        continue
                    if current_value == "6" and previous_value != "6":
                        current_start_time = row["dt"]
                    elif current_value != "6" and previous_value == "6":
                        end_time = row["dt"]
                        duration = (end_time - current_start_time).total_seconds()
                        if duration >= 10:
                            segments.append(
                                {
                                    "start_time": current_start_time,
                                    "end_time": end_time,
                                    "duration": duration,
                                }
                            )
                    previous_value = current_value
                if previous_value == "6":
                    end_time = df["dt"][-1]
                    duration = (end_time - current_start_time).total_seconds()
                    if duration >= 10:
                        segments.append(
                            {
                                "start_time": current_start_time,
                                "end_time": end_time,
                                "duration": duration,
                            }
                        )

            elif df["quality"][0] == "6" and df["quality"][-1] == "6":
                # print('4************************************************')
                if all(df["quality"] == "6"):
                    # print('4-1************************************************')
                    start_time = df["dt"][0]
                    end_time = df["dt"][-1]
                    duration = (end_time - start_time).total_seconds()
                    if duration >= 10:
                        segments.append(
                            {
                                "start_time": start_time,
                                "end_time": end_time,
                                "duration": duration,
                            }
                        )
                else:
                    # print('4-2************************************************')
                    for row in df.to_dicts():
                        current_value = row["quality"]
                        if previous_value is None:
                            current_start_time = row["dt"]
                            previous_value = current_value
                            continue
                        if current_value == "6" and previous_value != "6":
                            current_start_time = row["dt"]
                        elif current_value != "6" and previous_value == "6":
                            end_time = row["dt"]
                            duration = (end_time - current_start_time).total_seconds()
                            if duration >= 10:
                                segments.append(
                                    {
                                        "start_time": current_start_time,
                                        "end_time": end_time,
                                        "duration": duration,
                                    }
                                )
                        previous_value = current_value
                    if previous_value == "6":
                        end_time = df["dt"][-1]
                        duration = (end_time - current_start_time).total_seconds()
                        if duration >= 10:
                            segments.append(
                                {
                                    "start_time": current_start_time,
                                    "end_time": end_time,
                                    "duration": duration,
                                }
                            )

        # print(segments)
        lose_list = []
        # 判断是否有失锁数据
        if len(segments) > 0:
            flag = 1
            # 开始计算失锁数据
            for segment in segments:
                start_time = segment["start_time"]
                end_time_10s = segment["start_time"] + datetime.timedelta(seconds=10)
                lose_lock_10 = AnalysisReport.process_lose_lock_data(
                    f"{flag}", "10", start_time, end_time_10s, df, config, filename
                )
                if lose_lock_10:
                    lose_list.append(lose_lock_10)

                if segment["duration"] >= 30:
                    end_time_30s = start_time + datetime.timedelta(seconds=30)
                    lose_lock_30 = AnalysisReport.process_lose_lock_data(
                        f"{flag}", "30", start_time, end_time_30s, df, config, filename
                    )
                else:
                    lose_lock_30 = {}
                if lose_lock_30:
                    lose_list.append(lose_lock_30)

                if segment["duration"] >= 60:
                    end_time_60s = start_time + datetime.timedelta(seconds=60)
                    lose_lock_60 = AnalysisReport.process_lose_lock_data(
                        f"{flag}", "60", start_time, end_time_60s, df, config, filename
                    )
                else:
                    lose_lock_60 = {}
                if lose_lock_60:
                    lose_list.append(lose_lock_60)

                if lose_lock_10 or lose_lock_30 or lose_lock_60:
                    flag += 1

        result["realse_data"] = lose_list

    def to_xlsx(self):
        """
        将数据写入Excel
        @return:
        """
        report_name = self.config.get("name") or "默认报告名称"
        route_name = self.config.get("route") or "默认路线"
        report_mode = self.config.get("report_mode")
        wb = openpyxl.Workbook()
        if 1 in report_mode:
            self.mode1(self.result, wb)
        if 2 in report_mode:
            self.mode2(self.result, wb)
        if 3 in report_mode:
            self.mode3(self.result, wb)
        if 4 in report_mode:
            self.mode4(self.result, wb)
        if 6 in report_mode:  # 新增浮点精度模式
            self.float_precision_mode(self.result, wb)
        self.dr_lock_to(self.result, wb)
        wb.remove(wb.worksheets[0])
        file = os.path.join(
            os.path.split(self.config["realfile"])[0],
            f"{report_name}-{route_name}.xlsx",
        )
        wb.save(file)
        print(file)
        return file

    # 差分龄期与精度统计1
    def mode1(self, datas, wb):
        """
        模式一
        @param datas:
        @param wb:
        @return:
        """
        # 模式一
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )
        center_alignment = Alignment(horizontal="center", vertical="center")
        fill = PatternFill(
            start_color="BDD7EE", end_color="BDD7EE", fill_type="solid"
        )  # 这里是绿色背景
        sheet = wb.create_sheet(title="差分龄期与精度统计(模式一)")
        srow = 1
        col = 1

        # 表1>>>表头
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
            "固定率(%)",
            "浮点率(%)",
            "伪距率(%)",
            "单点率(%)",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        c = sheet.cell(srow, col, "差分龄期(%)")
        c.fill = fill
        c.alignment = center_alignment
        c.border = thin_border
        c.font = equal_spacing_font
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 3
        )
        c.fill = fill
        c.alignment = center_alignment
        c.border = thin_border
        srow += 1

        headers = ["1s", "<=2s", ">10s", "Max(s)"]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1
        # 切换到数据行
        srow += 1
        tr = srow

        # 表1>>>数据
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                print("服务为：", enri)
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                print("设备为：", device)
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
                print("挂载点为：", mountp)
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )
            self.result_date = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).date()
            self.result_start_time = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()
            self.result_end_time = datetime.datetime.strptime(
                data.get("end_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()

            # 获取各个表格的值
            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("fix_rate"),
                data.get("float_rate"),
                data.get("pseudodistance_rate"),
                data.get("single_rate"),
                data.get("diffage=1"),
                data.get("diffage<=2"),
                data.get("diffage>10"),
                data.get("max"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表2>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表2>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )
            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("hfix_precision0"),
                data.get("hfix_precision1"),
                data.get("hfix_precision2"),
                data.get("hfix_precision3"),
                data.get("hfix_precision_rms"),
                data.get("hall_precision0"),
                data.get("hall_precision1"),
                data.get("hall_precision2"),
                data.get("hall_precision3"),
                data.get("hall_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表3>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表3>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("vfix_precision0"),
                data.get("vfix_precision1"),
                data.get("vfix_precision2"),
                data.get("vfix_precision3"),
                data.get("vfix_precision_rms"),
                data.get("vall_precision0"),
                data.get("vall_precision1"),
                data.get("vall_precision2"),
                data.get("vall_precision3"),
                data.get("vall_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表4>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平相同历元固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 2):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平固定错误率(%)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 1
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 2

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 2):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "固定历元数")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 1
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col -= 7
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "相同固定",
            "总固定",
            "相同固定",
            "总固定",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表4>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )
            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("same_hfix_precision0"),
                data.get("same_hfix_precision1"),
                data.get("same_hfix_precision2"),
                data.get("same_hfix_precision3"),
                data.get("same_hfix_precision_rms"),
                data.get("distance_same_fix_percent"),
                data.get("distance_all_fix_percent"),
                data.get("same_time_col_numbers"),
                data.get("all_same_time_col_numbers"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表5>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程相同历元固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 2):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程固定错误率(%)")
        sheet.column_dimensions[sheet.cell(srow, col).column_letter].width = 12
        sheet.column_dimensions[sheet.cell(srow, col + 1).column_letter].width = 12
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 1
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 2

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 2):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "固定历元数")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 1
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col -= 7
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "相同固定",
            "总固定",
            "相同固定",
            "总固定",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表5>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )
            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("same_vfix_precision0"),
                data.get("same_vfix_precision1"),
                data.get("same_vfix_precision2"),
                data.get("same_vfix_precision3"),
                data.get("same_vfix_precision_rms"),
                data.get("height_same_fix_percent"),
                data.get("height_all_fix_percent"),
                data.get("same_time_col_numbers"),
                data.get("all_same_time_col_numbers"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

    # 模式二
    def mode2(self, datas, wb):
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )
        center_alignment = Alignment(horizontal="center", vertical="center")
        fill = PatternFill(
            start_color="BDD7EE", end_color="BDD7EE", fill_type="solid"
        )  # 这里是绿色背景
        sheet = wb.create_sheet(title="差分龄期与精度统计(模式二)")

        srow = 1
        col = 1

        # 表1>>>表头
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
            "固定率(%)",
            "浮点率(%)",
            "伪距率(%)",
            "单点率(%)",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        c = sheet.cell(srow, col, "差分龄期(%)")
        c.fill = fill
        c.alignment = center_alignment
        c.border = thin_border
        c.font = equal_spacing_font
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 3
        )
        c.fill = fill
        c.alignment = center_alignment
        c.border = thin_border
        srow += 1

        headers = ["1s", "<=2s", ">10s", "Max(s)"]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1
        # 切换到数据行
        srow += 1
        tr = srow

        # 表1>>>数据
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 获取各个表格的值
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )
            self.result_date = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).date()
            self.result_start_time = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()
            self.result_end_time = datetime.datetime.strptime(
                data.get("end_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()
            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("fix_rate"),
                data.get("float_rate"),
                data.get("pseudodistance_rate"),
                data.get("single_rate"),
                data.get("diffage=1"),
                data.get("diffage<=2"),
                data.get("diffage>10"),
                data.get("max"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表2>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表2>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("hfix_precision0"),
                data.get("hfix_precision1"),
                data.get("hfix_precision2"),
                data.get("hfix_precision3"),
                data.get("hfix_precision_rms"),
                data.get("hall_precision0"),
                data.get("hall_precision1"),
                data.get("hall_precision2"),
                data.get("hall_precision3"),
                data.get("hall_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表3>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表3>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("vfix_precision0"),
                data.get("vfix_precision1"),
                data.get("vfix_precision2"),
                data.get("vfix_precision3"),
                data.get("vfix_precision_rms"),
                data.get("vfix_precision0"),
                data.get("vfix_precision1"),
                data.get("vall_precision2"),
                data.get("vall_precision3"),
                data.get("vall_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表4>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "速度固定解精度(m/s)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "速度所有解精度(m/s)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表4>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("spd_fix_precision0"),
                data.get("spd_fix_precision1"),
                data.get("spd_fix_precision2"),
                data.get("spd_fix_precision3"),
                data.get("spd_fix_precision_rms"),
                data.get("spd_all_precision0"),
                data.get("spd_all_precision1"),
                data.get("spd_all_precision2"),
                data.get("spd_all_precision3"),
                data.get("spd_all_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表5>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "航向固定解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "航向所有解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表5>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("yaw_fix_precision0"),
                data.get("yaw_fix_precision1"),
                data.get("yaw_fix_precision2"),
                data.get("yaw_fix_precision3"),
                data.get("yaw_fix_precision_rms"),
                data.get("yaw_all_precision0"),
                data.get("yaw_all_precision1"),
                data.get("yaw_all_precision2"),
                data.get("yaw_all_precision3"),
                data.get("yaw_all_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

    # 模式三
    def mode3(self, datas, wb):
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )
        center_alignment = Alignment(horizontal="center", vertical="center")
        fill = PatternFill(
            start_color="BDD7EE", end_color="BDD7EE", fill_type="solid"
        )  # 这里是绿色背景
        sheet = wb.create_sheet(title="差分龄期与精度统计(模式三)")
        srow = 1
        col = 1

        # 表1>>>表头
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
            "固定率(%)",
            "浮点率(%)",
            "伪距率(%)",
            "单点率(%)",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        c = sheet.cell(srow, col, "差分龄期(%)")
        c.fill = fill
        c.alignment = center_alignment
        c.border = thin_border
        c.font = equal_spacing_font
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 3
        )
        c.fill = fill
        c.alignment = center_alignment
        c.border = thin_border
        srow += 1

        headers = ["1s", "<=2s", ">10s", "Max(s)"]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 切换到数据行
        srow += 1
        tr = srow

        # 表1>>>数据
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )
            self.result_date = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).date()
            self.result_start_time = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()
            self.result_end_time = datetime.datetime.strptime(
                data.get("end_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()

            # 获取各个表格的值
            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("fix_rate"),
                data.get("float_rate"),
                data.get("pseudodistance_rate"),
                data.get("single_rate"),
                data.get("diffage=1"),
                data.get("diffage<=2"),
                data.get("diffage>10"),
                data.get("max"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表2>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表2>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("hfix_precision0"),
                data.get("hfix_precision1"),
                data.get("hfix_precision2"),
                data.get("hfix_precision3"),
                data.get("hfix_precision_rms"),
                data.get("hall_precision0"),
                data.get("hall_precision1"),
                data.get("hall_precision2"),
                data.get("hall_precision3"),
                data.get("hall_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表3>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表3>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("vfix_precision0"),
                data.get("vfix_precision1"),
                data.get("vfix_precision2"),
                data.get("vfix_precision3"),
                data.get("vfix_precision_rms"),
                data.get("vall_precision0"),
                data.get("vall_precision1"),
                data.get("vall_precision2"),
                data.get("vall_precision3"),
                data.get("vall_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表4>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "速度固定解精度(m/s)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "速度所有解精度(m/s)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表4>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("spd_fix_precision0"),
                data.get("spd_fix_precision1"),
                data.get("spd_fix_precision2"),
                data.get("spd_fix_precision3"),
                data.get("spd_fix_precision_rms"),
                data.get("spd_all_precision0"),
                data.get("spd_all_precision1"),
                data.get("spd_all_precision2"),
                data.get("spd_all_precision3"),
                data.get("spd_all_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表5>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "航向固定解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "航向所有解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表5>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("yaw_fix_precision0"),
                data.get("yaw_fix_precision1"),
                data.get("yaw_fix_precision2"),
                data.get("yaw_fix_precision3"),
                data.get("yaw_fix_precision_rms"),
                data.get("yaw_all_precision0"),
                data.get("yaw_all_precision1"),
                data.get("yaw_all_precision2"),
                data.get("yaw_all_precision3"),
                data.get("yaw_all_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表6>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "横向固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "横向所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1
        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表6>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("nshfix_precision0"),
                data.get("nshfix_precision1"),
                data.get("nshfix_precision2"),
                data.get("nshfix_precision3"),
                data.get("nshfix_precision_rms"),
                data.get("nshall_precision0"),
                data.get("nshall_precision1"),
                data.get("nshall_precision2"),
                data.get("nshall_precision3"),
                data.get("nshall_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表7>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "纵向固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "纵向所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font

        col -= 5
        srow += 1
        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表7>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("wehfix_precision0"),
                data.get("wehfix_precision1"),
                data.get("wehfix_precision2"),
                data.get("wehfix_precision3"),
                data.get("wehfix_precision_rms"),
                data.get("wehall_precision0"),
                data.get("wehall_precision1"),
                data.get("wehall_precision2"),
                data.get("wehall_precision3"),
                data.get("wehall_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

    # 模式四
    def mode4(self, datas, wb):
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )
        center_alignment = Alignment(horizontal="center", vertical="center")
        fill = PatternFill(
            start_color="BDD7EE", end_color="BDD7EE", fill_type="solid"
        )  # 这里是绿色背景
        sheet = wb.create_sheet(title="差分龄期与精度统计(模式四)")

        # 表1>>>表头
        srow = 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
            "固定率(%)",
            "浮点率(%)",
            "伪距率(%)",
            "单点率(%)",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        c = sheet.cell(srow, col, "差分龄期(%)")
        c.fill = fill
        c.alignment = center_alignment
        c.border = thin_border
        c.font = equal_spacing_font
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 3
        )
        c.fill = fill
        c.alignment = center_alignment
        c.border = thin_border
        srow += 1

        headers = ["1s", "<=2s", ">10s", "Max(s)"]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1
        # 切换到数据行
        srow += 1
        tr = srow

        # 表1>>>数据
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )
            self.result_date = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).date()
            self.result_start_time = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()
            self.result_end_time = datetime.datetime.strptime(
                data.get("end_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()

            # 获取各个表格的值
            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("fix_rate"),
                data.get("float_rate"),
                data.get("pseudodistance_rate"),
                data.get("single_rate"),
                data.get("diffage=1"),
                data.get("diffage<=2"),
                data.get("diffage>10"),
                data.get("max"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表2>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "水平失锁精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        col -= 15
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表2>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("hfix_precision0"),
                data.get("hfix_precision1"),
                data.get("hfix_precision2"),
                data.get("hfix_precision3"),
                data.get("hfix_precision_rms"),
                data.get("hall_precision0"),
                data.get("hall_precision1"),
                data.get("hall_precision2"),
                data.get("hall_precision3"),
                data.get("hall_precision_rms"),
                data.get("hlock_precision0"),
                data.get("hlock_precision1"),
                data.get("hlock_precision2"),
                data.get("hlock_precision3"),
                data.get("hlock_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表3>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "高程失锁精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        col -= 15
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表3>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("vfix_precision0"),
                data.get("vfix_precision1"),
                data.get("vfix_precision2"),
                data.get("vfix_precision3"),
                data.get("vfix_precision_rms"),
                data.get("vall_precision0"),
                data.get("vall_precision1"),
                data.get("vall_precision2"),
                data.get("vall_precision3"),
                data.get("vall_precision_rms"),
                data.get("vlock_precision0"),
                data.get("vlock_precision1"),
                data.get("vlock_precision2"),
                data.get("vlock_precision3"),
                data.get("vlock_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表4>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "速度固定解精度(m/s)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "速度所有解精度(m/s)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "速度失锁精度(m/s)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        col -= 15
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表4>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("spd_fix_precision0"),
                data.get("spd_fix_precision1"),
                data.get("spd_fix_precision2"),
                data.get("spd_fix_precision3"),
                data.get("spd_fix_precision_rms"),
                data.get("spd_all_precision0"),
                data.get("spd_all_precision1"),
                data.get("spd_all_precision2"),
                data.get("spd_all_precision3"),
                data.get("spd_all_precision_rms"),
                data.get("spd_lock_precision0"),
                data.get("spd_lock_precision1"),
                data.get("spd_lock_precision2"),
                data.get("spd_lock_precision3"),
                data.get("spd_lock_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表5>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "航向固定解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "航向所有解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "航向失锁精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        col -= 15
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表5>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("yaw_fix_precision0"),
                data.get("yaw_fix_precision1"),
                data.get("yaw_fix_precision2"),
                data.get("yaw_fix_precision3"),
                data.get("yaw_fix_precision_rms"),
                data.get("yaw_all_precision0"),
                data.get("yaw_all_precision1"),
                data.get("yaw_all_precision2"),
                data.get("yaw_all_precision3"),
                data.get("yaw_all_precision_rms"),
                data.get("yaw_lock_precision0"),
                data.get("yaw_lock_precision1"),
                data.get("yaw_lock_precision2"),
                data.get("yaw_lock_precision3"),
                data.get("yaw_lock_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表6>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "横向固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "横向所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "横向失锁精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        col -= 15
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表6>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("nshfix_precision0"),
                data.get("nshfix_precision1"),
                data.get("nshfix_precision2"),
                data.get("nshfix_precision3"),
                data.get("nshfix_precision_rms"),
                data.get("nshall_precision0"),
                data.get("nshall_precision1"),
                data.get("nshall_precision2"),
                data.get("nshall_precision3"),
                data.get("nshall_precision_rms"),
                data.get("nshlock_precision0"),
                data.get("nshlock_precision1"),
                data.get("nshlock_precision2"),
                data.get("nshlock_precision3"),
                data.get("nshlock_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表7>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "纵向固定解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "纵向所有解精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "纵向失锁精度(m)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        col -= 15
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表7>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("wehfix_precision0"),
                data.get("wehfix_precision1"),
                data.get("wehfix_precision2"),
                data.get("wehfix_precision3"),
                data.get("wehfix_precision_rms"),
                data.get("wehall_precision0"),
                data.get("wehall_precision1"),
                data.get("wehall_precision2"),
                data.get("wehall_precision3"),
                data.get("wehall_precision_rms"),
                data.get("wehlock_precision0"),
                data.get("wehlock_precision1"),
                data.get("wehlock_precision2"),
                data.get("wehlock_precision3"),
                data.get("wehlock_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表8>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "俯仰角固定解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "俯仰角所有解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "俯仰角失锁精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        col -= 15
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表8>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("pitch_fix_precision0"),
                data.get("pitch_fix_precision1"),
                data.get("pitch_fix_precision2"),
                data.get("pitch_fix_precision3"),
                data.get("pitch_fix_precision_rms"),
                data.get("pitch_all_precision0"),
                data.get("pitch_all_precision1"),
                data.get("pitch_all_precision2"),
                data.get("pitch_all_precision3"),
                data.get("pitch_all_precision_rms"),
                data.get("pitch_lock_precision0"),
                data.get("pitch_lock_precision1"),
                data.get("pitch_lock_precision2"),
                data.get("pitch_lock_precision3"),
                data.get("pitch_lock_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

        # 表9>>>表头
        srow += 1
        col = 1
        headers = [
            "路线",
            "日期",
            "开始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            sheet.merge_cells(
                start_row=srow, start_column=col, end_row=srow + 1, end_column=col
            )
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 先设置边框，再合并单元格
        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "横滚角固定解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "横滚角所有解精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5

        for row in range(srow, srow + 1):
            for col_index in range(col, col + 4):
                sheet.cell(row, col_index).border = thin_border
        c = sheet.cell(srow, col, "横滚角失锁精度(°)")
        sheet.merge_cells(
            start_row=srow, start_column=col, end_row=srow, end_column=col + 4
        )
        c.fill = fill
        c.alignment = center_alignment
        c.font = equal_spacing_font
        col += 5
        col -= 15
        srow += 1

        headers = [
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
            "50%",
            "1δ(68%)",
            "2δ(95%)",
            "3δ(99%)",
            "RMS",
        ]
        for header in headers:
            c = sheet.cell(srow, col, header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            col += 1

        # 表9>>>数据
        srow += 1
        tr = srow
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
                data.get("roll_fix_precision0"),
                data.get("roll_fix_precision1"),
                data.get("roll_fix_precision2"),
                data.get("roll_fix_precision3"),
                data.get("roll_fix_precision_rms"),
                data.get("roll_all_precision0"),
                data.get("roll_all_precision1"),
                data.get("roll_all_precision2"),
                data.get("roll_all_precision3"),
                data.get("roll_all_precision_rms"),
                data.get("roll_lock_precision0"),
                data.get("roll_lock_precision1"),
                data.get("roll_lock_precision2"),
                data.get("roll_lock_precision3"),
                data.get("roll_lock_precision_rms"),
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                    c.fill = xfill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font
            srow += 1
        for xi in range(1, 5):
            try:
                sheet.merge_cells(
                    start_row=tr, start_column=xi, end_row=srow - 1, end_column=xi
                )
            except:
                pass

    def float_precision_mode(self, datas, wb):
        """
        浮点精度模式 - 专门统计浮点解精度（11个表格）
        表1: 基本信息和浮点率
        表2: 水平浮点解精度
        表3: 高程浮点解精度  
        表4: 速度浮点解精度
        表5: 航向浮点解精度
        表6: 横向浮点解精度
        表7: 纵向浮点解精度
        表8: 俯仰浮点解精度
        表9: 横滚浮点解精度
        表10: 水平相同历元浮点解精度
        表11: 高程相同历元浮点解精度
        @param datas:
        @param wb:
        @return:
        """
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )
        center_alignment = Alignment(horizontal="center", vertical="center")
        fill = PatternFill(
            start_color="BDD7EE", end_color="BDD7EE", fill_type="solid"
        )  # 蓝色背景，与模式四保持一致
        sheet = wb.create_sheet(title="浮点解精度统计")

        # 通用的表头创建函数
        def create_table_header(start_row, title, precision_columns=5):
            """创建表格头部"""
            col = 1
            headers = [
                "路线",
                "日期", 
                "开始时间(UTC)",
                "结束时间(UTC)",
                "服务",
                "测试设备",
                "挂载点",
            ]
            for header in headers:
                c = sheet.cell(start_row, col, header)
                c.fill = fill
                c.alignment = center_alignment
                c.border = thin_border
                c.font = equal_spacing_font
                sheet.merge_cells(
                    start_row=start_row, start_column=col, end_row=start_row + 1, end_column=col
                )
                col += 1

            # 如果有精度列，创建合并的标题
            if precision_columns > 0:
                # 先设置边框，再合并单元格
                for row in range(start_row, start_row + 1):
                    for col_index in range(col, col + precision_columns):
                        sheet.cell(row, col_index).border = thin_border
                c = sheet.cell(start_row, col, title)
                sheet.merge_cells(
                    start_row=start_row, start_column=col, end_row=start_row, end_column=col + precision_columns - 1
                )
                c.fill = fill
                c.alignment = center_alignment
                c.font = equal_spacing_font

                # 第二行子标题
                col = 8  # 重置列位置到第8列
                start_row += 1
                if precision_columns == 5:  # 标准精度列
                    precision_headers = ["50%", "1δ(68%)", "2δ(95%)", "3δ(99%)", "RMS"]
                elif precision_columns == 6:  # 包含历元数的精度列
                    precision_headers = ["历元数", "50%", "1δ(68%)", "2δ(95%)", "3δ(99%)", "RMS"]
                elif precision_columns == 2:  # 错误率列
                    precision_headers = ["水平错误率", "高程错误率"]
                elif precision_columns == 1:  # 单个值
                    precision_headers = [title.split("(")[0]]  # 去掉单位部分
                
                for header in precision_headers:
                    c = sheet.cell(start_row, col, header)
                    c.fill = fill
                    c.alignment = center_alignment
                    c.border = thin_border
                    c.font = equal_spacing_font
                    col += 1
            
            return start_row + 1

        # 通用的数据填充函数
        def fill_table_data(start_row, data_fields):
            """填充表格数据"""
            tr = start_row
            for colori, return_results in enumerate(datas):
                fname, data, df_list = return_results.values()
                fileds = spl1.match(os.path.split(fname)[-1])
                if fileds is None:
                    enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                    enri = (
                        enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                    )
                    device_match = re.search(
                        device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                    )
                    device = device_match.group()[1:-1] if device_match else ""
                    mountp_match = re.search(
                        mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                    )
                    mountp = (
                        mountp_match.group(1) + mountp_match.group(2)
                        if mountp_match
                        else ""
                    )
                else:
                    dic = fileds.groupdict()
                    enri = dic.get("enri", "")
                    mountp = dic.get("mountp", "")
                    device = dic.get("device", "")

                # 查找关键字并设置 xfill
                xfill = next(
                    (color_mapping[key] for key in color_mapping if key in enri), colors[4]
                )
                
                # 设置时间信息
                self.result_date = datetime.datetime.strptime(
                    data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
                ).date()
                self.result_start_time = datetime.datetime.strptime(
                    data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
                ).time()
                self.result_end_time = datetime.datetime.strptime(
                    data.get("end_time"), "%Y-%m-%d %H:%M:%S.%f"
                ).time()

                # 构建数据行
                headers = [
                    data.get("route"),
                    self.result_date,
                    self.result_start_time,
                    self.result_end_time,
                    enri,
                    device,
                    mountp,
                ]
                
                # 添加数据字段
                for field in data_fields:
                    headers.append(data.get(field))
                
                for index in range(len(headers)):
                    c = sheet.cell(start_row, index + 1, headers[index])
                    if index >= 4:  # 从第5列开始设置颜色，前四列保持无色
                        c.fill = xfill
                    c.alignment = center_alignment
                    c.border = thin_border
                    c.font = spacing_font
                    
                    # 如果是错误率列且值大于10%，使用红色字体
                    if index >= 7 and headers[index] != "-":
                        try:
                            if float(headers[index]) > 10:
                                c.font = red_spacing_font
                        except:
                            pass
                start_row += 1
            
            # 合并单元格
            for xi in range(1, 5):
                try:
                    sheet.merge_cells(
                        start_row=tr, start_column=xi, end_row=start_row - 1, end_column=xi
                    )
                except:
                    pass
            
            return start_row

        # 创建11个表格
        srow = 1
        
        # 表1: 基本信息和浮点率
        srow = create_table_header(srow, "浮点率(%)", 1)
        srow = fill_table_data(srow, ["float_rate"])
        
        # 表2: 水平浮点解精度  
        srow += 1
        srow = create_table_header(srow, "水平浮点解精度(m)", 5)
        srow = fill_table_data(srow, ["same_hfloat_precision0", "same_hfloat_precision1", "same_hfloat_precision2", "same_hfloat_precision3", "same_hfloat_precision_rms"])
        
        # 表3: 高程浮点解精度
        srow += 1
        srow = create_table_header(srow, "高程浮点解精度(m)", 5)
        srow = fill_table_data(srow, ["same_vfloat_precision0", "same_vfloat_precision1", "same_vfloat_precision2", "same_vfloat_precision3", "same_vfloat_precision_rms"])
        
        # 表4: 速度浮点解精度
        srow += 1
        srow = create_table_header(srow, "速度浮点解精度(m/s)", 5)
        srow = fill_table_data(srow, ["speed_float_precision0", "speed_float_precision1", "speed_float_precision2", "speed_float_precision3", "speed_float_precision_rms"])
        
        # 表5: 航向浮点解精度
        srow += 1
        srow = create_table_header(srow, "航向浮点解精度(°)", 5)
        srow = fill_table_data(srow, ["heading_float_precision0", "heading_float_precision1", "heading_float_precision2", "heading_float_precision3", "heading_float_precision_rms"])
        
        # 表6: 横向浮点解精度
        srow += 1
        srow = create_table_header(srow, "横向浮点解精度(m)", 5)
        srow = fill_table_data(srow, ["lateral_float_precision0", "lateral_float_precision1", "lateral_float_precision2", "lateral_float_precision3", "lateral_float_precision_rms"])
        
        # 表7: 纵向浮点解精度
        srow += 1
        srow = create_table_header(srow, "纵向浮点解精度(m)", 5)
        srow = fill_table_data(srow, ["longitudinal_float_precision0", "longitudinal_float_precision1", "longitudinal_float_precision2", "longitudinal_float_precision3", "longitudinal_float_precision_rms"])
        
        # 表8: 俯仰浮点解精度
        srow += 1
        srow = create_table_header(srow, "俯仰浮点解精度(°)", 5)
        srow = fill_table_data(srow, ["pitch_float_precision0", "pitch_float_precision1", "pitch_float_precision2", "pitch_float_precision3", "pitch_float_precision_rms"])
        
        # 表9: 横滚浮点解精度
        srow += 1
        srow = create_table_header(srow, "横滚浮点解精度(°)", 5)
        srow = fill_table_data(srow, ["roll_float_precision0", "roll_float_precision1", "roll_float_precision2", "roll_float_precision3", "roll_float_precision_rms"])
        
        # 表10: 水平相同历元浮点解精度
        srow += 1
        srow = create_table_header(srow, "水平相同历元浮点解精度(m)", 6)
        srow = fill_table_data(srow, ["float_same_time_col_numbers", "same_hfloat_precision0", "same_hfloat_precision1", "same_hfloat_precision2", "same_hfloat_precision3", "same_hfloat_precision_rms"])
        
        # 表11: 高程相同历元浮点解精度
        srow += 1
        srow = create_table_header(srow, "高程相同历元浮点解精度(m)", 6)
        srow = fill_table_data(srow, ["float_same_time_col_numbers", "same_vfloat_precision0", "same_vfloat_precision1", "same_vfloat_precision2", "same_vfloat_precision3", "same_vfloat_precision_rms"])

    def extract_service_name(self, source):
        """提取服务商名称"""
        match = re.search(enri_pattern, source)
        return match.group(1) if match else "-"

    def extract_device_name(self, source):
        """提取设备名称"""
        match = re.search(device_pattern, source)
        return match.group(1) if match else "-"

    def extract_mount_point(self, source):
        """提取挂载点"""
        match = re.search(mountp_pattern, source)
        return match.group(1) if match else "-"

    def dr_lock_to(self, datas, wb):
        """
        @:这个是失锁统计表格
        """
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )
        center_alignment = Alignment(horizontal="center", vertical="center")
        fill = PatternFill(
            start_color="BDD7EE", end_color="BDD7EE", fill_type="solid"
        )  # 这里是绿色背景
        sheet = wb.create_sheet(title="DR失锁精度统计")
        srow = 1
        col = 1
        header_cells = [
            "路线",
            "日期",
            "起始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
            "失锁区间",
            "失锁时长(s)",
            "水平失锁距离(m)",
            "水平失锁误差Max(m)",
            "水平误差百分比(%)",
            "水平失锁误差RMS(m)",
            "水平速度误差Max(m/s)",
            "水平速度误差RMS(m/s)",
        ]
        for header in header_cells:
            c = sheet.cell(row=srow, column=col, value=header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font  # 设置字体为加粗等线
            col += 1
        srow += 1

        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )
            self.result_date = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).date()
            self.result_start_time = datetime.datetime.strptime(
                data.get("start_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()
            self.result_end_time = datetime.datetime.strptime(
                data.get("end_time"), "%Y-%m-%d %H:%M:%S.%f"
            ).time()

            # 填写数据
            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font

            tr = srow
            if data.get("realse_data"):
                for rn in data.get("realse_data", []):
                    headers = [
                        f'第{rn.get("flag")}个失锁区间',
                        rn.get("time"),
                        rn.get("hoz_dis"),
                        rn.get("hoz_err"),
                        rn.get("hor_per"),
                        rn.get("hor_err_rms"),
                        rn.get("spd_err"),
                        rn.get("spd_rms"),
                    ]
                    for index in range(len(headers)):
                        c = sheet.cell(srow, index + 8, headers[index])
                        c.fill = xfill
                        c.alignment = center_alignment
                        c.border = thin_border
                        c.font = spacing_font
                    srow += 1

                for xi in range(1, 8):
                    try:
                        sheet.merge_cells(
                            start_row=tr,
                            start_column=xi,
                            end_row=srow - 1,
                            end_column=xi,
                        )
                    except:
                        pass
            else:
                headers = [
                    "该设备在统计的时间段内无失锁数据！",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                ]
                # 合并列并填充数据
                sheet.merge_cells(
                    start_row=srow,
                    start_column=8,
                    end_row=srow,
                    end_column=8 + len(headers) - 1,
                )

                # 获取合并后的单元格
                merged_cell = sheet.cell(row=srow, column=8, value=headers[0])
                merged_cell.fill = xfill
                merged_cell.alignment = Alignment(horizontal="left")
                merged_cell.font = red_spacing_font

                # 为合并区域的每个单元格设置边框
                for col in range(8, 8 + len(headers)):
                    cell = sheet.cell(row=srow, column=col)
                    cell.border = thin_border

                srow += 1

        # 第二个表----表头
        col = 1
        header_cells = [
            "路线",
            "日期",
            "起始时间(UTC)",
            "结束时间(UTC)",
            "服务",
            "测试设备",
            "挂载点",
            "失锁区间",
            "失锁时长(s)",
            "航向误差Max(°)",
            "航向误差RMS(°)",
            "横滚角误差Max(°)",
            "横滚角误差RMS(°)",
            "俯仰角误差Max(°)",
            "俯仰角误差RMS(°)",
        ]
        for header in header_cells:
            c = sheet.cell(row=srow, column=col, value=header)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font  # 设置字体为等线加粗
            col += 1
        srow += 1

        # 数据
        for colori, return_results in enumerate(datas):
            fname, data, df_list = return_results.values()
            fileds = spl1.match(os.path.split(fname)[-1])
            if fileds is None:
                enri_match = re.search(enri_pattern, os.path.split(fname)[-1])
                enri = (
                    enri_match.group()[1:-1] if enri_match else os.path.split(fname)[-1]
                )
                device_match = re.search(
                    device_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                device = device_match.group()[1:-1] if device_match else ""
                mountp_match = re.search(
                    mountp_pattern, os.path.split(fname)[-1], re.IGNORECASE
                )
                mountp = (
                    mountp_match.group(1) + mountp_match.group(2)
                    if mountp_match
                    else ""
                )
            else:
                dic = fileds.groupdict()
                enri = dic.get("enri", "")
                mountp = dic.get("mountp", "")
                device = dic.get("device", "")

            # 查找关键字并设置 xfill
            xfill = next(
                (color_mapping[key] for key in color_mapping if key in enri), colors[4]
            )

            # 填写数据
            headers = [
                data.get("route"),
                self.result_date,
                self.result_start_time,
                self.result_end_time,
                enri,
                device,
                mountp,
            ]
            for index in range(len(headers)):
                c = sheet.cell(srow, index + 1, headers[index])
                c.alignment = center_alignment
                c.border = thin_border
                c.font = spacing_font

            tr = srow
            if data.get("realse_data"):
                for rn in data.get("realse_data"):
                    headers = [
                        f'第{rn.get("flag")}个失锁区间',
                        rn.get("time"),
                        rn.get("yaw_err"),
                        rn.get("yaw_rms"),
                        rn.get("roll_err"),
                        rn.get("roll_rms"),
                        rn.get("pitch_err"),
                        rn.get("pitch_rms"),
                    ]
                    for index in range(len(headers)):
                        c = sheet.cell(srow, index + 8, headers[index])
                        c.fill = xfill
                        c.alignment = center_alignment
                        c.border = thin_border
                        c.font = spacing_font
                    srow += 1

                for xi in range(1, 8):
                    try:
                        sheet.merge_cells(
                            start_row=tr,
                            start_column=xi,
                            end_row=srow - 1,
                            end_column=xi,
                        )
                    except:
                        pass
            else:
                headers = [
                    "该设备在统计的时间段内无失锁数据！",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                ]
                # 合并列并填充数据
                sheet.merge_cells(
                    start_row=srow,
                    start_column=8,
                    end_row=srow,
                    end_column=8 + len(headers) - 1,
                )

                # 获取合并后的单元格
                merged_cell = sheet.cell(row=srow, column=8, value=headers[0])
                merged_cell.fill = xfill
                merged_cell.alignment = Alignment(horizontal="left")
                merged_cell.font = red_spacing_font

                # 为合并区域的每个单元格设置边框
                for col in range(8, 8 + len(headers)):
                    cell = sheet.cell(row=srow, column=col)
                    cell.border = thin_border

                srow += 1

    def computation(self):
        """
        计算出每个文件所需要计算出的数据
        :return:
        """
        with Pool(os.cpu_count() // 2) as pool:
            fs = pool.map(self.__class__.computation_process, self.dests)

        # 画图
        print("开始画图！")
        if 5 in self.config.get("report_mode"):
            # 初始化新的误差列表
            all_err_list = []

            # 遍历结果元组
            for result_dict in fs:
                err_df_list = result_dict["df_list"]
                all_err_list.append(err_df_list)

            grouped_dfs = defaultdict(list)
            for err_df_list in all_err_list:
                for df in err_df_list:
                    last_col_name = df.columns[-1].split("-")[-1]
                    grouped_dfs[last_col_name].append(df)

            # 初始化一个默认字典，用于存储每种误差的图形
            grouped_figs = defaultdict(lambda: go.Figure())  # 初始化为 go.Figure 对象
            print("开始提取数据表列名！")
            # 从数据表字典里面获取数据名称和数据表
            for err_name, df_list in grouped_dfs.items():
                for index, joined_df in enumerate(df_list):
                    if "水平" in err_name or "高程" in err_name:
                        units = 1
                    elif "速度" in err_name:
                        units = 2
                    elif "航向" in err_name or "俯仰" in err_name or "横滚" in err_name:
                        units = 3
                    else:
                        units = 4

                    print("开始画单个数据图像......")
                    # 添加图形到 grouped_figs
                    fig = AnalysisReport.plot_scatter(
                        joined_df,
                        "时间",
                        err_name,
                        units,
                        "dt",
                        joined_df.columns[1:],
                        index,
                    )
                    grouped_figs[err_name].add_traces(fig.data)  # 添加所有 trace
                    grouped_figs[err_name].update_layout(fig.layout)  # 更新布局

            # 保存每种误差的图形到单独的 HTML 文件
            print("开始组合多个数据图像！")
            for err_name, fig in grouped_figs.items():
                with open(
                    os.path.join(
                        os.path.split(self.config["realfile"])[0], f"{err_name}.html"
                    ),
                    "w",
                ) as f:
                    f.write(fig.to_html(full_html=False, include_plotlyjs="cdn"))

        print("计算完成！！！")
        return fs

    @staticmethod
    def plot_scatter(df, x_name, y_name, unit, time_col, error_col, color_index):
        """
        根据时间和误差生成散点图。
        参数:
        df -- Polars DataFrame,包含时间和误差列
        time_col -- 时间列的名称
        error_col -- 误差列的名称
        """
        # 选择颜色
        plotly_colors = (
            px.colors.qualitative.Plotly
            + px.colors.qualitative.Set1
            + px.colors.qualitative.Set2
            + px.colors.qualitative.Set3
            + px.colors.qualitative.Pastel1
            + px.colors.qualitative.Pastel2
        )
        line_color = plotly_colors[color_index % len(plotly_colors)]

        # 获取行数
        rows = df.shape[0]
        if rows <= 100000:
            df = df
        elif 100000 < rows <= 200000:
            df = df[::2]
        elif 200000 < rows <= 300000:
            df = df[::3]
        elif 300000 < rows <= 400000:
            df = df[::4]
        elif 400000 < rows <= 500000:
            df = df[::5]
        else:
            df = df[::10]

        # 设置画图的种类
        title = f"{x_name}-{y_name}"
        if y_name == "定位状态":
            fig = px.scatter(
                df,
                x=time_col,
                y=error_col,
                color_discrete_sequence=[line_color],
                title=title,
                render_mode="webgl",
            )
        else:
            fig = px.line(
                df,
                x=time_col,
                y=error_col,
                color_discrete_sequence=[line_color],
                title=title,
                render_mode="webgl",
            )

        if y_name == "定位状态":
            fig.update_traces(marker=dict(size=6, symbol="circle"))
        else:
            fig.update_traces(line=dict(width=1), marker=dict(size=1, symbol="circle"))

        # 单位设置
        units = {1: "(m)", 2: "(m/s)", 3: "(°)", 4: ""}.get(unit, "")

        # 设置图表内的格式
        fig.update_layout(
            xaxis=dict(
                showline=True, linewidth=2, linecolor="black", mirror=True
            ),  # 封闭X轴
            yaxis=dict(
                showline=True, linewidth=2, linecolor="black", mirror=True
            ),  # 封闭Y轴
            xaxis_title=f"{x_name}(s)",
            yaxis_title=f"{y_name}{units}",
            xaxis_rangeslider_visible=True,
            plot_bgcolor="white",  # 图表区域背景色
            paper_bgcolor="white",  # 整个图表背景色
            title_font=dict(size=20, color="black"),  # 标题字体样式
        )

        # 更新网格线样式，只显示横向网格线
        fig.update_xaxes(
            showgrid=False,  # 关闭纵向网格线
            title_font=dict(size=14, color="black"),  # X 轴标题样式
            showline=True,
            linewidth=2,
            linecolor="black",  # 轴线条为黑色
            rangeslider=dict(
                visible=True,  # 启用时间拉条
                bgcolor="lightgray",  # 将时间拉条背景色设置为灰色
                thickness=0.05,
            ),
        )

        if y_name == "定位状态":
            fig.update_yaxes(
                showgrid=True,  # 显示网格线
                gridwidth=0.01,  # 网格线宽度
                gridcolor="rgba(128, 128, 128, 0.5)",  # 网格线颜色
                title_font=dict(size=14, color="black"),  # Y 轴标题样式
                showline=True,
                linewidth=2,
                linecolor="black",  # 轴线条为黑色
                tickmode="array",
                tickvals=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9],  # 设置 Y 轴刻度值
                range=[0, 9],
            )
        else:
            fig.update_yaxes(
                showgrid=True,  # 显示网格线
                gridwidth=0.01,  # 网格线宽度
                zeroline=True,  # 显示0刻度的横线
                zerolinewidth=1,  # 设置0刻度横线的宽度
                zerolinecolor="black",  # 设置0刻度横线的颜色
                gridcolor="rgba(128, 128, 128, 0.5)",  # 网格线颜色
                title_font=dict(size=14, color="black"),  # Y 轴标题样式
                showline=True,
                linewidth=2,
                linecolor="black",  # 轴线条为黑色
            )
        return fig  # 返回生成的图形

    @staticmethod
    def convert_gpstime(gpstime_str, date):
        """
        gps时间转utc时间
        @param gpstime_str: gps时间字符串
        @param date: 日期
        @return:
        """
        date_str = date.strftime("%Y-%m-%d")
        gpstime = float(gpstime_str)
        s = datetime.timedelta(seconds=gpstime - 18)
        m = (
            s.seconds // 3600,
            s.seconds % 3600 // 60,
            s.seconds % 60,
            s.microseconds // 1000,
        )
        dt_obj = f"{date_str} {m[0]:02}{m[1]:02}{m[2]:02}.{m[3]:03}"
        dt_obj = datetime.datetime.strptime(dt_obj, "%Y-%m-%d %H%M%S.%f")
        return dt_obj

    @staticmethod
    def errorhandler(e):
        print(f"Error: GGA格式不正确:{e}")

    @staticmethod
    def process_data(args):
        """
        处理文件内的数据，生成数据表
        """
        content, left_time = args
        gga_df = None
        rmc_df = None
        dr_df = None
        gga_list = []
        rmc_list = []

        # 先匹配RT的特殊GGA
        rtmatches = re.compile(
            rb"\$RTGGA,[\w,.-]*?\*\w+|\$RTRMC,[\w,.-]*?\*\w+"
        ).findall(content)

        # 如果特殊的RTGGA存在，则继续提取和替换
        if rtmatches:
            # print('已匹配到特殊格式GGA')
            gga_rmc_match = b"\r\n".join(rtmatches) + b"\r\n"
        else:
            # 匹配正常的GGA和RMC
            # print('未匹配到特殊格式GGA')
            gga_rmc_match = (
                b"\r\n".join(
                    re.compile(
                        rb"\$?\w{2}GGA,[\w,.-]*?\*\w+|\$?\w{2}RMC,[\w,.-]*?\*\w+"
                    ).findall(content)
                )
                + b"\r\n"
            )

        dratt_match = re.compile(rb"\$DRATT[^\r\n]*").findall(content)
        gga_rmc_match_io = BytesIO(gga_rmc_match)
        nmr = NMEAReader(
            gga_rmc_match_io,
            validate=2,
            nmeaonly=False,
            quitonerror=1,
            errorhandler=AnalysisReport.errorhandler,
        )
        for raw, msg in nmr:
            try:
                if (
                    msg is None
                    or (not hasattr(msg, "time"))
                    or (not isinstance(msg.time, datetime.time))
                ):
                    continue
                if msg.msgID == "GGA":
                    if msg.lat != "" and msg.lon != "" and msg.quality != "":
                        ggatime = msg.time
                        lat = msg.lat
                        lon = msg.lon
                        alt = (float(msg.alt) if msg.alt not in [None, ""] else 0) + (
                            float(msg.sep) if msg.sep not in [None, ""] else 0
                        )
                        quality = msg.quality
                        diffage = msg.diffAge
                        numSV = msg.numSV
                        gga_list.append(
                            (
                                ggatime,
                                str(lat),
                                str(lon),
                                str(msg.alt),
                                str(alt),
                                str(quality),
                                str(diffage),
                                str(numSV),
                            )
                        )
                if msg.msgID == "RMC":
                    if isinstance(msg.date, datetime.date) and isinstance(
                        msg.time, datetime.time
                    ):
                        # if msg.date != left_time.date():
                        #     left_time = left_time.replace(year=msg.date.year, month=msg.date.month, day=msg.date.day)
                        rmctime = msg.time
                        if msg.spd is None or msg.spd == "":
                            spd = None
                        else:
                            spd = (msg.spd or 0.0) * 1.852 * 1000 / 3600
                        cog = msg.cog
                        if cog is None or cog == "":
                            ev = None
                            nv = None
                            yaw = None
                        else:
                            ev = (spd or 0.0) * math.sin(math.radians(cog))
                            nv = (spd or 0.0) * math.cos(math.radians(cog))
                            yaw = cog
                        pitch = None
                        roll = None
                        dv = None
                        rmc_list.append(
                            (
                                rmctime,
                                str(spd),
                                str(cog),
                                str(pitch),
                                str(roll),
                                str(yaw),
                                str(ev),
                                str(nv),
                                str(dv),
                            )
                        )
            except Exception:
                print("GGA发现异常", msg)

        if len(gga_list):
            gga_df = pl.DataFrame(
                gga_list,
                schema=[
                    "time",
                    "lat",
                    "lon",
                    "hei",
                    "alt",
                    "quality",
                    "diffage",
                    "numSV",
                ],
                orient="row",
            )
        if len(rmc_list):
            rmc_df = pl.DataFrame(
                rmc_list,
                schema=["time", "spd", "cog", "pitch", "roll", "yaw", "ev", "nv", "dv"],
                orient="row",
            )
        if dratt_match:
            dr_data = b"\n".join(dratt_match)
            dr_df = pl.read_csv(
                dr_data,
                has_header=False,
                new_columns=[
                    "col0",
                    "time",
                    "pitch",
                    "roll",
                    "yaw",
                    "ev",
                    "nv",
                    "dv",
                    "col8",
                ],
                dtypes={"time": pl.Utf8},
                ignore_errors=True,
            ).drop("col0", "col8")
            dr_df = dr_df.filter(pl.col("time").cast(float) > 0).with_columns(
                pl.col("time")
                .str.strptime(pl.Time, "%H%M%S%.f", strict=False)
                .alias("time")
            )

        # 开始补齐数据,合表
        if gga_df is not None and rmc_df is not None and dr_df is not None:
            mix_df = gga_df.join(rmc_df, on="time", how="left")
            mix_df = mix_df.drop("pitch", "roll", "yaw", "ev", "nv", "dv").join(
                dr_df, on="time", how="left"
            )
        elif gga_df is not None and rmc_df is not None and dr_df is None:
            mix_df = gga_df.join(rmc_df, on="time", how="left")
        elif gga_df is not None and rmc_df is None and dr_df is None:
            mix_df = gga_df.with_columns(
                pl.lit(None).alias("spd"),
                pl.lit(None).alias("cog"),
                pl.lit(None).alias("pitch"),
                pl.lit(None).alias("roll"),
                pl.lit(None).alias("yaw"),
                pl.lit(None).alias("ev"),
                pl.lit(None).alias("nv"),
                pl.lit(None).alias("dv"),
            )
        elif gga_df is not None and rmc_df is None and dr_df is not None:
            mix_df = gga_df.join(dr_df, on="time", how="left").with_columns(
                pl.lit(None).alias("spd"), pl.lit(None).alias("cog")
            )
        elif gga_df is None and rmc_df is not None and dr_df is not None:
            mix_df = rmc_df.join(dr_df, on="time", how="left").with_columns(
                pl.lit(None).alias("lat"),
                pl.lit(None).alias("lon"),
                pl.lit(None).alias("hei"),
                pl.lit(None).alias("alt"),
                pl.lit(None).alias("quality"),
                pl.lit(None).alias("diffage"),
                pl.lit(None).alias("numSV"),
            )
        elif gga_df is None and rmc_df is not None and dr_df is None:
            mix_df = rmc_df.with_columns(
                pl.lit(None).alias("lat"),
                pl.lit(None).alias("lon"),
                pl.lit(None).alias("hei"),
                pl.lit(None).alias("alt"),
                pl.lit(None).alias("quality"),
                pl.lit(None).alias("diffage"),
                pl.lit(None).alias("numSV"),
            )
        elif gga_df is None and rmc_df is None and dr_df is not None:
            mix_df = dr_df.with_columns(
                pl.lit(None).alias("lat"),
                pl.lit(None).alias("lon"),
                pl.lit(None).alias("hei"),
                pl.lit(None).alias("alt"),
                pl.lit(None).alias("quality"),
                pl.lit(None).alias("diffage"),
                pl.lit(None).alias("numSV"),
                pl.lit(None).alias("spd"),
                pl.lit(None).alias("cog"),
            )
        else:
            raise Exception("文件内没有NMEA数据，请检查！")

        # 对总表进行处理
        mix_df = mix_df.with_columns(
            (
                left_time.strftime("%Y-%m-%d")
                + " "
                + pl.col("time").map_elements(lambda x: x.strftime("%H:%M:%S.%f"))
            ).alias("dt")
        )
        mix_df = mix_df.with_columns(
            pl.col("dt")
            .map_elements(
                lambda x: datetime.datetime.strptime(str(x), "%Y-%m-%d %H:%M:%S.%f"),
                return_dtype=pl.Datetime,
            )
            .alias("dt"),
            pl.lit(None).alias("gpstime"),
        )
        # 获取3678行代码开始，读取数据时为str(None),非时间类型的列
        non_temporal_columns = ["spd", "cog", "pitch", "roll", "yaw", "ev", "nv", "dv"]
        # 替换数据
        mix_df = mix_df.with_columns(
            [
                pl.when(pl.col(column).cast(pl.Utf8) == "None")
                .then(None)
                .otherwise(pl.col(column))
                .alias(column)
                for column in non_temporal_columns
            ]
        )
        return mix_df

    @staticmethod
    def analyze_nmea_file(args):
        file_path, left_time = args

        def get_file_chunks(file, file_size, counts):
            chunk_size = file_size // counts
            chunks = []
            with mmap.mmap(
                file.fileno(), length=0, access=mmap.ACCESS_READ
            ) as mmapped_file:
                for i in range(counts):
                    start = i * chunk_size
                    end = None if i == counts - 1 else (i + 1) * chunk_size
                    chunks.append((mmapped_file[start:end], left_time))
            return chunks

        with open(file_path, "rb") as file:
            file_size = os.path.getsize(file_path)
            if file_size > 200 * 1024 * 1024:
                counts = min(os.cpu_count() // 2 + 2, 10)  # 限制最大进程数
            elif file_size > 100 * 1024 * 1024:
                counts = max(os.cpu_count() // 2, 2)
            elif file_size > 50 * 1024 * 1024:
                counts = max(os.cpu_count() // 2 - 2, 1)
            elif file_size > 30 * 1024 * 1024:
                counts = 4
            elif file_size > 20 * 1024 * 1024:
                counts = 2
            else:
                counts = 1
            file_chunks = get_file_chunks(file, file_size, counts)
        # 使用进程池并行处理
        with Pool(counts) as pool:
            results = pool.map(AnalysisReport.process_data, file_chunks)
        # 合并结果
        gga_rmc_att_df = pl.concat(results, how="vertical")
        return gga_rmc_att_df

    @staticmethod
    def analyze_float_file(filepath, date):
        with open(filepath, "rb") as file:
            file_content = file.read()
            float_pattern = re.compile(rb"RESULT:([-.0-9 ]+)")
            float_matches = float_pattern.findall(file_content)
            if len(float_matches) > 100:
                float_data = b"\n".join(
                    match.replace(b" ", b",") for match in float_matches
                )
                float_df = pl.read_csv(
                    float_data,
                    has_header=False,
                    new_columns=[
                        "gpstime",
                        "lat",
                        "lon",
                        "alt",
                        "ev",
                        "nv",
                        "dv",
                        "pitch",
                        "roll",
                        "yaw",
                        "alt2",
                        "ggacol12",
                        "diffage",
                        "ggacol14",
                        "ggacol15",
                        "ggacol16",
                        "ggacol17",
                    ],
                )
            else:
                float_pattern = re.compile(
                    rb"\b(\d{1,6}\.\d{1,3}|\d{6}|None)\s{1,4}(\d+\.\d+|None)\s{1,4}(\d+\.\d+|None)\s{1,6}(\d+\.\d+|-\d+\.\d+|0|-\d+|\d+|None)\s{1,6}(\d+\.\d+|-\d+\.\d+|0|-\d+|\d+|None)\s{1,6}(\d+\.\d+|-\d+\.\d+|0|-\d+|\d+|None)\s{1,6}(\d+\.\d+|-\d+\.\d+|0|-\d+|\d+|None)\s{1,6}(\d+\.\d+|-\d+\.\d+|0|-\d+|\d+|None)\s{1,6}(\d+\.\d+|-\d+\.\d+|0|-\d+|\d+|None)\s{1,6}(\d+\.\d+|-\d+\.\d+|0|-\d+|\d+|None)"
                )
                float_matches = float_pattern.findall(file_content)
                if float_matches:
                    float_df = pl.DataFrame(
                        float_matches,
                        schema=[
                            "gpstime",
                            "lat",
                            "lon",
                            "alt",
                            "ev",
                            "nv",
                            "dv",
                            "pitch",
                            "roll",
                            "yaw",
                        ],
                        orient="row",
                    )
                    float_df = float_df.with_columns(
                        [pl.col(col).cast(pl.Utf8) for col in float_df.columns]
                    )
                    float_df = float_df.with_columns(
                        [
                            pl.col(col).replace("None", None).alias(col)
                            for col in float_df.columns
                        ]
                    )
                else:
                    raise ValueError(
                        "没有匹配到浮点格式的GGA数据,请检查你的测试文件内数据格式是否正确！"
                    )
            float_df = float_df.with_columns(
                [
                    pl.col("gpstime")
                    .map_elements(
                        lambda x: AnalysisReport.convert_gpstime(x, date),
                        return_dtype=pl.Datetime,
                    )
                    .alias("dt"),
                    (
                        pl.col("ev").cast(pl.Float64) ** 2
                        + pl.col("nv").cast(pl.Float64) ** 2
                    )
                    .sqrt()
                    .alias("spd"),
                ]
            )
            float_df = float_df.select(
                [
                    "dt",
                    "gpstime",
                    "lat",
                    "lon",
                    "alt",
                    "ev",
                    "nv",
                    "dv",
                    "pitch",
                    "roll",
                    "yaw",
                    "spd",
                ]
            )
            float_df = float_df.with_columns(
                [
                    pl.lit(None).alias("hei"),
                    pl.lit(None).alias("quality"),
                    pl.lit(None).alias("numSV"),
                    pl.lit(None).alias("diffage"),
                    pl.lit(None).alias("cog"),
                ]
            )
            return float_df

    @staticmethod
    def analyze_xlx_file(filepath, date):
        xlx_file_name = os.path.splitext(os.path.split(filepath)[-1])[0]
        with open(filepath, "rb") as file:
            file_content = file.read()
            if "GNSS" in xlx_file_name.upper():
                float_pattern = re.compile(
                    rb"\b(\d{1,6}\.\d{1,3})\s{1,6}(\d+\.\d+)\s{1,6}(\d+\.\d+)\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))"
                )
                float_matches = float_pattern.findall(file_content)
                if float_matches:
                    float_df = pl.DataFrame(
                        float_matches,
                        schema=[
                            "gpstime",
                            "lon",
                            "lat",
                            "alt",
                            "ev",
                            "nv",
                            "dv",
                            "heading",
                        ],
                    )
                else:
                    raise ValueError(
                        "没有匹配到xlx格式的GGA数据,请检查你的测试文件内数据格式是否正确!"
                    )
                float_df = float_df.with_columns(
                    [
                        pl.col("gpstime")
                        .map_elements(lambda x: AnalysisReport.convert_gpstime(x, date))
                        .alias("dt"),
                        (pl.col("ev") ** 2 + pl.col("nv") ** 2).sqrt().alias("spd"),
                        pl.col("heading").alias("yaw"),
                    ]
                )
                float_df = float_df.select(
                    [
                        "dt",
                        "gpstime",
                        "lon",
                        "lat",
                        "alt",
                        "ev",
                        "nv",
                        "dv",
                        "heading",
                        "spd",
                        "yaw",
                    ]
                )
                float_df = float_df.with_columns(
                    [
                        pl.lit(None).alias("quality"),
                        pl.lit(None).alias("numSV"),
                        pl.lit(None).alias("diffage"),
                        pl.lit(None).alias("pitch"),
                        pl.lit(None).alias("roll"),
                    ]
                )
                float_df = float_df.with_columns(
                    [
                        pl.when(pl.col(column_name).cast(str) == "=na()")
                        .then(None)
                        .otherwise(pl.col(column_name))
                        .alias(column_name)
                        for column_name in float_df.columns
                        if column_name != "dt"
                    ]
                )
                for col_name in float_df.columns:
                    dtype = float_df[col_name].dtype
                    if dtype == pl.Binary:
                        # 先将二进制转换为字符串，然后转换为浮点数
                        float_df = float_df.with_columns(
                            pl.col(col_name).cast(float).alias(col_name)
                        )
                return float_df
            elif "DR" in xlx_file_name.upper():
                float_pattern = re.compile(
                    rb"\b(\d{1,6}\.\d{1,3})\s{1,6}(\d+\.\d+)\s{1,6}(\d+\.\d+)\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))\s{1,6}(\d+\.\d+|-\d+\.\d+|=na\(\))"
                )
                float_matches = float_pattern.findall(file_content)
                if float_matches:
                    float_df = pl.DataFrame(
                        float_matches,
                        schema=[
                            "gpstime",
                            "lon",
                            "lat",
                            "alt",
                            "ev",
                            "nv",
                            "dv",
                            "heading",
                            "roll",
                            "pitch",
                            "yaw",
                        ],
                    )
                else:
                    raise ValueError(
                        "没有匹配到xlx格式的GGA数据,请检查你的测试文件内数据格式是否正确!"
                    )
                float_df = float_df.with_columns(
                    [
                        pl.col("gpstime")
                        .map_elements(lambda x: AnalysisReport.convert_gpstime(x, date))
                        .alias("dt"),
                        (pl.col("ev") ** 2 + pl.col("nv") ** 2).sqrt().alias("spd"),
                    ]
                )
                float_df = float_df.select(
                    [
                        "dt",
                        "gpstime",
                        "lat",
                        "lon",
                        "alt",
                        "ev",
                        "nv",
                        "dv",
                        "heading",
                        "pitch",
                        "roll",
                        "yaw",
                        "spd",
                    ]
                )
                float_df = float_df.with_columns(
                    [
                        pl.lit(None).alias("quality"),
                        pl.lit(None).alias("numSV"),
                        pl.lit(None).alias("diffage"),
                        pl.lit(None).alias("cog"),
                    ]
                )
                float_df = float_df.with_columns(
                    [
                        pl.when(pl.col(column_name).cast(str) == "=na()")
                        .then(None)
                        .otherwise(pl.col(column_name))
                        .alias(column_name)
                        for column_name in float_df.columns
                        if column_name != "dt"
                    ]
                )
                for col_name in float_df.columns:
                    dtype = float_df[col_name].dtype
                    if dtype == pl.Binary:
                        # 先将二进制转换为字符串，然后转换为浮点数
                        float_df = float_df.with_columns(
                            pl.col(col_name).cast(float).alias(col_name)
                        )
                return float_df
            else:
                raise ValueError(
                    '文件名内不包含"GNSS"或"DR"标识字母，无法确定数据的种类！'
                )

    @staticmethod
    def analyze_ei_log_file(filepath, date):
        with open(filepath, "r") as file:
            file_content = file.read()
        try:
            ei_1_pattern = re.compile(
                r"DoRecordIndicatorData,1,([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+)"
            )
            ei_1_matches = ei_1_pattern.findall(file_content)
            ei_1 = pl.DataFrame(
                ei_1_matches,
                schema=[
                    "gpstime_s",
                    "gpstime_ms",
                    "lon",
                    "lat",
                    "alt",
                    "heading",
                    "spd",
                    "dv",
                    "pitch",
                    "fix_quality",
                ],
            )
            ei_1 = ei_1.with_columns(
                pl.concat_str(
                    [pl.col("gpstime_s").cast(str), pl.col("gpstime_ms").cast(str)]
                ).alias("gps_time")
            ).with_columns(
                pl.col("gps_time").str.pad_end(9, "0").str.slice(0, 9).alias("gps_time")
            )
            ei_1 = ei_1.with_columns(
                (pl.col("gps_time").cast(pl.Float64) / 1000).alias("gps_time")
            )
            ei_1 = ei_1.with_columns(
                [
                    pl.col("gps_time")
                    .map_elements(lambda x: AnalysisReport.convert_gpstime(x, date))
                    .alias("dt")
                ]
            )
            ei_1 = ei_1.with_columns(
                pl.when(pl.col("fix_quality").cast(pl.Int64) == 0)
                .then(1)
                .when(pl.col("fix_quality").cast(pl.Int64) == 1)
                .then(2)
                .when(pl.col("fix_quality").cast(pl.Int64) == 2)
                .then(5)
                .when(pl.col("fix_quality").cast(pl.Int64) == 255)
                .then(4)
                .otherwise(pl.col("fix_quality").cast(pl.Int64))
                .cast(pl.Utf8)
                .alias("fix_quality")
            )
        except Exception as e:
            print(f"没有匹配EI-1-log格式数据，已自动赋值为空表格:{e}")
            ei_1 = pl.DataFrame(schema={"gpstime_s": pl.Int64})

        try:
            ei_2_pattern = re.compile(
                r"DoRecordIndicatorData,2,([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+)"
            )
            ei_2_matches = ei_2_pattern.findall(file_content)
            ei_2 = pl.DataFrame(
                ei_2_matches,
                schema=[
                    "gpstime_s",
                    "gpstime_ms",
                    "lon",
                    "lat",
                    "alt",
                    "heading",
                    "spd",
                    "dv",
                    "pitch",
                    "fix_quality",
                ],
            )
            ei_2 = ei_2.with_columns(
                pl.concat_str(
                    [pl.col("gpstime_s").cast(str), pl.col("gpstime_ms").cast(str)]
                ).alias("gps_time")
            ).with_columns(
                pl.col("gps_time").str.pad_end(9, "0").str.slice(0, 9).alias("gps_time")
            )
            ei_2 = ei_2.with_columns(
                (pl.col("gps_time").cast(pl.Float64) / 1000).alias("gps_time")
            )
            ei_2 = ei_2.with_columns(
                [
                    pl.col("gps_time")
                    .map_elements(lambda x: AnalysisReport.convert_gpstime(x, date))
                    .alias("dt")
                ]
            )
            ei_2 = ei_2.with_columns(
                pl.when(pl.col("fix_quality").cast(pl.Int64) == 0)
                .then(1)
                .when(pl.col("fix_quality").cast(pl.Int64) == 1)
                .then(2)
                .when(pl.col("fix_quality").cast(pl.Int64) == 2)
                .then(5)
                .when(pl.col("fix_quality").cast(pl.Int64) == 255)
                .then(4)
                .otherwise(pl.col("fix_quality").cast(pl.Int64))
                .cast(pl.Utf8)
                .alias("fix_quality")
            )
        except Exception as e:
            print(f"没有匹配EI-2-log格式数据，已自动赋值为空表格:{e}")
            ei_2 = pl.DataFrame(schema={"gpstime_s": pl.Int64})

        try:
            ei_12_pattern = re.compile(
                r"DoRecordJudgmentData,12,([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+),([^,\n]+)"
            )
            ei_12_matches = ei_12_pattern.findall(file_content)
            ei_12 = pl.DataFrame(
                ei_12_matches,
                schema=[
                    "gps_time",
                    "lon",
                    "lat",
                    "alt",
                    "title_id",
                    "elevation",
                    "heading",
                    "spd",
                    "dv",
                    "pitch",
                    "diffage",
                    "fix_quality",
                ],
            )
            ei_12 = ei_12.with_columns(
                (pl.col("gps_time").cast(pl.Float64) / 1000).alias("gps_time")
            )
            ei_12 = ei_12.with_columns(
                [
                    pl.col("gps_time")
                    .map_elements(lambda x: AnalysisReport.convert_gpstime(x, date))
                    .alias("dt")
                ]
            )
            ei_12 = ei_12.with_columns(
                pl.when(pl.col("fix_quality").cast(pl.Int64) == 0)
                .then(1)
                .when(pl.col("fix_quality").cast(pl.Int64) == 1)
                .then(4)
                .when(pl.col("fix_quality").cast(pl.Int64) == 2)
                .then(5)
                .when(pl.col("fix_quality").cast(pl.Int64) == 3)
                .then(2)
                .otherwise(pl.col("fix_quality").cast(pl.Int64))
                .cast(pl.Utf8)
                .alias("fix_quality")
            )
        except Exception as e:
            print(f"没有匹配EI-12-log格式数据，已自动赋值为空表格:{e}")
            ei_12 = pl.DataFrame(schema={"gps_time": pl.Int64})

        return {"ei_1": ei_1, "ei_2": ei_2, "ei_12": ei_12}


class DimensionAnalysisReport(QObject):
    """
    维度分析报告类
    """

    message = Signal(dict)
    finished = Signal()
    canceled = Signal()

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.test_file_list = None
        self.truth_file_list = None
        self.fix = None
        self.horizontal = None
        self.cancel_message_sent = False
        self.is_canceled = False  # 初始化取消标志

    def run(self):
        """
        主函数
        """
        # 执行错误标记
        mistake = False

        # 获取开始时间
        start1_time = time.time()
        try:
            # 检查是否取消操作
            self.check_cancel()

            # 筛选出符合要求的测试文件
            self.test_file_list = self.filter_test_file()
            print("测试数据文件列表======>>>", self.test_file_list)

            # 检查是否取消操作
            self.check_cancel()

            # 筛选出符合要求的真值文件
            self.truth_file_list = self.filter_truth_file()
            print("真值数据文件列表======>>>", self.truth_file_list)

            # 检查是否取消操作
            self.check_cancel()

            # 转换测试文件为df
            with Pool(os.cpu_count() // 2) as pool:
                self.test_file_list = pool.map(file_to_polars_df, self.test_file_list)

            # 检查是否取消操作
            self.check_cancel()

            # 转换真值文件为df
            with Pool(os.cpu_count() // 2) as pool:
                self.truth_file_list = pool.map(file_to_polars_df, self.truth_file_list)

            # 检查是否取消操作
            self.check_cancel()

            # 将对应的真值df 放到测试文件的字典里
            self.test_file_list = self.match_test_and_truth(
                self.test_file_list, self.truth_file_list
            )

            # 检查是否取消操作
            self.check_cancel()

            # 将真值df和测试df合并
            with Pool(os.cpu_count() // 2) as pool:
                self.test_file_list = pool.map(
                    mix_test_df_and_truth_df, self.test_file_list
                )

            # 检查是否取消操作
            self.check_cancel()

            # 开始计算合并数据的固定率结果
            self.fix = self.caculate_fix_rate(self.test_file_list)

            # 检查是否取消操作
            self.check_cancel()

            # 开始计算合并数据的水平固定解等数据
            self.horizontal = self.caculate_distance(self.test_file_list)

            # 检查是否取消操作
            self.check_cancel()

            # 开始写入excel
            excel_path = self.write_excel(self.fix, self.horizontal)

            self.message.emit({"file": excel_path})

        except Exception as e:
            mistake = True
            # 捕获异常并获取错误信息和代码行数
            error_message = traceback.format_exc()
            if isinstance(e, Exception) and str(e) == "任务已取消":
                # 捕获任务取消异常并忽略错误
                print("任务被取消，停止执行")
            else:
                # 捕获其他异常并发送错误信息
                if not self.is_canceled:
                    self.message.emit({"msg": f"任务执行失败: {str(e)}"})
                    print(f"任务执行失败: {error_message}")
        finally:
            # 获取结束时间
            end1_time = time.time()
            # 计算执行时间
            execution_time = end1_time - start1_time
            if self.is_canceled:
                print("本次任务已取消，未进行计算！")
            elif mistake:
                print("本次任务计算失败!")
            else:
                print(f"本次数据处理成功，用时：{execution_time:.2f} 秒")
            # 删除其他不再使用的对象
            del self.truth_file_list
            del self.test_file_list
            # 确保任务完成信号被发射
            self.finished.emit()

    def cancel(self):
        """
        设置取消标志的方法
        """
        self.is_canceled = True

    def check_cancel(self):
        """
        检查是否取消
        """
        if self.is_canceled:
            if not self.cancel_message_sent:
                self.canceled.emit()  # 发射取消信号
                self.cancel_message_sent = True
            raise Exception("任务已取消")  # 抛出异常，确保任务立即停止

    def filter_test_file(self):
        """
        筛选符合要求的文件
        """
        # 用于存储所有子文件夹的信息
        result_list = []
        try:
            # 提取信息
            service_mode_list = self.config["service_mode"]
            device_mode_list = self.config["device_mode"]
            folder_path = self.config["path"]

            # 遍历文件夹及其二级子文件夹
            for root, dirs, files in os.walk(folder_path):

                # 只处理二级子文件夹
                if root.count(os.sep) == folder_path.count(os.sep) + 1:

                    # 检查是否有 Excel 文件
                    excel_files = [
                        file for file in files if file.endswith((".xlsx", ".xls"))
                    ]

                    if excel_files:
                        # 打开第一个找到的 Excel 文件
                        excel_file_path = os.path.join(root, excel_files[0])
                        workbook = openpyxl.load_workbook(excel_file_path)
                        sheet = workbook.worksheets[0]  # 获取第1个表
                        # 获取日期(合并单元格)
                        date_cell = sheet.cell(row=3, column=2)  # 第3行第2列
                        date = date_cell.value  # 获取合并单元格的值

                        # 获取开始时间(合并单元格)
                        start_time_cell = sheet.cell(row=3, column=3)  # 第3行第3列
                        start_time = start_time_cell.value  # 获取合并单元格的值

                        # 获取结束时间(合并单元格)
                        end_time_cell = sheet.cell(row=3, column=4)  # 第3行第4列
                        end_time = end_time_cell.value  # 获取合并单元格的值

                        # 判断日期类型
                        if isinstance(date, datetime.datetime):
                            date = date.date().strftime("%Y-%m-%d")
                        elif isinstance(date, int):
                            date = str(date)
                            date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
                        elif isinstance(date, str):
                            date = re.search(r"\b(\d{8})\b", str(date)).group(1)
                            date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
                        else:
                            raise TypeError(
                                f"文件{excel_file_path}里的日期为:{date},这个日期格式为：{type(date)},格式不正确!"
                            )

                        # 判断开始时间类型
                        if isinstance(start_time, datetime.time):
                            start_time = start_time.strftime("%H:%M:%S")
                        elif isinstance(start_time, str):
                            start_time = (
                                f"{start_time[:2]}:{start_time[2:4]}:{start_time[4:]}"
                            )
                        else:
                            raise TypeError(
                                f"文件{excel_file_path}里的开始时间为:{start_time},这个开始时间的格式为：{type(start_time)},格式不正确!"
                            )

                        # 判断结束时间类型
                        if isinstance(end_time, datetime.time):
                            end_time = end_time.strftime("%H:%M:%S")
                        elif isinstance(end_time, str):
                            end_time = f"{end_time[:2]}:{end_time[2:4]}:{end_time[4:]}"
                        else:
                            raise TypeError(
                                f"文件{excel_file_path}里的结束时间为:{end_time},这个结束时间的格式为：{type(end_time)},格式不正确!"
                            )

                        # 拼接日期和时间
                        start_time = f"{date} {start_time}"
                        end_time = f"{date} {end_time}"

                        # 关闭工作簿
                        workbook.close()

                    else:
                        raise Exception(
                            f"文件夹:{root},没有对应的excel报告文件,请重新添加后再试！"
                        )

                    # 遍历当前二级子文件夹中的文件
                    for file in files:

                        # 检查文件名是否符合要求
                        if (
                            file.endswith(".txt")
                            or file.endswith(".nmea")
                            or file.endswith(".NMEA")
                        ):
                            if any(
                                keyword.upper() in file.upper()
                                for keyword in service_mode_list
                            ) and any(
                                keyword.upper() in file.upper()
                                for keyword in device_mode_list
                            ):
                                file_path = os.path.join(root, file)

                                # 提取 service 和 device
                                service = next(
                                    (
                                        keyword
                                        for keyword in service_mode_list
                                        if keyword in file
                                    ),
                                    None,
                                )
                                device = next(
                                    (
                                        keyword
                                        for keyword in device_mode_list
                                        if keyword.lower() in file.lower()
                                    ),
                                    None,
                                )

                                # 创建字典并添加到结果列表
                                file_info = {
                                    "file_path": file_path,
                                    "start_time": start_time,
                                    "end_time": end_time,
                                    "service": service,
                                    "device": device,
                                }
                                result_list.append(file_info)

            return result_list

        except Exception as e:
            error_message = traceback.format_exc()
            print(f"任务执行失败: 测试数据分组处理异常，{error_message}")
            raise Exception(f"测试数据分组处理异常：{e}")

    def filter_truth_file(self):
        """
        筛选符合要求的真值文件
        """
        # 用于存储所有子文件夹的信息
        result_list = []
        try:
            # 提取信息
            folder_path = self.config["path"]

            # 遍历文件夹及其二级子文件夹
            for root, dirs, files in os.walk(folder_path):

                # 只处理二级子文件夹
                if (
                    root.count(os.sep) == folder_path.count(os.sep) + 1
                ):  # 确保是二级子文件夹

                    # 检查是否有 Excel 文件
                    excel_files = [
                        file for file in files if file.endswith((".xlsx", ".xls"))
                    ]
                    if excel_files:
                        # 打开第一个找到的 Excel 文件
                        excel_file_path = os.path.join(root, excel_files[0])
                        workbook = openpyxl.load_workbook(excel_file_path)
                        sheet = workbook.worksheets[0]  # 获取第1个表

                        # 获取日期(合并单元格)
                        date_cell = sheet.cell(row=3, column=2)  # 第3行第2列
                        date = date_cell.value  # 获取合并单元格的值

                        # 获取开始时间(合并单元格)
                        start_time_cell = sheet.cell(row=3, column=3)  # 第3行第3列
                        start_time = start_time_cell.value  # 获取合并单元格的值

                        # 获取结束时间(合并单元格)
                        end_time_cell = sheet.cell(row=3, column=4)  # 第3行第4列
                        end_time = end_time_cell.value  # 获取合并单元格的值

                        # 判断日期类型
                        if isinstance(date, datetime.datetime):
                            date = date.date().strftime("%Y-%m-%d")
                        elif isinstance(date, int):
                            date = str(date)
                            date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
                        elif isinstance(date, str):
                            date = re.search(r"\b(\d{8})\b", str(date)).group(1)
                            date = f"{date[:4]}-{date[4:6]}-{date[6:]}"
                        else:
                            raise TypeError(
                                f"文件{excel_file_path}里的日期为:{date},这个日期格式为：{type(date)},格式不正确!"
                            )

                        # 判断开始时间类型
                        if isinstance(start_time, datetime.time):
                            start_time = start_time.strftime("%H:%M:%S")
                        elif isinstance(start_time, str):
                            start_time = (
                                f"{start_time[:2]}:{start_time[2:4]}:{start_time[4:]}"
                            )
                        else:
                            raise TypeError(
                                f"文件{excel_file_path}里的日期为:{start_time},这个日期格式为：{type(start_time)},格式不正确!"
                            )

                        # 判断结束时间类型
                        if isinstance(end_time, datetime.time):
                            end_time = end_time.strftime("%H:%M:%S")
                        elif isinstance(end_time, str):
                            end_time = f"{end_time[:2]}:{end_time[2:4]}:{end_time[4:]}"
                        else:
                            raise TypeError(
                                f"文件{excel_file_path}里的日期为:{end_time},这个日期格式为：{type(end_time)},格式不正确!"
                            )

                        # 拼接日期和时间
                        start_time = f"{date} {start_time}"
                        end_time = f"{date} {end_time}"

                        # 关闭工作簿
                        workbook.close()

                    else:
                        raise Exception(
                            f"分析真值文件，文件夹:{folder_path}内,没有对应的excel报告文件,请重新添加后再试！"
                        )

                    # 遍历当前二级子文件夹中的文件
                    for file in files:
                        # 检查文件名是否符合要求
                        if file.endswith(".txt") and any(
                            keyword in file for keyword in ["真值"]
                        ):
                            file_path = os.path.join(root, file)

                            # 创建字典并添加到结果列表
                            file_info = {
                                "file_path": file_path,
                                "start_time": start_time,
                                "end_time": end_time,
                            }
                            result_list.append(file_info)

            return result_list

        except Exception as e:
            error_message = traceback.format_exc()
            print(f"任务执行失败: 真值数据分组处理异常，{error_message}")
            raise Exception(f"真值数据分组处理异常：{e}")

    def match_test_and_truth(self, test_list, truth_list):
        """
        找到符合要求的真值df,放到测试数据的字典里
        """
        print(f"开始将对应的真值df 放到测试文件的字典里")
        for test_file in test_list:
            test_file_path = test_file["file_path"]
            test_start_time = test_file["start_time"]
            test_end_time = test_file["end_time"]

            # 初始化 truth_df 为 None
            test_file["truth_df"] = None

            for truth_file in truth_list:
                truth_file_path = truth_file["file_path"]
                truth_start_time = truth_file["start_time"]
                truth_end_time = truth_file["end_time"]

                # 检查路径和时间是否匹配
                if (
                    os.path.dirname(test_file_path) == os.path.dirname(truth_file_path)
                    and test_start_time == truth_start_time
                    and test_end_time == truth_end_time
                ):
                    # 如果匹配，将真值数据添加到测试文件字典中
                    test_file["truth_df"] = truth_file["df"]
                    break

        print(f"将对应的真值df 放到测试文件的字典里完成!!!")
        return test_list

    def caculate_fix_rate(self, test_list):
        """
        计算固定率结果
        """
        fix_result = []
        service_mode_list = self.config["service_mode"]
        device_mode_list = self.config["device_mode"]
        name = "+".join(device_mode_list)
        print("*" * 150)
        for service in service_mode_list:
            df_list = []
            for data_dict in test_list:
                if service == data_dict["service"]:
                    print(
                        f'||||||||||||||||||||||||文件{data_dict["file_path"]}的数据有效历元数为：{data_dict["df"].shape[0]}||||||||||||||||||||||||'
                    )
                    df_list.append(data_dict["df"])
            if df_list:
                combined_df = pl.concat(df_list, how="vertical_relaxed")
                df_rows = combined_df.shape[0]
                fix_rate = round(
                    combined_df.filter(pl.col("quality") == "4").shape[0]
                    / combined_df.shape[0]
                    * 100,
                    2,
                )
            else:
                df_rows = "-"
                fix_rate = "-"

            result_dict = {
                "service": service,
                "name": name,
                "rows": df_rows,
                "fix_rate": fix_rate,
            }
            fix_result.append(result_dict)

        return fix_result

    def caculate_distance(self, test_list):
        """
        计算水平固定解CEP95
        """
        distance_result = []
        service_mode_list = self.config["service_mode"]
        device_mode_list = self.config["device_mode"]
        for service in service_mode_list:
            for device in device_mode_list:
                test_df_list = []
                mix_df_list = []
                for data_dict in test_list:
                    if (
                        service == data_dict["service"]
                        and device == data_dict["device"]
                    ):
                        test_df_list.append(data_dict["df"])
                        mix_df_list.append(data_dict["join_df"])

                if test_df_list:
                    test_combined_df = pl.concat(test_df_list, how="vertical_relaxed")
                    rows = test_combined_df.shape[0]
                    fix_rate = round(
                        test_combined_df.filter(pl.col("quality") == "4").shape[0]
                        / test_combined_df.shape[0]
                        * 100,
                        2,
                    )
                else:
                    fix_rate = "-"
                    rows = "-"

                if mix_df_list:
                    mix_combined_df = pl.concat(mix_df_list, how="vertical_relaxed")
                    # rows = mix_combined_df.shape[0]
                    jds = mix_combined_df.filter(pl.col("quality") == "4")

                    if not jds.is_empty():
                        jd = jds.with_columns(
                            pl.col("lat").fill_null(0).cast(float),
                            pl.col("lon").fill_null(0).cast(float),
                            pl.col("alt").fill_null(0).cast(float),
                            pl.col("truth_lat").fill_null(0).cast(float),
                            pl.col("truth_lon").fill_null(0).cast(float),
                            pl.col("truth_alt").fill_null(0).cast(float),
                        )[
                            [
                                "lat",
                                "lon",
                                "alt",
                                "truth_lat",
                                "truth_lon",
                                "truth_alt",
                                "truth_yaw",
                                "dt",
                            ]
                        ].map_rows(
                            calculate_enu_error
                        )
                        # 水平固定解
                        jdf = jd["column_3"].abs().sort()
                        horizontal_fix = round(jdf[int(jdf.shape[0] * 0.95)], 3)

                    else:
                        horizontal_fix = "-"
                else:
                    # rows = '-'
                    horizontal_fix = "-"

                horizontal_fix_result = {
                    "service": service,
                    "device": device,
                    "rows": rows,
                    "fix_rate": fix_rate,
                    "horizontal_fix": horizontal_fix,
                }

                distance_result.append(horizontal_fix_result)

        return distance_result

    def write_excel(self, fix, distance):
        """
        写入excel表格
        """
        save_path = self.config["path"]
        wb = openpyxl.Workbook()
        self.excel_mode(wb, fix, distance)
        wb.remove(wb.worksheets[0])
        write_file_path = os.path.join(save_path, "维度分析报告.xlsx")
        wb.save(write_file_path)
        return write_file_path

    def excel_mode(self, wb, fix, distance):
        """
        excel表格格式
        """
        print("开始将数据写入excel表格------")
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )
        center_alignment = Alignment(horizontal="center", vertical="center")
        fill = PatternFill(
            start_color="BDD7EE", end_color="BDD7EE", fill_type="solid"
        )  # 这里是蓝色背景
        sheet = wb.create_sheet(title="汇总测试报告")

        # 开始写开入Excel表----------------------------------------------------------------------------------

        # 第2行标题
        data_type = ["服务", "设备", "总历元数", "固定率"]
        row = 1
        col = 1
        for data_name in data_type:
            c = sheet.cell(row, col, data_name)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

        # 填写数据
        row += 1
        for data_dict in fix:
            col = 1
            service_name = data_dict["service"]
            c = sheet.cell(row, col, service_name)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

            device_name = data_dict["name"]
            c = sheet.cell(row, col, device_name)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

            rows = data_dict["rows"]
            c = sheet.cell(row, col, rows)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

            fix_rate = data_dict["fix_rate"]
            c = sheet.cell(row, col, fix_rate)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

            row += 1

        row += 2
        data_type = ["服务", "设备", "总历元数", "固定率", "水平固定解精度(95%)"]
        col = 1
        for data_name in data_type:
            c = sheet.cell(row, col, data_name)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

        # 填写数据
        row += 1
        for data_dict in distance:
            col = 1
            service_name = data_dict["service"]
            c = sheet.cell(row, col, service_name)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

            device_name = data_dict["device"]
            c = sheet.cell(row, col, device_name)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

            rows = data_dict["rows"]
            c = sheet.cell(row, col, rows)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

            fix_rate = data_dict["fix_rate"]
            c = sheet.cell(row, col, fix_rate)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

            horizontal_fix = data_dict["horizontal_fix"]
            c = sheet.cell(row, col, horizontal_fix)
            c.fill = fill
            c.alignment = center_alignment
            c.border = thin_border
            c.font = equal_spacing_font
            col += 1

            row += 1
        print("写入excel表格完成")


def mix_test_df_and_truth_df(data_dict):
    """
    组合测试df和真值df
    """
    path = data_dict["file_path"]
    print(f"开始合并文件---{path}---的真值df和测试值df")

    test_df = data_dict["df"]
    truth_df = data_dict["truth_df"]

    if (test_df is not None and not test_df.is_empty()) and (
        truth_df is not None and not truth_df.is_empty()
    ):
        truth_df = truth_df.rename(
            {
                "lat": "truth_lat",
                "lon": "truth_lon",
                "alt": "truth_alt",
                "quality": "truth_quality",
                "yaw": "truth_yaw",
            }
        )
        join_df = test_df.join(truth_df, on="dt", how="inner")
    else:
        join_df = pl.DataFrame(
            {
                "dt": [],
                "lat": [],
                "lon": [],
                "alt": [],
                "quality": [],
                "yaw": [],
                "truth_lat": [],
                "truth_lon": [],
                "truth_alt": [],
                "truth_quality": [],
                "truth_yaw": [],
            }
        )

    data_dict["join_df"] = join_df
    print(f"合并文件的真值df和测试值df完成!!!")
    return data_dict


def file_to_polars_df(args):
    """
    将文件转换为df
    """
    file_path = args["file_path"]
    print(f"开始转换文件：{file_path}为df表格!")
    start_time = datetime.datetime.strptime(args["start_time"], "%Y-%m-%d %H:%M:%S")
    end_time = datetime.datetime.strptime(args["end_time"], "%Y-%m-%d %H:%M:%S")
    date = start_time.strftime("%Y-%m-%d")

    gga_df = None
    rmc_df = None
    gga_list = []
    rmc_list = []
    try:
        with open(file_path, "rb") as file_data:
            content = file_data.read()
    except Exception:
        error_message = traceback.format_exc()
        print(f"任务执行失败: 文件读取异常，{error_message}")
        raise Exception(f"{file_path}文件读取异常，请检查文件内容！")
    try:
        gga_rmc_match = (
            b"\r\n".join(
                re.compile(
                    rb"\$?\w{2}GGA,[\w,.-]*?\*\w+|\$?\w{2}RMC,[\w,.-]*?\*\w+"
                ).findall(content)
            )
            + b"\r\n"
        )
        gga_rmc_match_io = BytesIO(gga_rmc_match)
        nmr = NMEAReader(
            gga_rmc_match_io,
            validate=2,
            nmeaonly=False,
            quitonerror=1,
            errorhandler=AnalysisReport.errorhandler,
        )
        for raw, msg in nmr:
            if (
                msg is None
                or (not hasattr(msg, "time"))
                or (not isinstance(msg.time, datetime.time))
            ):
                continue
            if msg.msgID == "GGA":
                if msg.lat != "" and msg.lon != "" and msg.quality != "":
                    ggatime = msg.time
                    lat = msg.lat
                    lon = msg.lon
                    alt = (float(msg.alt) if msg.alt not in [None, ""] else 0) + (
                        float(msg.sep) if msg.sep not in [None, ""] else 0
                    )
                    quality = msg.quality
                    gga_list.append(
                        (ggatime, str(lat), str(lon), str(alt), str(quality))
                    )
            if msg.msgID == "RMC":
                if isinstance(msg.date, datetime.date) and isinstance(
                    msg.time, datetime.time
                ):
                    rmctime = msg.time
                    cog = msg.cog
                    if cog is None or cog == "":
                        yaw = None
                    else:
                        yaw = cog
                    rmc_list.append((rmctime, str(yaw)))
        if len(gga_list):
            gga_df = pl.DataFrame(
                gga_list, schema=["time", "lat", "lon", "alt", "quality"], orient="row"
            )
        if len(rmc_list):
            rmc_df = pl.DataFrame(rmc_list, schema=["time", "yaw"], orient="row")

        if gga_df is not None and rmc_df is not None:
            mix_df = gga_df.join(rmc_df, on="time", how="left")
        elif gga_df is not None and rmc_df is None:
            mix_df = gga_df.with_columns(pl.lit(None).alias("yaw"))
        elif gga_df is None and rmc_df is not None:
            mix_df = rmc_df.with_columns(
                pl.lit(None).alias("lat"),
                pl.lit(None).alias("lon"),
                pl.lit(None).alias("alt"),
                pl.lit(None).alias("quality"),
            )
        else:
            raise Exception(
                f"你的文件{file_path}内没有匹配到NMEA格式的GGA数据,请保证所有的测试数据都是NMEA格式,请检查后再试!"
            )

        mix_df = mix_df.with_columns(
            (
                date
                + " "
                + pl.col("time").map_elements(lambda x: x.strftime("%H:%M:%S.%f"))
            ).alias("dt")
        )
        mix_df = mix_df.with_columns(
            pl.col("dt")
            .map_elements(
                lambda x: datetime.datetime.strptime(str(x), "%Y-%m-%d %H:%M:%S.%f"),
                return_dtype=pl.Datetime,
            )
            .alias("dt"),
            pl.lit(None).alias("gpstime"),
        )
        mix_df = mix_df.filter(
            (mix_df["dt"] >= start_time) & (mix_df["dt"] <= end_time)
        )
        # 读取数据时为str(None),非时间类型的列
        non_temporal_columns = ["yaw"]
        # 替换数据
        mix_df = mix_df.with_columns(
            [
                pl.when(pl.col(column).cast(pl.Utf8) == "None")
                .then(None)
                .otherwise(pl.col(column))
                .alias(column)
                for column in non_temporal_columns
            ]
        )
        mix_df = mix_df.select(["dt", "lat", "lon", "alt", "quality", "yaw"])

    except Exception:
        mix_df = pl.DataFrame(
            {"dt": [], "lat": [], "lon": [], "alt": [], "quality": [], "yaw": []}
        )
        error_message = traceback.format_exc()
        print(f"匹配{file_path}文件内的GGA失败,错误原因：{error_message}")

    finally:
        # 将 mix_df 添加到 args 字典中
        args["df"] = mix_df
        return args


def lla_to_ecef(lat, lon, alt):
    """
    将经纬高(LLA)坐标转换为地心地固(ECEF)坐标。

    参数:
    lat -- 纬度 (degrees)
    lon -- 经度 (degrees)
    alt -- 高度 (meters)

    返回:
    ECEF 坐标 (x, y, z)
    """
    # WGS84 椭球参数
    a = 6378137.0  # 地球长半轴 (meters)
    e2 = 6.69437999014e-3  # 第一偏心率的平方

    lat = np.radians(lat)
    lon = np.radians(lon)

    N = a / np.sqrt(1 - e2 * np.sin(lat) ** 2)

    x = (N + alt) * np.cos(lat) * np.cos(lon)
    y = (N + alt) * np.cos(lat) * np.sin(lon)
    z = ((1 - e2) * N + alt) * np.sin(lat)

    return np.array([x, y, z])


def calculate_enu_error(x):
    """
    计算两个点在 ENU 坐标系中的东向、北向和天向的误差。

    参数:
    lat1, lon1, alt1 -- 第一个点的经纬高 (degrees, degrees, meters)
    lat2, lon2, alt2 -- 第二个点的经纬高 (degrees, degrees, meters)
    angle_degrees -- 真值yaw

    返回:
    东向、北向、天向的误差 (east_error, north_error, up_error)
    水平误差、横向误差、纵向误差 (dis_error, x_err, y_err)
    """
    # 将 LLA 坐标转换为 ECEF 坐标
    lat1, lon1, alt1, lat2, lon2, alt2, angle_degrees, dt = x
    ecef_A = lla_to_ecef(lat1, lon1, alt1)
    ecef_B = lla_to_ecef(lat2, lon2, alt2)

    # 选择参考点 (以点 A 作为参考点)
    ecef_ref = ecef_A

    # 计算点 A 和点 B 相对于参考点的 ECEF 坐标差值
    d_A = ecef_A - ecef_ref  # 对点 A 而言，差值为零
    d_B = ecef_B - ecef_ref

    # 计算旋转矩阵，将 ECEF 坐标转换为 ENU 坐标
    lat_ref = np.radians(lat1)
    lon_ref = np.radians(lon1)

    R = np.array(
        [
            [-np.sin(lon_ref), np.cos(lon_ref), 0],
            [
                -np.sin(lat_ref) * np.cos(lon_ref),
                -np.sin(lat_ref) * np.sin(lon_ref),
                np.cos(lat_ref),
            ],
            [
                np.cos(lat_ref) * np.cos(lon_ref),
                np.cos(lat_ref) * np.sin(lon_ref),
                np.sin(lat_ref),
            ],
        ]
    )

    # 将点 A 和点 B 的 ECEF 差值转换为 ENU 坐标
    enu_A = R @ d_A
    enu_B = R @ d_B

    # 计算两个点在 ENU 坐标系中的误差
    enu_diff = enu_B - enu_A

    # 计算东向误差
    east_error = enu_diff[0]
    # 计算北向误差
    north_error = enu_diff[1]
    # 计算天向误差
    up_error = enu_diff[2]
    # 计算水平误差
    dis_error = math.sqrt(east_error**2 + north_error**2)
    if angle_degrees is None:
        x_err = None
        y_err = None
    else:
        sin_value = math.sin(math.radians(float(angle_degrees)))
        cos_value = math.cos(math.radians(float(angle_degrees)))
        x_err = float(cos_value * east_error - sin_value * north_error)
        y_err = float(sin_value * east_error + cos_value * north_error)
    return (
        float(east_error),
        float(north_error),
        float(up_error),
        float(dis_error),
        x_err,
        y_err,
        dt,
    )
