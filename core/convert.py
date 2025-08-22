import re
import pytz
import datetime
import polars as pl
from core.parsefunc import pack_kml
from core.parsefunc import transform_xyz
from core.parsefunc import parse_ana
from core.parsefunc import to_float_file
from core.parsefunc import to_gga_file, ei_log_to_gga_file
from core.parsefunc import to_lntlath_file
from core.parsefunc import to_latlnth_file
from PySide6.QtCore import Signal, QThread
from core.report_backend import AnalysisReport

linematch = re.compile(rb'\$?\w{2}GGA,[\w,.-]*?\*\w+')


def utc_time_to_gps_time(utc_time):
    """
    utc时间转gps周内秒
    """
    # 当天的日期
    utc_time_str = utc_time.strftime('%H%M%S.%f')
    date = utc_time.date()
    # GPS时间起始点
    gps_epoch = datetime.datetime(1980, 1, 6, 0, 0, 0, tzinfo=pytz.utc)
    hours, minutes, seconds = int(utc_time_str[:2]), int(utc_time_str[2:4]), float(utc_time_str[4:])
    utc_time = datetime.datetime.combine(date, datetime.datetime.min.time()).replace(hour=hours, minute=minutes, second=int(seconds), microsecond=int((seconds - int(seconds)) * 1e6), tzinfo=pytz.utc)
    gps_time = (utc_time - gps_epoch).total_seconds() % 604800 + 18
    return gps_time


def degree_to_dm(source, dest, degree):
    """
    度 转 度分秒
    :param degree:
    :return:
    """
    degree = str(degree)
    if source == 'degree':
        tmp = float(degree) * 3600
    elif source == "degrees_minutes":
        d, m = degree.split(':')
        tmp = float(d) * 3600 + float(m) * 60
    else:
        d, m, s = degree.split(':')
        tmp = float(d) * 3600 + float(m) * 60 + float(s)
    if dest == 'degree':
        return str(tmp / 3600)
    elif dest == "degrees_minutes":
        deg, minutes = divmod(tmp, 3600)
        minutes = minutes / 60
        return str(int(deg)) + ":" + str(minutes)
    else:
        minutes, seconds = divmod(tmp, 3600)
        seconds, micros = divmod(seconds, 60)
        return str(int(minutes)) + ":" + str(int(seconds)) + ":" + str(micros)


def sd_to_dm(sd):
    """
    度 转换为 度分
    :param sd:
    :return:
    """
    sd = float(sd)
    mm = (sd - int(sd)) * 60.0
    return '%03d%02d.%s' % (int(sd), int(mm), str('%09.6f' % mm).split('.')[1])


def dmm2ddd(pos, att=0) -> float:
    """
    度分 转换为 度
    Convert NMEA lat/lon string to (unsigned) decimal degrees.
    :param str pos: (d)ddmm.mmmm
    :param str att: 'LA' (lat) or 'LN' (lon)
    :return: pos as decimal degrees
    :rtype: float
    """
    if att == 0:
        posdeg = float(pos[0:2])
        posmin = float(pos[2:])
    else:
        posdeg = float(pos[0:3])
        posmin = float(pos[3:])
    return round((posdeg + posmin / 60), 8)


def convert_gpstime(gpstime_str, timestype=1):
    """
    gpstime转换为utctime
    @param gpstime_str: 时间字符串
    @param timestype: 时间格式,1的话需要除1000
    @return:
    """
    if timestype == 2:
        gpstime = float(gpstime_str) / 1000
    else:
        gpstime = float(gpstime_str)
    s = datetime.timedelta(seconds=gpstime - 18)
    m = s.seconds // 3600, s.seconds % 3600 // 60, s.seconds % 60, s.microseconds // 1000
    dt_obj = f"{m[0]:02}{m[1]:02}{m[2]:02}.{m[3]:03}"
    return dt_obj


nof = {'time': '0', 'longitude': '2', 'latitude': '1', 'altitude': '3', 'longitudinalvelocity': '4', 'lateralvelocity': '5', 'verticalvelocity': '6', 'roll': '7', 'pitch': '8', 'heading': '9'}


class ConvertThread(QThread):
    state = Signal(dict)
    error_signal = Signal(str)

    def __init__(self, config):
        super().__init__()
        self.config = config

    def Cariadread(self, points):
        """
        奥迪数据提取
        @param points: 数据列表
        @return:
        """
        fix_mapping = {6: 4, 3: 1, 5: 5, 2: 2}
        columns = self.config.get('columns')
        jie_spd_line = columns.get('速度') - 1
        lat_line = columns.get('纬度') - 1
        lon_line = columns.get('经度') - 1
        alt_line = columns.get('海拔高') - 1
        numSv_line = columns.get('卫星数') - 1
        time_line = columns.get('时间') - 1
        fix_quality_line = columns.get('定位状态') - 1
        hdop_line = columns.get('Hdop') - 1
        alt_error_line = columns.get('高程异常') - 1
        heading_line = columns.get('航向', ) - 1

        try:
            date = datetime.datetime.strptime(self.config['date'], "%Y-%m-%d")
            # 获取日、月、年
            day = date.strftime("%d")
            month = date.strftime("%m")
            year = date.strftime("%Y")
            # 格式化成所需的字符串
            formatted_date = f"{day}{month}{year[2:]}"
        except Exception:
            raise '填写的转换日期不正确，请检查后重新填写！'
        # 检查数据内的时间正确性
        if time_line == -1:
            raise '时间列数未填写，转换数据必须要填写时间的列！'

        ts = {}
        with open(self.config['sfile'], 'rb') as f:
            next(f)
            for line in f:
                line = line.decode('utf-8').strip().split(',')
                if str(line[time_line])[-2:] == '00' and len(str(line[time_line])) == 9:
                    if ts.get(line[time_line]):
                        continue
                    ts[line[time_line]] = 1
                    poi = dict()

                    if jie_spd_line != -1:
                        try:
                            poi['jie_spd'] = (float(line[jie_spd_line]) * 3.6) / 1.852
                        except Exception:
                            poi['jie_spd'] = ''
                    else:
                        poi['jie_spd'] = ''

                    if lat_line != -1:
                        try:
                            poi['lat'] = line[lat_line]
                            poi['latitude_direction'] = 'N' if float(poi['lat']) > 0 else 'S'
                        except Exception:
                            poi['lat'] = ''
                            poi['latitude_direction'] = 'N'
                    else:
                        poi['lat'] = ''
                        poi['latitude_direction'] = ''

                    if lon_line != -1:
                        try:
                            poi['lon'] = line[lon_line]
                            poi['longitude_direction'] = 'E' if float(poi['lon']) > 0 else 'W'
                        except Exception:
                            poi['lon'] = ''
                            poi['longitude_direction'] = 'E'
                    else:
                        poi['lon'] = ''
                        poi['longitude_direction'] = 'E'

                    poi['date'] = formatted_date
                    poi['time'] = convert_gpstime(line[time_line], timestype=2)

                    if alt_line != -1:
                        try:
                            poi['alt'] = line[alt_line]
                        except Exception:
                            poi['alt'] = ''
                    else:
                        poi['alt'] = ''

                    if numSv_line != -1:
                        try:
                            poi['numSv'] = line[numSv_line]
                        except Exception:
                            poi['numSv'] = 12
                    else:
                        poi['numSv'] = 12

                    if fix_quality_line != -1:
                        try:
                            poi['fix_quality'] = fix_mapping.get(int(line[fix_quality_line]), int(line[fix_quality_line]))
                        except Exception:
                            poi['fix_quality'] = ''
                    else:
                        poi['fix_quality'] = ''

                    if hdop_line != -1:
                        try:
                            poi['hdop'] = line[hdop_line]
                        except Exception:
                            poi['hdop'] = ''
                    else:
                        poi['hdop'] = ''

                    if alt_error_line != -1:
                        try:
                            poi['alt_error'] = line[alt_error_line]
                        except Exception:
                            poi['alt_error'] = 0.0
                    else:
                        poi['alt_error'] = 0.0

                    if heading_line != -1:
                        try:
                            poi['heading'] = line[heading_line]
                        except Exception:
                            poi['heading'] = ''
                    else:
                        poi['heading'] = ''

                    points.append(poi)

    def run(self):
        try:
            print('开始进行数据转换......')
            print(self.config)
            date = datetime.datetime.strptime(self.config['date'], "%Y-%m-%d")
            points = []
            ei_1_points = []
            ei_2_points = []
            ei_12_points = []

            # 源文件是float格式
            if self.config['souce'] == 'float':
                df = AnalysisReport.analyze_float_file(self.config['sfile'], date)
                df = df.with_columns(pl.col('gpstime').map_elements(lambda x: convert_gpstime(x) if x is not None else None, skip_nulls=False).alias('time'),
                                     pl.col('dt').map_elements(lambda x: x.strftime('%d%m%y') if x is not None else None, skip_nulls=False).alias('date'),
                                     pl.col('spd').map_elements(lambda x: float(x) * 3.6 / 1.852 if x is not None else None, skip_nulls=False).alias('jie_spd'),
                                     pl.col('spd').alias('ms_spd'))
                # 转化二进制列为普通列
                for col_name in df.columns:
                    dtype = df[col_name].dtype
                    if dtype == pl.Binary:
                        # 先将二进制转换为字符串，然后转换为浮点数
                        df = df.with_columns(pl.col(col_name).cast(float).alias(col_name))
                for row in df.iter_rows(named=True):
                    points.append(dict(row))

            # 源文件是GGA格式
            elif self.config['souce'] == 'gga':
                args = (self.config['sfile'], date)
                # 计算数据生成ploars表格
                df = AnalysisReport.analyze_nmea_file(args)
                df = df.with_columns(pl.col('dt').map_elements(utc_time_to_gps_time).alias('gps_time'),
                                     pl.col('dt').map_elements(lambda x: x.strftime('%d%m%y')).alias('date'),
                                     ((pl.col("spd").cast(pl.Float64) * 3.6) / 1.852).alias('jie_spd'),
                                     pl.col('spd').alias('ms_spd'))
                for row in df.iter_rows(named=True):
                    points.append(dict(row))

            # 源文件是xlx格式
            elif self.config['souce'] == 'xlx':
                # 计算数据生成ploars表格
                df = AnalysisReport.analyze_xlx_file(self.config['sfile'], date)
                df = df.with_columns(pl.col('gpstime').map_elements(convert_gpstime).alias('time'),
                                     pl.col('dt').map_elements(lambda x: x.strftime('%d%m%y')).alias('date'),
                                     ((pl.col("spd").cast(pl.Float64) * 3.6) / 1.852).alias('jie_spd'),
                                     pl.col('spd').alias('ms_spd'),
                                     pl.col('gpstime').alias('gps_time'))
                for row in df.iter_rows(named=True):
                    points.append(dict(row))

            # 源文件是ei_log格式
            elif self.config['souce'] == 'ei_log':
                # 计算数据生成ploars表格
                ei_1_df = AnalysisReport.analyze_ei_log_file(self.config['sfile'], date)['ei_1']
                ei_2_df = AnalysisReport.analyze_ei_log_file(self.config['sfile'], date)['ei_2']
                ei_12_df = AnalysisReport.analyze_ei_log_file(self.config['sfile'], date)['ei_12']
                if not ei_1_df.is_empty():
                    ei_1_df = ei_1_df.with_columns(pl.col('gps_time').map_elements(convert_gpstime).alias('time'),
                                                   pl.col('dt').map_elements(lambda x: x.strftime('%d%m%y')).alias('date'),
                                                   ((pl.col("spd").cast(pl.Float64) * 3.6) / 1.852).alias('jie_spd'),
                                                   pl.col('spd').alias('ms_spd'))
                    for row in ei_1_df.iter_rows(named=True):
                        ei_1_points.append(dict(row))

                if not ei_2_df.is_empty():
                    ei_2_df = ei_2_df.with_columns(pl.col('gps_time').map_elements(convert_gpstime).alias('time'),
                                                   pl.col('dt').map_elements(lambda x: x.strftime('%d%m%y')).alias('date'),
                                                   ((pl.col("spd").cast(pl.Float64) * 3.6) / 1.852).alias('jie_spd'),
                                                   pl.col('spd').alias('ms_spd'))
                    for row in ei_2_df.iter_rows(named=True):
                        ei_2_points.append(dict(row))

                if not ei_12_df.is_empty():
                    ei_12_df = ei_12_df.with_columns(pl.col('gps_time').map_elements(convert_gpstime).alias('time'),
                                                     pl.col('dt').map_elements(lambda x: x.strftime('%d%m%y')).alias('date'),
                                                     ((pl.col("spd").cast(pl.Float64) * 3.6) / 1.852).alias('jie_spd'),
                                                     pl.col('spd').alias('ms_spd'))

                    for row in ei_12_df.iter_rows(named=True):
                        ei_12_points.append(dict(row))

                points = {'ei_1':ei_1_points, 'ei_2':ei_2_points, 'ei_12':ei_12_points}

            elif self.config['souce'] == 'lntlath':
                with open(self.config['sfile'], 'rb') as f:
                    for lno, line in enumerate(f):
                        line = line.decode('utf-8').strip().split(',')
                        latitude = float(line[0])
                        longitude = float(line[1])
                        altitude = float(line[2])
                        poi = {
                            "latitude": latitude,
                            "latitude_direction": 'N' if latitude > 0 else 'S',
                            "longitude": longitude,
                            "longitude_direction": 'E' if longitude > 0 else 'W',
                            "altitude": altitude,
                        }
                        points.append(poi)

            elif self.config['souce'] == 'latlnth':
                with open(self.config['sfile'], 'rb') as f:
                    for lno, line in enumerate(f):
                        line = line.decode('utf-8').strip().split(',')
                        latitude = float(line[1])
                        longitude = float(line[0])
                        altitude = float(line[2])
                        poi = {
                            "latitude": latitude,
                            "latitude_direction": 'N' if latitude > 0 else 'S',
                            "longitude": longitude,
                            "longitude_direction": 'E' if longitude > 0 else 'W',
                            "altitude": altitude,
                        }
                        points.append(poi)

            elif self.config['souce'] == 'Cariad':
                """
                奥迪数据
                """
                self.Cariadread(points)
            else:
                px = parse_ana(self.config['sfile'])
                points.extend(px)

            # 目标文件是float格式
            if self.config['dest'] == 'float':
                to_float_file(points, self.config['dfile'])
            elif self.config['dest'] == 'lntlath':
                to_lntlath_file(points, self.config['dfile'])
            elif self.config['dest'] == 'latlnth':
                to_latlnth_file(points, self.config['dfile'])
            elif self.config['dest'] == 'kml':
                pack_kml(points, self.config['dfile'], self.state, index=self.config['index'])
            elif self.config['dest'] == 'xyz':
                transform_xyz(points, self.config['dfile'])
            # 目标文件是gga格式
            elif self.config['dest'] == 'gga' and self.config['souce'] != 'ei_log':
                to_gga_file(points, self.config['dfile'])
            elif self.config['dest'] == 'gga' and self.config['souce'] == 'ei_log':
                ei_log_to_gga_file(points, self.config['dfile'])
            print('数据转换完成！')
            self.state.emit({'rc': self.config['index'], 'percent': "100%"})
        except Exception as e:
            self.error_signal.emit(str(e))  # 发送错误信息
            self.state.emit({'rc': self.config['index'], 'percent': "失败"})


def parse_rmc(sentence):
    data = sentence.split(',')
    time = data[1]
    latitude = float(data[3])
    longitude = float(data[5])
    speed = float(data[7])
    return time, latitude, longitude, speed
