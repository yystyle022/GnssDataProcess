import datetime
import json
import logging
import os
import queue
import re
import shutil
import tempfile
import time
import uuid
import geopy
import numpy as np
import pymap3d as p3d
import math
import jinja2
import polars as pl
from itertools import chain
import geopy.distance as gdt
from PySide6.QtCore import QThread
from io import BufferedReader, BytesIO
from core.analyze import center_geolocation
from pynmeagps.nmeareader import NMEAReader
from pynmeagps.nmeamessage import NMEAMessage
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import Process, Manager, current_process

# 渲染使用的模板的路径
top_path = os.path.dirname(os.path.abspath(__file__))
top_path = os.path.join(os.path.split(top_path)[0], 'report')
tmplate_env = jinja2.Environment(loader=jinja2.FileSystemLoader(os.path.join(top_path, 'templates')), autoescape=jinja2.select_autoescape())
linematch = re.compile((rb'\$?\w{2}GGA,[\w,.-]*?\*\w+'))
ggamatch = re.compile((rb'\$?\w{2}RMC,[\w,.-]*?\*\w+'))
js_list = [os.path.join(top_path, 'static', 'echarts.min.js'),
           os.path.join(top_path, 'static', 'echarts-gl.min.js'),
           'https://cdn.bootcdn.net/ajax/libs/echarts/5.4.3/echarts.min.js',
           "https://lf6-cdn-tos.bytecdntp.com/cdn/expire-1-M/echarts/5.3.0/echarts.min.js",
           "https://lf3-cdn-tos.bytecdntp.com/cdn/expire-1-M/echarts-gl/2.0.8/echarts-gl.js"
           ]
css_list = [os.path.join(top_path, 'static', 'table.css')]

FLOAT_FIXED_STATES = {
    1: 4,
    2: 2,
    3: 5,
    4: 6
}


def fix_read_lose(f, b):
    canf = re.compile(rb'\$?\w{2}GGA,[\w,.-]*?\*\w+|\$?\w{2}RMC,[\w,.-]*?\*\w+')
    s = b''
    bt = f.read()
    b['byte'] = b'\r\n\r\n'.join(canf.findall(bt))


def rounding(num, n=0):
    """
    功能：优化Python内置的round()函数有时出现四舍六入的问题，实现真正的四舍五入。
    实现原理：当需要四舍五入的小数点后一位是5时，加1变成6，即可顺利利用round()函数，实现真正的四舍五入。
    参数：
        num: 需要四舍五入的数字；
        n: 保留的小数点位数，默认取整。
    """

    num = float(num)
    if '.' in str(num):
        if len(str(num).split('.')[1]) > n and str(num).split('.')[1][n] == '5':
            num += 1 * 10 ** -(n + 1)
    if n:
        return round(num, n)
    else:
        return round(num)


def init_process():
    MANAGER = Manager()
    TASKPUSH = MANAGER.Queue()
    TASKPOP = MANAGER.Queue()

    return TASKPUSH, TASKPOP


class SharedVar:
    pages = {}

    @classmethod
    def init(cls):
        cls.MANAGER = Manager()
        cls.TASKPUSH = cls.MANAGER.Queue()
        cls.TASKPOP = cls.MANAGER.Queue()
        # 用于处理异步的后台进程
        cls.current_background_process = CurrentBackground(taskpush=cls.TASKPUSH, taskpop=cls.TASKPOP)
        # cls.current_background_process.daemon=True
        cls.current_background_process.start()

    @classmethod
    def set_back_process(cls, name, bind):
        setattr(cls, name, bind)

    @classmethod
    def shutdown(cls):
        for name in dir(cls):
            if name.startswith('__'):
                continue
            bind = getattr(cls, name)
            if isinstance(bind, Process):
                bind.terminate()


from functools import wraps


def errorhandler(err):
    """
    Handles errors output by iterator.
    """

    print(f"\nERROR: {err}\n")


class except_clssmeth_handle(object):
    '''
    这个类是为了方便
    '''

    def __init__(self, func, /, *args, **keywords):
        print('初始化')
        self.func = func
        self.args = args
        self.keywords = keywords

    def __call__(self, cls, /, *args, **keywords):
        print('运行', args)
        print('运行', keywords)
        start_time = time.time()
        try:
            result = self.func(cls, *args, **keywords)
        except Exception as e:
            print(f"Exception: {e}")
            raise e
            print(self.func, args, keywords)
            result = args[0]
            template = tmplate_env.get_template('error.html')
            if not os.path.exists(os.path.join(os.getcwd(), 'error')):
                os.mkdir(os.path.join(os.getcwd(), 'error'))
            url = os.path.join(os.getcwd(), 'error', uuid.uuid4().hex + '_error.html')
            with open(url, 'w', encoding='utf-8') as f:
                f.write(template.render(msg=str(e)))
            result['url'] = url
        print("处理完成正常返回", result['url'])
        # 记录处理用的时间
        result['usetime'] = time.time() - start_time
        return result


# wraps
def except_handle(func):
    '''
    这个方法是为了在内置的函数出现错误的时候将出入的参数进行组装一并带出
    这个方法组装了异常信息  并生成异常提示网页 传入url
    sync线程获取到后根据其中的id对对应的信号进行 emit
    最终的效果是界面显示异常提示的信息
    :param func:
    :return:
    '''

    @wraps(func)  # 保留原函数的元数据
    def wrapper(cls, *args, **kwargs):
        # 在方法调用之前执行一些操作
        print("添加异常处理的方法")
        start_time = time.time()
        try:
            result = func(cls, *args, **kwargs)
        except Exception as e:
            print(f"Exception: {e}")
            print(func, args, kwargs)
            result = args[0]
            template = tmplate_env.get_template('error.html')
            if not os.path.exists(os.path.join(os.getcwd(), 'error')):
                os.mkdir(os.path.join(os.getcwd(), 'error'))
            url = os.path.join(os.getcwd(), 'error', uuid.uuid4().hex + '_error.html')
            with open(url, 'w', encoding='utf-8') as f:
                f.write(template.render(msg='检查选择的时间以及数据' + str(e)))
            result['url'] = url
        # 在方法调用之后执行一些操作
        print("处理完成正常返回")
        # 记录处理用的时间
        result['usetime'] = time.time() - start_time
        return result

    return wrapper


class FunctionGroup:
    '''
    所有的数据处理的逻辑
    '''
    run = True

    @classmethod
    def pre_process(cls, config, tmp_dir):
        '''
        预处理
        :param config:
        :return:
        '''
        print('pre_process', config, tmp_dir)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        if os.path.exists(currnet_tmp) and not os.path.exists(os.path.join(currnet_tmp, 'data.mime')):

            '''
            有 预处理任务在运行等待结束
            '''
            while os.path.exists(currnet_tmp) and not os.path.exists(os.path.join(currnet_tmp, 'data.mime')):
                logging.debug("等待")
                logging.debug(currnet_tmp)
                if os.path.exists(os.path.join(tmp_dir, 'data.finished')):
                    return {'code': 0}
                time.sleep(1)
        elif not os.path.exists(currnet_tmp):
            '''
            对数据进行预处理
            '''
            # 根据文件类型进行判断
            func = getattr(FunctionGroup, 'parse_' + config['data_type'] + '_data')
            # msg = parse_float_data(config,tmp_dir)
            # msg = parse_nmea_data(config,tmp_dir)
            if not os.path.exists(currnet_tmp):
                os.makedirs(currnet_tmp)
            msg = func(config, currnet_tmp)
            if msg.get('code', -10) != 0:
                config.update(msg)
                return config
            with open(os.path.join(currnet_tmp, 'data.mime'), 'w') as f:
                f.write(datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        else:

            return {'code': 0}
        if not os.path.exists(os.path.join(top_path, currnet_tmp, 'hml')):
            os.mkdir(os.path.join(top_path, currnet_tmp, 'html'))
        return {'code': 0}

    @staticmethod
    def parse_nmea_data(config, tmp_dir):
        left_time = datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')
        left_time = datetime.date(year=left_time.year, month=left_time.month, day=left_time.day)
        print(f'时间{left_time}')

        with ProcessPoolExecutor(8) as pool:
            for file in chain(config['allfile'], (config['realfile'],)):
                pool.submit(FunctionGroup.parse_nmea_pre, file, left_time, tmp_dir)  # .add_done_callback(lambda x:x.result() )

        return {"code": 0}

    @staticmethod
    def parse_nmea_pre(file, left_time, tmp_dir):
        try:
            is_first = True
            path, filename = os.path.split(file)
            # 设置计算条数
            tmp_dict = {}
            # 这里边只放gga

            with open(file, 'rb') as f, open(os.path.join(tmp_dir, filename), 'w', encoding='utf-8') as wf:
                b = {'byte': b''}
                fix_read_lose(f, b)
                k = BufferedReader(BytesIO(b['byte']))
                # print(k)
                nmr = NMEAReader(k, validate=2, nmeaonly=False, quitonerror=1, errorhandler=errorhandler)
                tmp_sec = datetime.time(hour=0, minute=0, second=0)
                a = None
                for raw, msg in nmr:
                    # print(msg)
                    # a=msg
                    if msg is None or (not hasattr(msg, 'time')) or (not isinstance(msg.time, datetime.time)):
                        continue
                    # print(msg)
                    if msg.msgID == 'RMC' and is_first:
                        # 其中存在日期
                        if isinstance(msg.date, datetime.date) and left_time.strftime('%d-%m-%Y') != msg.date.strftime('%d-%m-%Y'):
                            left_time = msg.date
                    if tmp_dict.get(msg.time) is None:
                        tmp_dict[msg.time] = {msg.msgID: msg}
                    else:
                        # 认为不存在相同的消息
                        # 即聚齐了gga和rmc
                        tmp_dict[msg.time][msg.msgID] = msg

                    if isinstance(msg.time,
                                  datetime.time) and msg.time.minute < tmp_sec.minute and msg.time.second < tmp_sec.second:
                        '''
                        经过了一个小时
                        '''
                        for k in sorted(tmp_dict.keys()):
                            gga = tmp_dict[k].get('GGA')
                            rmc = tmp_dict[k].get('RMC')
                            if rmc is None:
                                rmc = NMEAMessage('GN', 'RMC', 0, time='', date='')
                            if gga is None or rmc is None:
                                continue
                            dt = rmc.date if rmc and isinstance(rmc.date, datetime.date) else left_time
                            # 计算动向速度和北向速度
                            speed = (rmc.spd or 0) * 1.852 / 3.6
                            angle = rmc.cog
                            if angle is None or angle == '':
                                E_speed = ''
                                N_speed = ''
                            else:
                                E_speed = (speed or 0) * math.cos(math.radians(angle))
                                N_speed = (speed or 0) * math.sin(math.radians(angle))
                            wf.write(
                                ','.join(str(i) for i in
                                         (
                                             dt.strftime('%Y-%m-%d'),  # 年月日
                                             k.strftime('%H:%M:%S.%f'),  # 时分秒毫秒
                                             gga.lat,  # 纬度
                                             gga.lon,  # 经度
                                             gga.alt + gga.sep,  # 高度
                                             gga.quality,  # 固定状态
                                             gga.diffAge,  # 差分龄期
                                             gga.numSV,  # 卫星数量
                                             speed,  # 地面速率
                                             rmc.cog,  # 地面航向
                                             str(E_speed),  # 东向速度
                                             str(N_speed),  # 北向速度
                                             '',  # 垂向速度
                                             '',  # 俯仰角
                                             '',  # 横滚角
                                             rmc.cog,  # 航向角
                                         )
                                         ) + '\n'
                            )
                            del tmp_dict[k]

                    # print(msg.time.minute ,tmp_sec.minute , msg.time.second ,tmp_sec.second)
                    tmp_sec = msg.time

                # 把剩余的写入文件

                for k in sorted(tmp_dict.keys()):
                    gga = tmp_dict[k].get('GGA')
                    rmc = tmp_dict[k].get('RMC')
                    if rmc is None:
                        rmc = NMEAMessage('GN', 'RMC', 0, time='', date='')
                    if gga is None or rmc is None:
                        continue
                    dt = rmc.date if rmc and isinstance(rmc.date, datetime.date) else left_time
                    # 计算动向速度和北向速度
                    speed = (rmc.spd or 0) * 1.852 * 1000 / 3600
                    angle = rmc.cog
                    if angle is None or angle == '':
                        E_speed = ''
                        N_speed = ''
                    else:
                        E_speed = (speed or 0) * math.cos(math.radians(angle))
                        N_speed = (speed or 0) * math.sin(math.radians(angle))
                    # print(gga.alt,gga.sep)
                    lli = ','.join(str(i) for i in
                                   (
                                       dt.strftime('%Y-%m-%d'),  # 年月日
                                       k.strftime('%H:%M:%S.%f'),  # 时分秒毫秒
                                       gga.lat,  # 纬度
                                       gga.lon,  # 经度
                                       gga.alt + gga.sep,  # 高度
                                       gga.quality,  # 固定状态
                                       gga.diffAge,  # 差分龄期
                                       gga.numSV,  # 卫星数量
                                       speed,  # 地面速率
                                       rmc.cog,  # 地面航向
                                       str(E_speed),  # 东向速度
                                       str(N_speed),  # 北向速度
                                       '',  # 垂向速度
                                       '',  # 俯仰角
                                       '',  # 横滚角
                                       rmc.cog,  # 航向角
                                   )
                                   ) + '\n'

                    # print(lli)
                    wf.write(
                        lli
                    )
                # print(tmp_dict)

            # shutil.move(os.path.join(tmp_dir, filename) + '.tmp', os.path.join(tmp_dir, filename),copy_function=shutil.copy2)
        except Exception as e:
            print(e)
            raise
            logging.error(e)

    @staticmethod
    def parse_float_data(config, tmp_dir):
        '''
        Time of Week (sec GPS)
        Latitude (deg)
        Longitude (deg)
        Altitude (m WGS-84)
        东向速度Longitudinal Velocity (m/s)
        北向速度Lateral Velocity (m/s)
        垂向速度Vertical Velocity (m/s)
        Roll (deg)
        Pitch (deg)
        Heading (deg)
        :param config:
        :param tmp_dir:
        :return:
        '''
        left_time = datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')
        number = re.compile(rb'-?\d+\.?\d+')
        lx = re.compile(rb"LT:[-.0-9 ]+")
        fullnums = re.compile(rb"[-.0-9 ]+")
        with ProcessPoolExecutor(8) as pool:
            for file in chain(config['allfile'], (config['realfile'],)):
                path, filename = os.path.split(file)
                print(file)
                pool.submit(FunctionGroup.parse_float_pre, path, filename, tmp_dir, file, lx, fullnums, number, left_time)
            # pool.shutdown(wait=True)
            # FunctionGroup.parse_float_pre(path, filename,tmp_dir,file,lx,fullnums,number)

        return {"code": 0}

    @staticmethod
    def parse_float_pre(path, filename, tmp_dir, file, lx, fullnums, number, left_time):
        try:
            with open(file, 'rb') as f, open(os.path.join(tmp_dir, filename) + '.tmp', 'w',
                                             encoding='utf-8') as wf:

                for line in f:
                    lxx = lx.findall(line)
                    # print(lxx)
                    # print(b'\n'.join(lxx))

                    if len(lxx) == 0 and fullnums.fullmatch(line.strip()) is None:
                        continue
                    line = lxx[-1] if len(lxx) else line
                    nums = number.findall(line)

                    if len(nums) < 10:
                        # logging.warning(f"数据格式错误,数据中有未定义的数据{line}")
                        continue
                    nums = [float(i) for i in nums]
                    if len(nums) == 17:
                        fix = nums[14]
                    else:
                        fix = 4
                    # 周内秒
                    nums[0] = datetime.timedelta(seconds=float(nums[0]))

                    hms = nums[0].seconds // 3600, nums[0].seconds % 3600 // 60, nums[0].seconds % 60, nums[
                        0].microseconds // 1000

                    if left_time.weekday() != nums[0].days:
                        left_time = left_time - datetime.timedelta(days=left_time.weekday() - nums[0].days)
                    wf.write(','.join(
                        str(i) for i in
                        (
                            left_time.strftime('%Y-%m-%d'),  # 年月日
                            f"{hms[0]}:{hms[1]}:{hms[2]}.{hms[3]}",  # 时分秒毫秒
                            nums[1],  # 经度
                            nums[2],  # 纬度
                            nums[3],  # 海拔
                            fix,  # 固定状态
                            '',  # 差分龄期
                            '',  # 卫星数量
                            math.sqrt(float(nums[4] ** 2) + nums[5] ** 2),  # 地面速率
                            nums[9],  # 地面航向
                            nums[4],  # 东向速度
                            nums[5],  # 北向速度
                            nums[6],  # 垂向速度
                            nums[7],  # 俯仰角
                            nums[8],  # 横滚角
                            nums[9],  # 航向角
                        )
                    ) + '\n')
            shutil.move(os.path.join(tmp_dir, filename) + '.tmp', os.path.join(tmp_dir, filename),
                        copy_function=shutil.copy2)
        except Exception as e:
            logging.error(e)
            # 处理生成的错误数据

    @classmethod
    @except_handle
    def fix_rate(cls, config, tmp_dir):
        '''
        统计固定率
        :param config:
        :return:
        '''
        results = []
        template = tmplate_env.get_template('fix_page.html')
        msg = cls.pre_process(config, tmp_dir)
        # 解析后的数据存储在 currnet_tmp = os.path.join(tmp_dir,config['fileversion'])
        if msg.get('code') != 0:
            raise Exception(msg)
        print(msg)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        step_datas = []
        dts = set()
        abcd = (0, 0, 0, 0)
        trajectorys = dict()
        for file in config['file_list']:
            _, filename = os.path.split(file)
            file_path = os.path.join(currnet_tmp, filename)
            if os.path.exists(file_path):
                try:
                    data = pl.read_csv(file_path, new_columns=['date', 'time', 'lat', 'lon', 'alt', 'quality', 'diffage', 'numSV', 'spd', 'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
                except pl.exceptions.NoDataError as e:
                    logging.error(e)
                    continue
                except Exception as e:
                    logging.error(e)
                    config.update({"msg": str(e), "code": -1})
                    raise Exception(config)
                # 合并时间
                nd = data.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
                # 转换时间格式
                nd = nd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S%.f")).alias("dt"))
                sort_nd = nd.sort('dt')
                sort_nd = sort_nd.with_columns(pl.col('datetime').str.split('.').apply(lambda x: x[1]).cast(pl.Int32).alias('ms'))
                # sort_nd=sort_nd.filter(pl.col('ms') == 0)
                # 在时间区间内的数据
                select_dt = sort_nd.filter(
                    (sort_nd['dt'] >= datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')) & (
                            sort_nd['dt'] < datetime.datetime.strptime(config['end_time'], '%Y-%m-%d %H:%M:%S') + datetime.timedelta(seconds=1))).filter(
                    pl.col('quality') != 0)
                # 用于显示图表的数据
                # select_dt[['quality', 'datetime']].to_dicts()
                # 用于计算固定率的数据
                sl = select_dt[['datetime', 'quality']]
                sl = sl[['datetime', 'quality']].cast(pl.Utf8).to_numpy().tolist()
                # print(sl)
                # 用于计算轨迹的数据
                ql = select_dt[['lat', 'lon']].to_numpy().tolist()
                abcd = select_dt['lat'].min(), select_dt['lat'].max(), select_dt['lon'].min(), select_dt['lon'].max()
                step_datas.append({'name': filename, 'data': sl})
                trajectorys[filename] = {'data': ql, 'st': sl}
                try:
                    select_dt = select_dt.with_columns(pl.col('datetime').str.split('.').apply(lambda x: x[0] + '.' + str(float('0.' + x[1])).split('.')[1]))
                except pl.exceptions.ComputeError as e:
                    logging.error(e)
                    print(file)
                    continue
                dts.update(select_dt['datetime'].to_list())
                # 计算占比
                grp = select_dt.group_by('quality').count()
                lf = grp.with_columns((pl.col('count') / select_dt.shape[0] * 100).apply(lambda x: rounding(x, 2)).alias('per'))[['quality', 'per']].to_numpy().tolist()
                results.append((filename, lf))
        url = os.path.join(top_path, currnet_tmp, 'html', "fix" + uuid.uuid4().hex + '.html')
        with open(os.path.join(top_path, 'static', 'china.json'), 'r', encoding='utf-8') as f:
            geoJson = json.load(f)

        with open(url, 'w', encoding='utf-8') as f:
            f.write(template.render(step_datas=step_datas, step_xaxis=list(sorted(dts)), trajectorys=trajectorys, js_list=js_list, geoJson=geoJson, abcd=abcd, lf=results))
        config['code'] = 0
        config['url'] = url

        return config

    @classmethod
    @except_handle
    def aging(cls, config, tmp_dir):
        result = {}
        template = tmplate_env.get_template('aging.html')
        proportions = {}
        msg = cls.pre_process(config, tmp_dir)
        # 解析后的数据存储在 currnet_tmp = os.path.join(tmp_dir,config['fileversion'])
        if msg.get('code') != 0:
            raise Exception(msg)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        for file in config['file_list']:
            _, filename = os.path.split(file)
            file_path = os.path.join(currnet_tmp, filename)
            if os.path.exists(file_path):
                try:
                    data = pl.read_csv(
                        file_path, new_columns=['date', 'time', 'lat', 'lon', 'alt',
                                                'quality', 'diffage', 'numSV', 'spd',
                                                'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
                except pl.exceptions.NoDataError as e:
                    logging.error(e)
                    continue
                except Exception as e:
                    logging.error(e)
                    config.update({"msg": str(e), "code": -1})
                    raise Exception(config)
                # 合并时间
                nd = data.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
                # 转换时间格式
                nd = nd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
                sort_nd = nd.sort('dt')

                # 在时间区间内的数据
                select_dt = sort_nd.filter(
                    (sort_nd['dt'] >= datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')) & (
                            sort_nd['dt'] < datetime.datetime.strptime(config['end_time'], '%Y-%m-%d %H:%M:%S') + datetime.timedelta(seconds=1))).filter(
                    (pl.col('quality') == 5) | (pl.col('quality') == 4)
                )
                if select_dt.shape[0] == 0:
                    continue

                result[filename] = select_dt[['datetime', 'diffage']].to_numpy().tolist()
                # select_dt.filter((select_dt['diffage']>2)&(select_dt['diffage']<10)).write_csv(r'F:\tmp\xxx2\cd922a13dbbf479dbd85703e9358adf5\x')
                # select_dt.group_by('diffage').count().write_csv(r'F:\tmp\xxx2\cd922a13dbbf479dbd85703e9358adf5\x1')

                proportions[filename] = {
                    'name': filename,
                    '0s': rounding(select_dt.filter((select_dt['diffage'] < 1)).shape[0] / select_dt.shape[0] * 100, 2),
                    '1s': rounding(select_dt.filter((select_dt['diffage'] >= 1) & (select_dt['diffage'] < 2)).shape[0] / select_dt.shape[0] * 100, 2),
                    '2s': rounding(select_dt.filter((select_dt['diffage'] == 2)).shape[0] / select_dt.shape[0] * 100, 2),
                    '<2s': rounding(select_dt.filter((select_dt['diffage'] > 2) & (select_dt['diffage'] < 10)).shape[0] / select_dt.shape[0] * 100, 2),
                    '10s': rounding(select_dt.filter((select_dt['diffage'] >= 10)).shape[0] / select_dt.shape[0] * 100, 2),
                    'max': select_dt['diffage'].max(),
                }
        # print(result)
        url = os.path.join(currnet_tmp, 'html', "aging" + uuid.uuid4().hex + '.html')
        with open(os.path.join(top_path, 'static', 'china.json'), 'r', encoding='utf-8') as f:
            geoJson = json.load(f)
        with open(url, 'w', encoding='utf-8') as f:
            f.write(template.render(proportions=proportions, js_list=js_list, geoJson=geoJson, result=result))
        config['code'] = 0
        config['url'] = url
        print(url)

        return config

    @classmethod
    @except_handle
    def in_precision(cls, config, tmp_dir):
        '''

        :param config:
        :param tmp_dir:
        :return:
        '''
        results = []  # 最终每个文件各自的结果
        msg = cls.pre_process(config, tmp_dir)
        # 解析后的数据存储在 currnet_tmp = os.path.join(tmp_dir,config['fileversion'])
        if msg.get('code') != 0:
            raise Exception(msg)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        for file in config['file_list']:
            result = []
            enu = []
            # 读取解析完的数据
            _, filename = os.path.split(file)
            file_path = os.path.join(currnet_tmp, filename)
            if os.path.exists(file_path):
                try:
                    data = pl.read_csv(
                        file_path, new_columns=['date', 'time', 'lat', 'lon', 'alt', 'quality', 'diffage', 'numSV', 'spd', 'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
                except pl.exceptions.NoDataError as e:
                    logging.error(e)
                    continue
                except Exception as e:
                    logging.error(e)
                    config.update({"msg": str(e), "code": -1})
                    raise Exception(config)
                nd = data.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
                # 转换时间格式
                nd = nd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
                sort_nd = nd.sort('dt')
                # 在时间区间内的数据
                select_dt = sort_nd.filter(
                    (sort_nd['dt'] >= datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')) & (
                            sort_nd['dt'] < datetime.datetime.strptime(config['end_time'], '%Y-%m-%d %H:%M:%S') + datetime.timedelta(seconds=1)) & (
                        sort_nd['lat'].is_not_null()
                    )
                ).filter(pl.col('quality') != 0)
                points = select_dt[['lat', 'lon', ]].to_numpy().tolist()
                hs = select_dt['alt'].to_list()
                dts = select_dt['datetime'].to_list()
                status = select_dt['quality'].to_list()
                center_latitude, center_longitude = center_geolocation(points)
                # hs_not_null = [h for h in hs if h is not None]
                hv = sum(hs) / len(hs)

                tds = []
                print(datetime.datetime.now())
                for point, h in zip(points, hs):
                    enu.append(p3d.geodetic2enu(*point, h, center_latitude, center_longitude, hv))
                    # enu.append(p3d.geodetic2ecef(*point,h,))

                    distance = geopy.distance.geodesic(point, (center_latitude, center_longitude)).meters
                    tds.append(distance)
                    euclidian_distance = math.sqrt(distance ** 2 + (hv - h) ** 2)
                    ns = geopy.distance.geodesic(point, (center_latitude, point[1])).meters
                    we = geopy.distance.geodesic(point, (point[0], center_longitude)).meters
                    angle = math.degrees(math.atan2(point[0] - center_latitude, point[1] - center_longitude))
                    # 计算角度  将距离和角度放入数组中
                    # 立体三边   斜边        纬度距离  经度距离,高度,角度
                    result.append((round(euclidian_distance * 100, 8), round(distance * 100, 8), round(ns * 100, 8), round(we * 100, 8), angle))
                # print(datetime.datetime.now())
                x = 0
                av = sum(i[0] for i in enu) / len(enu)
                for i in enu:
                    x += (i[0] - av) ** 2
                results.append((
                    filename,
                    result,
                    enu,
                    {
                        'stds': list(np.std(np.array(enu), axis=0)),
                        'rmss': [math.sqrt(sum(i[0] ** 2 for i in enu) / len(enu)),
                                 math.sqrt(sum(i[1] ** 2 for i in enu) / len(enu)),
                                 math.sqrt(sum(i[2] ** 2 for i in enu) / len(enu)),
                                 math.sqrt(sum(i ** 2 for i in tds) / len(tds)),
                                 ]
                        # 'hmin':np.std(list(i[2]for i in enu)),
                    }, dts, status, tds
                ))
        url = os.path.join(currnet_tmp, 'html', "in_precision" + uuid.uuid4().hex + '.html')
        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('in_precision.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=results))

        config['code'] = 0
        config['url'] = url
        print(url)

        return config

    @classmethod
    @except_handle
    def horizontal_precision(cls, config, tmp_dir):
        # -------------------------------------------
        msg = cls.pre_process(config, tmp_dir)
        results = []
        if msg.get('code') != 0:
            raise Exception(msg)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        # //这部分是与老逻辑不同的部分
        _, filename = os.path.split(config['realfile'])
        realpath = os.path.join(currnet_tmp, filename)
        realdata = pl.read_csv(realpath, new_columns=['date', 'time', 'lat', 'lon', 'alt',
                                                      'quality', 'diffage', 'numSV', 'spd',
                                                      'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
        rd = realdata.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
        rd = rd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
        sort_rd = rd.sort('dt')
        # //这部分是与老逻辑不同的部分，读取真值结束
        for file in config['file_list']:
            _, filename = os.path.split(file)
            file_path = os.path.join(currnet_tmp, filename)
            # 这部分代码在每一个子功能内都有需要根据不同的工作目录和逻辑进行修改
            # ----------------------------------------------
            try:
                data = pl.read_csv(
                    file_path, new_columns=['date', 'time', 'lat', 'lon', 'alt',
                                            'quality', 'diffage', 'numSV', 'spd',
                                            'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
            except pl.exceptions.NoDataError as e:
                logging.error(e)
                continue
            except Exception as e:
                logging.error(e)
                config.update({"msg": str(e), "code": -1})
                raise Exception(config)
            # 合并时间
            nd = data.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
            # 转换时间格式
            nd = nd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
            sort_nd = nd.sort('dt')
            # print(set(sort_nd['quality']))
            # 在时间区间内的数据
            select_dt = sort_nd.filter(
                (sort_nd['dt'] >= datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')) & (
                        sort_nd['dt'] < datetime.datetime.strptime(config['end_time'], '%Y-%m-%d %H:%M:%S') + datetime.timedelta(seconds=1))).filter(
                (pl.col('quality').is_in([0]).is_not())
            )

            # print(config['qulity_type'],select_dt.group_by('quality').count())
            # 根据传入的状态值进行筛选 99 代表全选
            if 99 not in config['qulity_type']:
                select_dt = select_dt.filter(select_dt['quality'].is_in(config['qulity_type']))
            # 将其中的空值设置为0
            join_data = select_dt.join(sort_rd, on='dt', how='inner')

            join_data = join_data.filter(
                pl.col('lat_right').is_not_null() & pl.col('lon_right').is_not_null() & pl.col('alt_right').is_not_null() & pl.col('lat').is_not_null()
                & pl.col('lon').is_not_null() & pl.col('alt').is_not_null()
            ).filter(
                pl.col('quality') != 0
            )
            if join_data.shape[0] == 0:
                continue

            # 得出一个dataframe

            jd = join_data[['lat', 'lon', 'alt', 'lat_right', 'lon_right', 'alt_right']].map_rows(lambda x: p3d.geodetic2enu(*x))

            # print(jd)

            # 得出enu [[0,1,2],[0,1,2]] 结构
            enu = jd.to_numpy().tolist()
            # enu = []
            # distance = join_data[['lat', 'lon', 'alt','lat_right', 'lon_right', 'alt_right']].map_rows(lambda x:abs(geopy.distance.geodesic(x[:3],x[3:]).meters))
            # 得出的是 [0,1,2]结构
            # tds=distance.to_series().to_list()
            # ns= join_data[['lat', 'lon', 'alt','lat_right', 'lon_right', 'alt_right']].map_rows(lambda x:abs(geopy.distance.geodesic((x[3],x[4]),(x[3],x[1])).meters))
            # we= join_data[['lat', 'lon', 'alt','lat_right', 'lon_right', 'alt_right']].map_rows(lambda x:abs(geopy.distance.geodesic((x[3],x[4]),(x[0],x[4])).meters))
            # ns = ns.to_series().to_list()
            # we = we.to_series().to_list()
            # angle = join_data[['lat', 'lon', 'alt','lat_right', 'lon_right', 'alt_right']].map_rows(lambda x:math.atan2(x[0] - x[3], x[1] - x[4]))
            # angle.to_series().to_list()
            # result = join_data[['lat', 'lon', 'alt','lat_right', 'lon_right', 'alt_right']].map_rows(cls.euclidian_distance)
            result = join_data[['lat', 'lon', 'alt', 'lat_right', 'lon_right', 'alt_right']].map_rows(cls.euclidian_distance_enu)

            # fmn = pl.concat([join_data,result[['column_0','column_1','column_2','column_3']]],how='horizontal')
            # fmn.write_csv(r'F:\tmp\xxx\路测工具自测样例数据及答案\HP3测试样例数据1hz\测试数据\c.csv')

            stds = [rounding(x, 2) for x in jd.std().to_numpy().tolist()[0]]
            rmss = [
                cls.rms(jd, 'column_0'),
                cls.rms(jd, 'column_1'),
                cls.rms(jd, 'column_2'),
                cls.rms(result, 'column_0')
            ]
            # print(result['column_4'])
            results.append(
                (
                    filename,
                    result['column_4'].to_list(),
                    enu,
                    {'std': stds, 'rmss': rmss},
                    join_data['datetime'].to_list(),
                    join_data['quality'].to_list(),
                    result['column_0'].to_list(),
                )
            )
            # print(join_data.columns)
            # print(select_dt.shape,join_data.shape)
        # ---对应到之前的单线程套多线程的功能  ---

        url = os.path.join(currnet_tmp, 'html', "horizontal_precision" + uuid.uuid4().hex + '.html')
        print(url)

        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('horizontal_precision_page.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=results, qulitys=config['qulity_type']))
        config['code'] = 0
        config['url'] = url
        return config

    @classmethod
    def euclidian_distance(cls, x):
        lat, lon, alt, lat_right, lon_right, alt_right = x
        distance = geopy.distance.geodesic((lat, lon), (lat_right, lon_right)).meters
        return rounding(distance, 3)
        # euclidian_distance = math.sqrt(distance ** 2 + (alt_right - alt) ** 2)
        # # 横向误差
        # ns = abs(geopy.distance.geodesic((x[3], x[4]), (x[3], x[1])).meters)
        # # 纵向误差
        # we = abs(geopy.distance.geodesic((x[3], x[4]), (x[0], x[4])).meters)
        # angle = math.atan2(x[0] - x[3], x[1] - x[4])
        # return (rounding(distance, 4), rounding(ns, 4), rounding(we, 4), rounding(angle, 4), (rounding(euclidian_distance, 4), rounding(distance, 4), rounding(ns, 4), rounding(we, 4), angle))

    @classmethod
    def euclidian_distance_enu(cls, x):
        lat, lon, alt, lat_right, lon_right, alt_right = x
        e, n, u = p3d.geodetic2enu(lat, lon, alt, lat_right, lon_right, alt_right)
        distance = math.sqrt(e ** 2 + n ** 2)
        angle = math.degrees((math.atan2(e, n)))
        return (rounding(distance, 4), rounding(n, 4), rounding(e, 4), rounding(angle, 4), (rounding(distance, 4), rounding(distance, 4), rounding(n, 4), rounding(e, 4), rounding(angle, 4)))

    @classmethod
    def rms(cls, df: pl.DataFrame, column: str):
        try:
            return rounding(np.sqrt(df[column] ** 2).mean(), 2)
        except TypeError as e:
            return np.nan

    @classmethod
    @except_handle
    def high_precision(cls, config, tmp_dir):
        # with open(r'H:\bearer\1','w',encoding='utf-8') as f:
        #     f.write(json.dumps(config))
        #     f.write('\r\n')
        #     f.write(tmp_dir)
        msg = cls.pre_process(config, tmp_dir)
        results = []
        if msg.get('code') != 0:
            raise Exception(msg)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        # //这部分是与老逻辑不同的部分
        _, filename = os.path.split(config['realfile'])
        realpath = os.path.join(currnet_tmp, filename)

        realdata = pl.read_csv(realpath, new_columns=['date', 'time', 'lat', 'lon', 'alt', 'quality', 'diffage', 'numSV', 'spd', 'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'],
                               has_header=False)
        rd = realdata.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))

        rd = rd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
        sort_rd = rd.sort('dt')
        # //这部分是与老逻辑不同的部分，读取真值结束
        for file in config['file_list']:
            logging.info(file)
            _, filename = os.path.split(file)
            file_path = os.path.join(currnet_tmp, filename)
            # 这部分代码在每一个子功能内都有需要根据不同的工作目录和逻辑进行修改
            # ----------------------------------------------
            try:
                data = pl.read_csv(file_path, new_columns=['date', 'time', 'lat', 'lon', 'alt', 'quality', 'diffage', 'numSV', 'spd', 'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
            except pl.exceptions.NoDataError as e:
                logging.error(e)
                continue
            except Exception as e:
                logging.error(e)
                config.update({"msg": str(e), "code": -1})
                raise Exception(config)
            # 合并时间
            nd = data.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
            # 转换时间格式
            nd = nd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
            '''
                     realdata=realdata.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
            realdata=realdata.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
            print(realdata.filter(pl.col("quality").is_in([4, 5])).shape)
            print(realdata.filter(
                (realdata['dt'] >= datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')) & (
                        realdata['dt'] <= datetime.datetime.strptime(config['end_time'], '%Y-%m-%d %H:%M:%S'))).group_by("quality").count())


            '''

            sort_nd = nd.sort('dt')
            # 在时间区间内的数据
            select_dt = sort_nd.filter(
                (sort_nd['dt'] >= datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')) & (
                        sort_nd['dt'] < datetime.datetime.strptime(config['end_time'], '%Y-%m-%d %H:%M:%S') + datetime.timedelta(seconds=1))).filter(pl.col('quality') != 0)

            # 根据传入的状态值进行筛选 99 代表全选
            if 99 not in config['qulity_type']:
                select_dt = select_dt.filter(select_dt['quality'].is_in(config['qulity_type']))
            # 将其中的空值设置为0

            join_data = select_dt.join(sort_rd, on='dt', how='inner')
            # join_data= join_data.filter(pl.col('quality_right')!=0)
            if join_data.shape[0] == 0:
                continue
            print(join_data.shape)
            join_data = join_data.fill_null(0)
            jd = join_data[['lat', 'lon', 'alt', 'lat_right', 'lon_right', 'alt_right']].map_rows(lambda x: p3d.geodetic2enu(*x))

            alt = jd['column_2'].to_list()

            result = join_data[['lat', 'lon', 'alt', 'lat_right', 'lon_right', 'alt_right']].map_rows(
                cls.euclidian_distance)
            join_data = join_data.with_columns((pl.col('alt') - pl.col('alt_right')).abs().alias('alt_diff'))
            # join_data.write_csv(r'F:\tmp\xxx6\cd922a13dbbf479dbd85703e9358adf5\x1')

            # stds = jd.std().to_numpy().tolist()[0]
            rmss = [
                cls.rms(jd, 'column_0'),
                cls.rms(jd, 'column_1'),
                cls.rms(jd, 'column_2'),
                cls.rms(result, 'column_0')
            ]
            '''
            result['column_4'].to_list(),
            result['column_0'].to_list(),

            '''
            # print(type(join_data))
            bba = join_data[['alt_diff', 'datetime', 'quality']]

            # bba.write_csv(r"H:\tmp\n2\\" + filename + '.csv')
            stds = join_data['alt_diff'].std()
            results.append(
                (
                    filename,
                    bba['alt_diff'].to_list(),
                    {'std': [], 'rmss': []},
                    bba['datetime'].to_list(),
                    bba['quality'].to_list(),

                )
            )

            # ---对应到之前的单线程套多线程的功能  ---

        url = os.path.join(currnet_tmp, 'html', "high_precision_page" + uuid.uuid4().hex + '.html')

        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('high_precision_page.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=results, qulitys=config['qulity_type']))
        config['code'] = 0
        config['url'] = url
        return config

    @classmethod
    @except_handle
    def speed_precision(cls, config, tmp_dir):
        msg = cls.pre_process(config, tmp_dir)
        results = []
        if msg.get('code') != 0:
            raise Exception(msg)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        # //这部分是与老逻辑不同的部分
        _, filename = os.path.split(config['realfile'])
        realpath = os.path.join(currnet_tmp, filename)
        realdata = pl.read_csv(realpath, new_columns=['date', 'time', 'lat', 'lon', 'alt', 'quality', 'diffage', 'numSV', 'spd', 'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
        rd = realdata.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
        rd = rd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
        sort_rd = rd.sort('dt')

        # //这部分是与老逻辑不同的部分，读取真值结束
        for file in config['file_list']:
            _, filename = os.path.split(file)
            file_path = os.path.join(currnet_tmp, filename)
            # 这部分代码在每一个子功能内都有需要根据不同的工作目录和逻辑进行修改
            # ----------------------------------------------
            try:
                data = pl.read_csv(file_path, new_columns=['date', 'time', 'lat', 'lon', 'alt', 'quality', 'diffage', 'numSV', 'spd', 'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
                # print(set(data['ev']),file_path)
                # data=data.with_columns(pl.col('ev').cast(pl.Float32).fill_nan(0).fill_null(0))
                # data=data.with_columns(pl.col('nv').cast(pl.Float32).fill_nan(0).fill_null(0))

            except pl.exceptions.NoDataError as e:
                logging.error(e)
                continue
            except Exception as e:
                logging.error(e)
                config.update({"msg": str(e), "code": -1})
                raise Exception(config)
            # 合并时间
            nd = data.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
            # 转换时间格式
            nd = nd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
            sort_nd = nd.sort('dt')
            # 在时间区间内的数据
            select_dt = sort_nd.filter(
                (sort_nd['dt'] >= datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')) & (
                        sort_nd['dt'] < datetime.datetime.strptime(config['end_time'], '%Y-%m-%d %H:%M:%S') + datetime.timedelta(seconds=1))).filter(
                pl.col('quality') != 0
            )
            if select_dt.shape[0] == 0:
                continue

            # 根据传入的状态值进行筛选 99 代表全选
            if 99 not in config['qulity_type']:
                select_dt = select_dt.filter(select_dt['quality'].is_in(config['qulity_type']))

            rd = realdata.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))

            rd = rd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
            df = select_dt.join(rd, on='dt', how='inner')
            if df.shape[0] == 0:
                continue
            df = df.filter(pl.col('spd') > float(config['speed']))
            # df = df.with_columns((pl.col('ev')-pl.col('ev_right')).abs().alias('ev_diff'))
            # df = df.with_columns((pl.col('nv')-pl.col('nv_right')).abs().alias('nv_diff'))
            df = df.with_columns((pl.col('spd') - pl.col('spd_right')).abs().alias('spd_diff'))

            # df.write_csv(os.path.join(r'F:\tmp\xxx9\cd922a13dbbf479dbd85703e9358adf5\html',os.path.split(file)[-1]+'.csv'))

            results.append([filename,
                            (),
                            df['datetime'].to_list(),
                            df['quality'].to_list(),
                            (df['spd_diff'].to_list(), [], [])
                            ])
        url = os.path.join(currnet_tmp, 'html', "speed_precision_page" + uuid.uuid4().hex + '.html')
        print(url)

        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('speed_precision_page.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=results, qulitys=config['qulity_type']))
        config['code'] = 0
        config['url'] = url

        return config

    @classmethod
    def steady_precision_of_course(cls, config, tmp_dir):
        msg = cls.pre_process(config, tmp_dir)
        results = []
        if msg.get('code') != 0:
            raise Exception(msg)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        # //这部分是与老逻辑不同的部分
        _, filename = os.path.split(config['realfile'])
        realpath = os.path.join(currnet_tmp, filename)
        realdata = pl.read_csv(realpath, new_columns=['date', 'time', 'lat', 'lon', 'alt', 'quality', 'diffage', 'numSV', 'spd', 'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
        rd = realdata.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
        rd = rd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
        sort_rd = rd.sort('dt')
        # //这部分是与老逻辑不同的部分，读取真值结束
        for file in config['file_list']:
            _, filename = os.path.split(file)
            file_path = os.path.join(currnet_tmp, filename)
            # 这部分代码在每一个子功能内都有需要根据不同的工作目录和逻辑进行修改
            # ----------------------------------------------
            try:
                data = pl.read_csv(
                    file_path, new_columns=['date', 'time', 'lat', 'lon', 'alt', 'quality', 'diffage', 'numSV', 'spd', 'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
                data = data.with_columns(pl.col('spd').fill_null(0).fill_nan(0))
            except pl.exceptions.NoDataError as e:
                logging.error(e)
                continue
            except Exception as e:
                logging.error(e)
                config.update({"msg": str(e), "code": -1})
                raise Exception(config)
            # 合并时间
            nd = data.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
            # 转换时间格式
            nd = nd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
            sort_nd = nd.sort('dt')
            # 在时间区间内的数据
            # print(sort_nd.shape)
            select_dt = sort_nd.filter(
                (sort_nd['dt'] >= datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')) & (
                        sort_nd['dt'] < datetime.datetime.strptime(config['end_time'], '%Y-%m-%d %H:%M:%S') + datetime.timedelta(seconds=1))).filter(
                pl.col('quality') != 0
            ).filter(pl.col('spd') > float(config['speed']))
            # print(select_dt.shape)

            # 根据传入的状态值进行筛选 99 代表全选
            if 99 not in config['qulity_type']:
                select_dt = select_dt.filter(select_dt['quality'].is_in(config['qulity_type']))
            if select_dt.shape[0] == 0:
                continue
            # 将其中的空值设置为0
            join_data = select_dt.join(sort_rd, on='dt', how='inner')
            # join_data = join_data.fill_null(0)
            join_data = join_data.with_columns(pl.col('yaw').cast(pl.Float32), pl.col('yaw_right').cast(pl.Float32))
            join_data = join_data.filter(pl.col('yaw').is_not_null(), pl.col('yaw_right').is_not_null())

            if join_data.shape[0] == 0:
                continue
            # n = join_data['yaw'] - join_data['yaw_right']
            # nn = 360 - abs(n)
            data = join_data.with_columns(abs(pl.col("yaw") - pl.col("yaw_right")).alias("a_b"))
            data = data.with_columns(abs(360 - pl.col("a_b")).alias("aa_b"))
            # data.write_csv(os.path.join(r'F:\tmp\xxx9\cd922a13dbbf479dbd85703e9358adf5\html', os.path.split(file)[-1] + '.csv'))
            n = data[['a_b', 'aa_b']].min_horizontal()
            # print(n)
            stds = n.std()
            # print(n)
            try:
                rmms = cls.rms(pl.DataFrame(n), 'min')
            except Exception as e:
                print(join_data)
            # print(stds,rmms)
            results.append(
                (
                    filename,
                    n.to_list(),
                    {'std': stds, 'rmss': rmms},
                    join_data['datetime'].to_list(),
                    join_data['quality'].to_list(),

                )
            )
        url = os.path.join(currnet_tmp, 'html', "steady_precision_of_course" + uuid.uuid4().hex + '.html')
        print(url)

        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('steady_precision_of_course.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=results, qulitys=config['qulity_type']))
        config['code'] = 0
        config['url'] = url
        return config

    @classmethod
    @except_handle
    def orientation_precision(cls, config, tmp_dir):
        '''
        俯仰和横滚
        :param config:
        :param tmp_dir:
        :return:
        '''

        msg = cls.pre_process(config, tmp_dir)
        results = []
        if msg.get('code') != 0:
            raise Exception(msg)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        # //这部分是与老逻辑不同的部分
        _, filename = os.path.split(config['realfile'])
        realpath = os.path.join(currnet_tmp, filename)
        realdata = pl.read_csv(realpath, new_columns=['date', 'time', 'lat', 'lon', 'alt',
                                                      'quality', 'diffage', 'numSV', 'spd',
                                                      'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'],
                               has_header=False)
        rd = realdata.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
        rd = rd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
        rd = rd.with_columns(pl.col('spd').fill_null(0).fill_nan(0))
        sort_rd = rd.sort('dt')
        # //这部分是与老逻辑不同的部分，读取真值结束
        for file in config['file_list']:
            _, filename = os.path.split(file)
            file_path = os.path.join(currnet_tmp, filename)
            # 这部分代码在每一个子功能内都有需要根据不同的工作目录和逻辑进行修改
            # ----------------------------------------------
            try:
                data = pl.read_csv(
                    file_path, new_columns=['date', 'time', 'lat', 'lon', 'alt',
                                            'quality', 'diffage', 'numSV', 'spd',
                                            'cog', 'ev', 'nv', 'dv', 'pitch', 'roll', 'yaw'], has_header=False)
                data = data.with_columns(pl.col('spd').fill_null(0).fill_nan(0))
            except pl.exceptions.NoDataError as e:
                logging.error(e)
                continue
            except Exception as e:
                logging.error(e)
                config.update({"msg": str(e), "code": -1})
                raise Exception(config)
            # 合并时间
            nd = data.with_columns((pl.col('date') + ' ' + pl.col('time')).alias('datetime'))
            # 转换时间格式
            nd = nd.with_columns((pl.col('datetime').str.to_datetime(format="%Y-%m-%d %H:%M:%S.%f")).alias("dt"))
            sort_nd = nd.sort('dt')
            # 在时间区间内的数据

            select_dt = sort_nd.filter(
                (sort_nd['dt'] >= datetime.datetime.strptime(config['start_time'], '%Y-%m-%d %H:%M:%S')) & (
                        sort_nd['dt'] <= datetime.datetime.strptime(config['end_time'], '%Y-%m-%d %H:%M:%S') + datetime.timedelta(seconds=1))
            ).filter(pl.col('quality') != 0).filter(pl.col('spd') > float(config['speed'])).filter(pl.col('pitch').is_not_null()).filter(pl.col('roll').is_not_null())
            print(select_dt.shape, config['speed'])
            if select_dt.shape[0] == 0:
                continue
            results.append(
                (
                    filename,
                    {
                        'pitch': (select_dt['pitch'].to_list(), [data['pitch'].std(), cls.rms(select_dt, 'pitch')]),
                        'roll': (select_dt['roll'].to_list(), [data['roll'].std(), cls.rms(select_dt, 'roll')]),
                    },
                    select_dt['datetime'].to_list(),

                )
            )
        url = os.path.join(currnet_tmp, 'html', "orientation_precision_page" + uuid.uuid4().hex + '.html')
        print(url)

        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('orientation_precision_page.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=results, qulitys=config['qulity_type']))
        config['code'] = 0
        config['url'] = url
        return config

    @classmethod
    @except_handle
    def recovery_time(cls, config, tmp_dir):
        msg = cls.pre_process(config, tmp_dir)
        results = []
        if msg.get('code') != 0:
            raise Exception(msg)
        currnet_tmp = os.path.join(tmp_dir, config['fileversion'])
        locktime = int(config['interval'])
        for file in config['file_list']:
            table = []
            xdata = []
            with open(file, 'rb') as f:
                flag = {'4': 0, 'time': None, 'timedel': None}
                left = ''
                right = ''
                while left is not None or right is not None:
                    # 查找失锁的输出
                    left = None
                    while left is None:
                        line = f.readline()
                        if line == b'':
                            break
                        line = linematch.search(line)
                        if line:
                            line = line.group().decode().split(',')
                            if line[6] not in ['1', '4', '2', '5']:
                                # 找到失锁的位置
                                x = line[1]

                                while True:
                                    line = f.readline()
                                    if line == b'':
                                        break
                                    line = linematch.search(line)
                                    if line:
                                        line = line.group().decode().split(',')
                                        if line[6] in ['1', '4', '2', '5']:
                                            left = line
                                            # print(line)
                                            break
                                if left:
                                    x = datetime.timedelta(hours=int(x[:2]), minutes=int(x[2:4]),
                                                           seconds=int(x[4:6]),
                                                           milliseconds=int(x[-2:])).total_seconds()
                                    y = datetime.timedelta(hours=int(left[1][:2]), minutes=int(left[1][2:4]),
                                                           seconds=int(left[1][4:6]),
                                                           milliseconds=int(left[1][-2:])).total_seconds()
                                    if y - x < locktime:
                                        left = None

                    right = None
                    # 寻找第一包有输出状态的时间
                    while left and right is None:
                        line = f.readline()
                        if line == b'':
                            break
                        line = linematch.search(line)
                        if line:
                            line = line.group().decode().split(',')

                            if line[6] == '4':
                                right = line
                                # print('**',right)
                                break

                    if right:
                        # 找到了失锁的输出
                        # print('*',left)
                        # print(right)
                        x = datetime.timedelta(hours=int(right[1][:2]), minutes=int(right[1][2:4]), seconds=int(right[1][4:6]), milliseconds=int(right[1][-2:])).total_seconds()
                        y = datetime.timedelta(hours=int(left[1][:2]), minutes=int(left[1][2:4]), seconds=int(left[1][4:6]), milliseconds=int(left[1][-2:])).total_seconds()
                        # print(left[1],right[1],x-y)
                        table.append((left[1], right[1], x - y))

                results.append((os.path.split(file)[-1], table))
        url = os.path.join(currnet_tmp, 'html', "lock_and_reset" + uuid.uuid4().hex + '.html')
        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('lock_and_reset.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=results))
        config['code'] = 0
        config['url'] = url
        print(url)
        return config


class CurrentBackground(Process):
    def __init__(self, parent=None, taskpush=None, taskpop=None):
        super().__init__()
        # 任务下发
        self.taskpush = taskpush
        # 结果返回
        self.taskpop = taskpop

    def run(self):
        '''
        task {'func':'f','args':[],'kwargs':{},'id':xxxx}
        :return:
        '''
        logging.info(f'后台进程启动:{current_process().name, current_process().pid, current_process()}')
        pool = ProcessPoolExecutor(max_workers=os.cpu_count())
        # pool=ThreadPoolExecutor(max_workers=os.cpu_count())
        self.pool = pool
        ttop = os.path.split(os.path.abspath(os.path.dirname(__file__)))[0]

        with tempfile.TemporaryDirectory(dir=ttop) as tmp_dir:
            self.tmp_dir = tmp_dir
            logging.info(f'后台进程工作目录:{self.tmp_dir}')
            while FunctionGroup.run:
                try:
                    task = self.taskpush.get(timeout=1)
                except queue.Empty:
                    # logging.debug(f"{current_process()},后台持续运行")
                    continue

                if task is None:
                    # 标志位改为FALSE所有依赖这个标志位的循环在下一次循环时结束
                    FunctionGroup.run = False
                    break
                # 接收到任务后先进行预处理将文件及对应的数据处理到临时文件夹下

                # 进行脚本匹配，找到后执行
                self.select_script(task, tmp_dir)

    def select_script(self, task, tmp_dir):
        '''

        :param task:
            任务类型 : task['xid']
            数据分析界面id: task['wig_id']
            处理的文件版本: task['fileversion']
            数据类型: task['data_type']
            速度: task['speed']
            时间区间: task['start_time'] task['end_time']
            文件列表: task['file_list']
            真值:    task['realfile']
            运行目录: task['top_path']
            显示结果的窗口 task['page_id']
            全部可能用到的文件 task['allfile']
        :return:
        '''
        pool = self.pool
        print('task', task)
        print('task', task.get('wig_id'))
        cutmp = os.path.join(tmp_dir, task['wig_id'])
        if not os.path.exists(os.path.join(tmp_dir, task['wig_id'])):  # 对应的临时目录
            os.mkdir(cutmp)
        if hasattr(FunctionGroup, task['func']):
            func = getattr(FunctionGroup, task['func'])
            pre = pool.submit(func, task, cutmp)
            pre.add_done_callback(self.finished)
        else:
            # 返回信息在前台提示
            ...

    def finished(self, r):

        result = r.result()
        self.taskpop.put(result)

        # self.taskpush.put(r.result)


class SyncCurrentBackground(QThread):
    '''
    使用 satattr 给该线程设置一个信号
    '''

    def __init__(self, taskpush, taskpop, parent=None):
        super().__init__()
        self.taskpush = taskpush
        self.taskpop = taskpop

    def run(self):
        '''
        获取到返回的结果
        :return:
        '''
        while True:
            task = self.taskpop.get()
            print('返回', task)
            if task is None:
                continue
            _id = task.get('viewid')
            print(task)
            print(SharedVar.pages)
            if SharedVar.pages.get(_id):
                view_mess = SharedVar.pages[_id]['Signal']
                view_mess.emit(task)
                print("fan")


if __name__ == '__main__':
    logging.basicConfig(format='%(asctime)s - %(filename)s - %(funcName)s - %(levelname)s - %(lineno)d - %(message)s', level=getattr(logging, 'DEBUG'))
    # msg = FunctionGroup.aging(config, r'H:\tmp\d2')
    # msg = FunctionGroup.high_precision(config, p)

    # msg = FunctionGroup.horizontal_precision(config, r'H:\tmp\d2')
    # msg = FunctionGroup.high_precision(config, r'H:\tmp\d2')
    # msg = FunctionGroup.speed_precision(config, r'H:\tmp\d3')
    # msg = FunctionGroup.steady_precision_of_course(config, r'H:\tmp\d3')
    # msg = FunctionGroup.orientation_precision(config, r'H:\tmp\d3')
    # msg = FunctionGroup.recovery_time(config, r'H:\tmp\d3')
    # msg = FunctionGroup.fix_rate(config1, r'H:\tmp\d3')

    left_time = datetime.datetime.strptime('2023-02-14 14:23:00', '%Y-%m-%d %H:%M:%S')
    # FunctionGroup.parse_nmea_pre(r'F:\tmp\xxx\220-龙竹LG69T组合导航-六分生产-GNSS2-8005.txt',left_time,r'F:\tmp\xxx8')
    # exit()
    # FunctionGroup.parse_nmea_data(config,r'C:\Users\xiesibo\PycharmProjects\ComprehensiveTesting\tmpgyvuk8tt\sq')
    config = {'wig_id': 'dataanayed92e5d281584660adb75c691cdf234f',
              'data_type': 'nmea', 'speed': '-1',
              # 'start_time': '2023-10-14 03:25:00',
              # 'end_time': '2023-10-14 04:43:00',
              'start_time': '2023-02-03 00:25:00',
              'end_time': '2024-10-14 04:43:00',
              'file_list': [r'F:\tmp\xxx\路测工具自测样例数据及答案\HP3测试样例数据1hz\测试数据\208-UB982-六分生产2.9-GRECJ2-8005.txt'],
              # 'realfile': r'J:\新建文件夹\DATA_0018\浮点数真值.txt',
              'realfile': r'H:\tmp\测试数据\真值.txt',
              'top_path': 'C:\\Users\\xiesibo\\PycharmProjects\\ComprehensiveTesting\\gui_mainwindow',
              'fileversion': 'cd922a13dbbf479dbd85703e9358adf5', 'allfile': [r'F:\tmp\xxx\路测工具自测样例数据及答案\HP3测试样例数据1hz\测试数据\208-UB982-六分生产2.9-GRECJ2-8005.txt'],
              'func': 'horizontal_precision',
              'qulity_type': [4],  # [99,4,1,2,5,6],#[4],#
              'viewid': 'horizontal_precision_1b722efb500547s779f761956ffe9d446'}
    # FunctionGroup.speed_precision(config,r'F:\tmp\xxx1')
    # FunctionGroup.aging(config,r'F:\tmp\xxx2')
    # FunctionGroup.horizontal_precision(config,r'F:\tmp\xxx2')
    p = r'J:\新建文件夹\DATA_0018'
    p = r'H:\tmp\测试数据'
    s = [os.path.join(p, j) for j in os.listdir(p) if j != '真值.txt']
    config['file_list'] = s
    config['allfile'] = s
    # FunctionGroup.horizontal_precision(config,r'F:\tmp\xxx18')
    # FunctionGroup.fix_rate(config,r'F:\tmp\xxx18')
    # FunctionGroup.high_precision(config,r'F:\tmp\xxx8')
    FunctionGroup.steady_precision_of_course(config, r'F:\tmp\xxx11')
    # FunctionGroup.parse_nmea_pre(
    #     r'F:\tmp\数据处理\201-UB982-六分生产-GRECJ2-8005.txt',
    #     left_time, r'F:\tmp\xxx8')
    '''
    7261
    4 7119
    2 1
    1 5
    5 12
    6 484

    '''
