import datetime
import json
import logging
import math
import operator
import os
import re
import tempfile
import geopy
import jinja2
import numpy as np
import geopy.distance as gdt
import pymap3d as p3d
from core.utils import dmm2ddd
from functools import reduce
from PySide6.QtCore import QThread, Signal
from math import cos, sin, atan2, sqrt, radians, degrees
from concurrent.futures import ThreadPoolExecutor, as_completed

folder = tempfile.TemporaryDirectory()
# 渲染使用的模板的路径
top_path = os.path.dirname(os.path.abspath(__file__))
top_path = os.path.join(os.path.split(top_path)[0], 'report')
tmplate_env = jinja2.Environment(loader=jinja2.FileSystemLoader(os.path.join(top_path, 'templates')), autoescape=jinja2.select_autoescape())
linematch = re.compile((rb'\$?\w{2}GGA,[\w,.-]*?\*\w+'))
js_list = [
    os.path.join(top_path, 'static', 'echarts.min.js'),
    os.path.join(top_path, 'static', 'echarts-gl.min.js'),
    'https://cdn.bootcdn.net/ajax/libs/echarts/5.4.3/echarts.min.js',
    "https://lf6-cdn-tos.bytecdntp.com/cdn/expire-1-M/echarts/5.3.0/echarts.min.js",
    "https://lf3-cdn-tos.bytecdntp.com/cdn/expire-1-M/echarts-gl/2.0.8/echarts-gl.js",
]
css_list = [os.path.join(top_path, 'static', 'table.css')]


def read_data2serise(files, top_path, **kwargs):
    l, r = kwargs.get('l', 0), kwargs.get('r', 1000000000)
    pool = ThreadPoolExecutor(8)
    works = []
    for file in files:
        works.append(pool.submit(transform_fix_data, file, l, r))
    pool.shutdown(wait=True)
    template = tmplate_env.get_template('line_step.html')
    step_datas = []
    dts = set()
    trajectorys = dict()
    for i in as_completed(works):
        name, ql, sl, dt = i.result()
        step_datas.append({'name': name, 'data': sl})
        dts.update(dt)
        trajectorys[name] = {'data': ql, 'st': sl}
    url = os.path.join(top_path, 'html', "line_step" + '.html')
    with open(os.path.join(top_path, 'static', 'china.json'), 'r', encoding='utf-8') as f:
        geoJson = json.load(f)
    with open(url, 'w', encoding='utf-8') as f:
        f.write(template.render(step_datas=step_datas, step_xaxis=list(sorted(dts)), trajectorys=trajectorys, js_list=js_list, geoJson=geoJson))
    return url


def transform_fix_data(file, l, r):
    linematch = re.compile(rb'\$?\w{2}GGA,[\w,.-]*?\*\w+')

    ql = list()
    sl = list()
    dt = list()
    states = list()

    # group=dict()
    with open(file, 'rb') as f:
        for line in f:
            m = linematch.search(line)
            if m:
                # print(m.group(0))
                line = line.split(b',')
                if line[2] and float(line[1]) >= l and float(line[1]) <= r:
                    # if not group.get(line[6].decode()):
                    #
                    #     group[line[6].decode()] = []
                    # xp = group[line[6].decode()]
                    # xp.append(dmm2ddd(line[4],1))
                    # xp.append(dmm2ddd(line[2]))
                    ql.append((dmm2ddd(line[2]), dmm2ddd(line[4], 1)))
                    sl.append((str(float(line[1])), int(line[6])))
                    dt.append(sl[-1][0])  # 时间
                    # states.append(int(line[6]))

    print(ql, sl, dt)
    return os.path.split(file)[-1], ql, sl, dt  # ,states


class CalculationThread(QThread):
    result_ready = Signal(str)

    def __init__(self, paths, func, top_path, l=None, r=None):
        super().__init__()
        self.data = paths
        self.func = func
        self.top_path = top_path
        self.l = l
        self.r = r

    def run(self):
        result = self.func(self.data, self.top_path, l=self.l, r=self.r)
        self.result_ready.emit(result)


def leach(file, config, top_path):
    linematch = re.compile(rb'\$?\w{2}GGA,[\w,.-]*?\*\w+')
    conditions = []
    for item in config['type']:
        if item != '':
            conditions.append(re.compile(rb'\$?\w{2}' + item.encode() + rb',[\w,.-]*?\*\w+'))
    if len(conditions) == 0:
        conditions.append(re.compile(rb'\$?\w*' + rb',[\w,.-]*?\*\w+'))

    l = float(config['time'][0])
    r = float(config['time'][1])

    w = False
    with open(file, 'rb') as f, open(top_path, 'wb') as wf:
        en = 0
        for line in f:

            if linematch.search(line):
                try:
                    t = float(linematch.search(line).group().split(b',')[1] or 1)
                except Exception as e:
                    print(en, f.tell(), e, line)
                    continue
                en += 1

                w = t >= l and t <= r

            if w:
                # print(line)
                for condition in conditions:
                    # print(condition)
                    if condition.search(line):
                        wf.write(condition.search(line).group())
                        # print(condition.search(line))

                        wf.write(b'\r\n')

    return file


class leachThread(QThread):
    result_ready = Signal(str)

    def __init__(self, paths):
        super().__init__()
        self.data = paths

    def run(self):
        pool = ThreadPoolExecutor(8)
        ts = []
        for item in self.data:
            x = pool.submit(leach, *item)
            x.add_done_callback(lambda x: self.result_ready.emit(x.result()))
        pool.shutdown(wait=True)


def merge_data(paths, gp, top_path, state_merge, uid):
    l = float(gp['time'][0])
    r = float(gp['time'][1])
    linematch = re.compile(rb'\$?\w{2}GGA,[\w,.-]*?\*\w+')
    conditions = []
    _w = False
    for item in gp['type']:
        conditions.append(re.compile(rb'\$?\w{2}' + item.encode() + rb',[\w,.-]*?\*\w+'))

    if len(gp['type']) == 0:
        conditions.append(re.compile(rb'.*'))
        _w = True
    with open(top_path, 'wb') as wf:
        logging.info(paths)
        print(paths)
        for item in paths:

            with open(item, 'rb') as f:
                w = _w
                for line in f:
                    if linematch.search(line):
                        t = float(linematch.search(line).group().split(b',')[1] or 1)
                        w = (t >= l and t <= r) or gp['binary']

                    if w:
                        for condition in conditions:
                            if condition.match(line):
                                wf.write(condition.match(line).group())

                                wf.write(b'\r\n')
            state_merge.emit([item, top_path, uid])


def longest_common_prefix(strs):
    if not strs:
        return ""

    prefix = strs[0]
    for i in range(1, len(strs)):
        while strs[i].find(prefix) != 0:
            prefix = prefix[:-1]
            if not prefix:
                return ""

    return prefix


def longest_common_mult(strs):
    """
    找出最大的重复子字符串
    :param strs:
    :return:
    """
    if not strs:
        return ""

    str1 = strs[0]
    for str2 in strs[1:]:
        maxSub = 0
        maxSubString = ""
        str1_len = len(str1)
        str2_len = len(str2)

        for i in range(str1_len):
            str1_pos = i
            for j in range(str2_len):
                str2_pos = j
                str1_pos = i
                if str1[str1_pos] != str2[str2_pos]:
                    continue
                else:
                    while (str1_pos < str1_len) and (str2_pos < str2_len):
                        if str1[str1_pos] == str2[str2_pos]:
                            str1_pos = str1_pos + 1
                            str2_pos = str2_pos + 1
                        else:
                            break

                    sub_len = str2_pos - j
                    if maxSub < sub_len:
                        maxSub = sub_len
                        maxSubString = str2[j:str2_pos]
        str1 = maxSubString

    return str1


class MergeThread(QThread):
    state_merge = Signal(list)

    def __init__(self, paths, gp):
        super().__init__()
        self.data = paths
        self.gp = gp
        print(',', paths, gp)

    def run(self):

        targets = {}

        for item in sorted(self.data, key=lambda x: (x, os.path.getmtime(x))):
            if self.gp['folder']:
                """文件夹模式"""
                k, v = os.path.split(item)
                pp = k

            elif self.gp['4name']:
                """文件模式"""
                pp, v = os.path.split(item)
                k = v.split('_')[1].split('-')[0]
            else:

                k = pp = self.data[0]
            if k not in targets:
                targets[k] = {'ps': [], 'to': pp + '.merge'}
            targets[k]['ps'].append(item)
        if not self.gp['folder']:
            for k, v in targets.items():
                v['to'] = os.path.join(os.path.split(v['ps'][0])[0], longest_common_mult(v['ps']).split('.')[0] + '_合并.txt')
        pool = ThreadPoolExecutor(8)
        for i in targets:
            x = pool.submit(merge_data, targets[i]['ps'], self.gp, targets[i]['to'], self.state_merge, uid=self.gp['uid']).add_done_callback(lambda x: x.result())
            # x.add_done_callback(lambda x: self.state_merge.emit(x.result()))
        pool.shutdown(wait=True)


def extract_aging(file, l, r):
    linematch = re.compile(rb'\$?\w{2}GGA,[\w,.-]*?\*\w+')
    aging = []
    name = os.path.split(file)[-1]
    with open(file, 'rb') as f:
        for line in f:
            if linematch.search(line):
                line = linematch.search(line).group().decode().split(',')
                t = float(line[1] or -2)
                if t >= l and t <= r and line[-2] != '':
                    age = float(line[-2])
                    aging.append((line[1], age))
    arr = np.array(list(i[1] for i in aging))
    arrl = len(arr)
    proportion = {'name': name, '1s': np.sum(arr <= 1) / arrl * 100, '2s': np.sum(arr == 2) / arrl * 100, '<2s': np.sum(np.logical_and(arr > 2, arr < 10)) / arrl * 100, '10s': np.sum(arr >= 10) / arrl * 100, 'max': np.max(arr)}
    return aging, name, proportion


class AgingThread(QThread):
    result_ready = Signal(str)

    def __init__(self, paths, l, r):
        super().__init__()
        self.data = paths
        self.l = l
        self.r = r

    def run(self):

        tasks = []
        pool = ThreadPoolExecutor(8)
        for item in self.data:
            x = pool.submit(extract_aging, item, self.l, self.r)
            tasks.append(x)
        pool.shutdown()
        url = os.path.join(top_path, 'html', "aging" + '.html')
        with open(url, 'w', encoding='utf-8') as wf:
            result = dict()
            proportions = dict()
            for x in tasks:
                aging, name, proportion = x.result()
                result[name] = aging
                proportions[name] = proportion
            template = tmplate_env.get_template('aging.html')
            wf.write(template.render(result=result, js_list=js_list, css_list=css_list, proportions=proportions))
            self.css_list = css_list
        self.result_ready.emit(url)


class in_precision_Thread(QThread):
    result_ready = Signal(str)

    def __init__(self, paths, l, r):
        super().__init__()

        self.data = paths
        self.l = l
        self.r = r

    def run(self):
        task = []
        pool = ThreadPoolExecutor(8)
        work = list()
        for item in self.data:
            x = pool.submit(self.in_precision_work, item, self.l, self.r)
            task.append(x)
        pool.shutdown()
        for x in task:
            work.append(x.result())
        url = os.path.join(top_path, 'html', "in_precision" + '.html')
        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('in_precision.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=work))

        self.result_ready.emit(url)

    def in_precision_work(self, file, l, r):
        linematch = re.compile(rb'\$?\w{2}GGA,[\w,.-]*?\*\w+')
        points = []
        result = []
        enu = []
        hs = []
        dts = []
        status = []
        with open(file, 'rb') as f:
            for line in f:
                if linematch.search(line):
                    line = linematch.search(line).group().decode().split(',')
                    t = float(line[1] or -2)
                    if t >= l and t <= r and line[2] != '':
                        lat, lng = float(dmm2ddd(line[2])), float(dmm2ddd(line[4], 1))
                        h = float(line[9])
                        # gdt.distance((lat,lng),points[-1])
                        points.append((lat, lng))
                        hs.append(float(h))
                        dts.append(line[1])
                        status.append(int(line[6]))
                        # print(lat,lng,h)
                        # print(p3d.geodetic2ecef(lat,lng,h,deg=True))
        tds = []
        # 计算经纬度的平均值
        if len(points) > 1:
            # 这是计算的平均值得经纬度
            center_latitude, center_longitude = avg_geolocation(points)
            # print(center_latitude,center_longitude)
            center_latitude, center_longitude = center_geolocation(points)
            # print(center_latitude,center_longitude)
            hv = sum(hs) / len(hs)

            # 根据计算出来的经纬度计算各个点之间的距离以及相对于平均经纬度的角度
            for point, h in zip(points, hs):
                enu.append(p3d.geodetic2enu(*point, h, center_latitude, center_longitude, hv))
                # enu.append(p3d.geodetic2ecef(*point,h,))

                distance = geopy.distance.geodesic(point, (center_latitude, center_longitude)).meters
                tds.append(distance)
                euclidian_distance = math.sqrt(distance**2 + (hv - h) ** 2)
                ns = geopy.distance.geodesic(point, (center_latitude, point[1])).meters
                we = geopy.distance.geodesic(point, (point[0], center_longitude)).meters
                angle = math.degrees(math.atan2(point[0] - center_latitude, point[1] - center_longitude))
                # 计算角度  将距离和角度放入数组中
                # 立体三边   斜边        纬度距离  经度距离,高度,角度
                result.append((round(euclidian_distance * 100, 8), round(distance * 100, 8), round(ns * 100, 8), round(we * 100, 8), angle))
        x = 0
        av = sum(i[0] for i in enu) / len(enu)
        # print(av)
        for i in enu:
            x += (i[0] - av) ** 2
        # print(x)
        # print(math.sqrt(x/(len(enu)-1)))
        # print()
        # import matplotlib.pyplot as plt
        # plt.plot(list(i[0]for i in points),list(i[1]for i in points))
        # plt.show()

        return (
            os.path.split(file)[-1],
            result,
            enu,
            {
                'stds': list(np.std(np.array(enu), axis=0)),
                'rmss': [math.sqrt(sum(i[0] ** 2 for i in enu) / len(enu)), math.sqrt(sum(i[1] ** 2 for i in enu) / len(enu)), math.sqrt(sum(i[2] ** 2 for i in enu) / len(enu)), math.sqrt(sum(i**2 for i in tds) / len(tds))],
                # 'hmin':np.std(list(i[2]for i in enu)),
            },
            dts,
            status,
            tds,
        )


class Precision_Thread(QThread):
    result_ready = Signal(str)

    def __init__(self, paths, l, r, template="horizontal_precision"):
        super().__init__()

        self.data = paths
        self.l = l
        self.r = r
        self.template = template

    def run(self):
        task = []
        pool = ThreadPoolExecutor(8)
        work = list()
        for item in self.data:
            x = pool.submit(self.precision_work, item, self.l, self.r)
            task.append(x)
        pool.shutdown()
        for x in task:
            work.append(x.result())
        url = os.path.join(top_path, 'html', self.template + '.html')
        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template(self.template + '.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=work))

        self.result_ready.emit(url)

    def precision_work(self, file, l, r):
        linematch = re.compile(rb'\$?\w{2}GGA,[\w,.-]*?\*\w+')
        points = []
        result = []
        enu = []
        hs = []
        dts = []
        status = []
        with open(file, 'rb') as f:
            for line in f:
                if linematch.search(line):
                    line = linematch.search(line).group().decode().split(',')
                    t = float(line[1] or -2)
                    if t >= l and t <= r and line[2] != '':
                        lat, lng = float(dmm2ddd(line[2])), float(dmm2ddd(line[4], 1))
                        h = float(line[9])
                        # gdt.distance((lat,lng),points[-1])
                        points.append((lat, lng))
                        hs.append(float(h))
                        dts.append(line[1])
                        status.append(int(line[6]))
                        # print(lat,lng,h)
                        # print(p3d.geodetic2ecef(lat,lng,h,deg=True))
        tds = []
        # 计算经纬度的平均值
        if len(points) > 1:
            # 这是计算的平均值得经纬度
            center_latitude, center_longitude = avg_geolocation(points)
            # print(center_latitude,center_longitude)
            center_latitude, center_longitude = center_geolocation(points)
            # print(center_latitude,center_longitude)
            hv = sum(hs) / len(hs)

            # 根据计算出来的经纬度计算各个点之间的距离以及相对于平均经纬度的角度
            for point, h in zip(points, hs):
                enu.append(p3d.geodetic2enu(*point, h, center_latitude, center_longitude, hv))
                # enu.append(p3d.geodetic2ecef(*point,h,))

                distance = geopy.distance.geodesic(point, (center_latitude, center_longitude)).meters
                tds.append(distance)
                euclidian_distance = math.sqrt(distance**2 + (hv - h) ** 2)
                ns = geopy.distance.geodesic(point, (center_latitude, point[1])).meters
                we = geopy.distance.geodesic(point, (point[0], center_longitude)).meters
                angle = math.degrees(math.atan2(point[0] - center_latitude, point[1] - center_longitude))
                # 计算角度  将距离和角度放入数组中
                # 立体三边   斜边        纬度距离  经度距离,高度,角度
                result.append((round(euclidian_distance * 100, 8), round(distance * 100, 8), round(ns * 100, 8), round(we * 100, 8), angle))
        x = 0
        av = sum(i[0] for i in enu) / len(enu)
        # print(av)
        for i in enu:
            x += (i[0] - av) ** 2
        # print(x)
        # print(math.sqrt(x/(len(enu)-1)))
        # print()
        # import matplotlib.pyplot as plt
        # plt.plot(list(i[0]for i in points),list(i[1]for i in points))
        # plt.show()

        return (
            os.path.split(file)[-1],
            result,
            enu,
            {
                'stds': list(np.std(np.array(enu), axis=0)),
                'rmss': [math.sqrt(sum(i[0] ** 2 for i in enu) / len(enu)), math.sqrt(sum(i[1] ** 2 for i in enu) / len(enu)), math.sqrt(sum(i[2] ** 2 for i in enu) / len(enu)), math.sqrt(sum(i**2 for i in tds) / len(tds))],
                # 'hmin':np.std(list(i[2]for i in enu)),
            },
            dts,
            status,
            tds,
        )


class orientation_precision_Thread(QThread):
    result_ready = Signal(str)

    def __init__(self, paths, l, r):
        super().__init__()

        self.data = paths
        self.l = l
        self.r = r

    def run(self):
        task = []
        pool = ThreadPoolExecutor(8)
        work = list()
        for item in self.data:
            x = pool.submit(self.orientation_precision_work, item)
            task.append(x)
        pool.shutdown()
        for x in task:
            work.append(x.result())
        url = os.path.join(top_path, 'html', "orientation_precision" + '.html')
        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('orientation_precision.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=work))

        self.result_ready.emit(url)

    def orientation_precision_work(self, file_path):
        linematch = re.compile((rb'\$?\w{2}GGA,[\w,.-]*?\*\w+'))
        points = []
        result = []
        enu = []
        hs = []
        dts = []
        dtd = []
        status = []
        with open(file_path, 'rb') as f:
            for line in f:

                if linematch.search(line):
                    try:
                        linematch.search(line).group().decode().split(',')
                    except UnicodeDecodeError:
                        print(line)
                        continue
                    line = linematch.search(line).group().decode().split(',')
                    # print(line)
                    t = float(line[1] or -2)
                    if ((self.l < self.r and t >= self.l and t <= self.r) or (self.l > self.r and (t <= self.l or t >= self.r))) and line[2] != '':
                        lat, lng = float(dmm2ddd(line[2])), float(dmm2ddd(line[4], 1))
                        h = float(line[9])
                        # gdt.distance((lat,lng),points[-1])
                        points.append((lat, lng))
                        hs.append(float(h))
                        dts.append(line[1])
                        dtd.append(datetime.timedelta(hours=int(line[1][:2]), minutes=int(line[1][2:4]), seconds=int(line[1][4:6])))
                        status.append(int(line[6]))
        xyz = [[], [], []]
        gvs = [[], [], []]
        if len(points) > 1:
            # 这是计算的平均值得经纬度
            center_latitude, center_longitude = avg_geolocation(points)
            # print(center_latitude,center_longitude)
            center_latitude, center_longitude = center_geolocation(points)
            # print(center_latitude,center_longitude)
            hv = sum(hs) / len(hs)

            # 根据计算出来的经纬度计算各个点之间的距离以及相对于平均经纬度的角度
            vvs = []

            for ix, (point, h) in enumerate(zip(points, hs)):
                x, y, z = p3d.geodetic2enu(*point, h, center_latitude, center_longitude, hv)

                if len(vvs):
                    # 这是计算的速度
                    x0, y0, z0 = vvs[ix - 1]
                    xyz[0].append(round((x - x0) / (dtd[ix] - dtd[ix - 1]).seconds, 8))
                    xyz[1].append(round((y - y0) / (dtd[ix] - dtd[ix - 1]).seconds, 8))
                    xyz[2].append(round((z - z0) / (dtd[ix] - dtd[ix - 1]).seconds, 8))
                if len(xyz[0]) > 2:
                    gvs[0].append(round((xyz[0][-1] - xyz[0][-2]) / (dtd[ix] - dtd[ix - 1]).seconds, 8))
                    gvs[1].append(round((xyz[1][-1] - xyz[1][-2]) / (dtd[ix] - dtd[ix - 1]).seconds, 8))
                    gvs[2].append(round((xyz[2][-1] - xyz[2][-2]) / (dtd[ix] - dtd[ix - 1]).seconds, 8))

                vvs.append((x, y, z))

        return os.path.split(file_path)[-1], xyz, dts[1:], status[1:], gvs


class thinning_Thread(QThread):
    result_ready = Signal(dict)

    def __init__(self, files, config):
        self.files = files
        self.config = config
        print(self.config)
        super().__init__()

    def run(self):
        dot = '00'
        dp = {}
        if self.config['time_check']:
            dot = str(self.config['time'])

        # 获取源频率和目标频率
        source_freq = self.config.get('source_freq', self.config['freq'])
        target_freq = self.config['freq']

        for fil in self.files:
            with open(fil, 'rb') as f, open(fil.rsplit('.', 1)[0] + f'-{target_freq}HZ-{dot}-抽稀数据.txt', 'wb') as wf:
                for line in f:
                    # 只处理指定的语句类型：GGA, RMC, DRATT
                    if not (b'GGA,' in line or b'RMC,' in line or b'DRATT,' in line):
                        continue

                    parts = line.split(b',')
                    # 检查行是否有足够的字段
                    if len(parts) < 2:
                        continue

                    # 尝试提取时间字段（可能在不同位置）
                    dt = None
                    tt = None

                    # 大多数NMEA语句时间在第1个字段（GGA, RMC, GLL等）
                    if parts[1] != b'':
                        try:
                            dt_temp = parts[1].decode()
                            if float(dt_temp) > 0:
                                dt = dt_temp
                        except:
                            pass

                    # 如果提取到有效时间
                    if dt:
                        try:
                            k, tt = dt.split('.')
                            if dp.get(k) is None:
                                for kk, vv in dp.items():
                                    if self.config['time_check']:
                                        # 抽稀时间逻辑：dot存储的是点的索引（如"7"表示第7个点）
                                        # 源数据10HZ，选择7 = 第7个点 = 7 * 100ms = 700ms
                                        point_index = int(dot)  # 点索引：1,2,3...10
                                        source_interval = 1000 // source_freq  # 源频率每个点的间隔ms
                                        target_ms = point_index * source_interval  # 目标毫秒数

                                        for ii, xt in vv:
                                            try:
                                                ms = int(float('0.' + xt) * 1000)
                                                # 检查这个点是否在目标时间点附近（允许±50%源频率精度的误差）
                                                tolerance = source_interval // 2
                                                if abs(ms - target_ms) <= tolerance:
                                                    wf.write(ii)
                                                    break  # 找到最接近的点后跳出
                                            except:
                                                pass
                                    else:
                                        # 不指定时间，按目标频率均匀抽稀
                                        en = 1000 // int(target_freq)
                                        source_interval = 1000 // source_freq
                                        for ii, xt in vv:
                                            try:
                                                ms = int(float('0.' + xt) * 1000)
                                                # 找到最接近目标频率点的数据
                                                if ms % en < source_interval:
                                                    wf.write(ii)
                                            except:
                                                pass
                                dp.clear()
                                dp[k] = []
                            dp[k].append((line, tt))
                        except (ValueError, UnicodeDecodeError, IndexError):
                            # 跳过无法解析的行
                            continue

            self.result_ready.emit({'fil': fil, 'dst': fil + f'-{dot}-{self.config["freq"]}'})


def center_geolocation(geolocations):
    x = 0
    y = 0
    z = 0
    lenth = len(geolocations)
    for lat, lon in geolocations:
        lon = radians(float(lon))
        lat = radians(float(lat))
        x += cos(lat) * cos(lon)
        y += cos(lat) * sin(lon)
        z += sin(lat)

    x = float(x / lenth)
    y = float(y / lenth)
    z = float(z / lenth)

    return (degrees(atan2(z, sqrt(x * x + y * y))), degrees(atan2(y, x)))


def avg_geolocation(geolocations):
    return np.mean(geolocations, axis=0)


def get_center_point(points):
    # 计算所有点的距离中心点的向量
    distances = [geopy.distance.geodesic(point, (0, 0)).km for point in points]
    # 计算平均经纬度
    center_longitude = sum([longitude for longitude, distance in zip((la[1] for la in points), distances) if distance == min(distances)]) / len(points)
    center_latitude = sum([latitude for latitude, distance in zip((la[0] for la in points), distances) if distance == min(distances)]) / len(points)
    return center_longitude, center_latitude


def sd_to_dm(sd):
    """
    将度格式转换为度分
    :param sd:
    :return:
    """

    sd = float(sd)
    mm = (sd - int(sd)) * 60.0
    return '%03d%02d.%s' % (int(sd), int(mm), str('%09.9f' % mm).split('.')[1])


def dm_to_sd(dm):
    """
    将度分格式转换为度
    :param dm:
    :return:
    """
    dm = float(dm)
    return '%03d.%s' % (int(dm / 60), str('%09.9f' % (dm % 60)).split('.')[1])


class TransLate:

    @classmethod
    def translate_float2gga(cls, file: str, istran, date, startrow):
        extraction = re.compile(b'[-0-9]+\d*\.?\d*')
        nof = {'time': '0', 'latitude': '1', 'longitude': '2', 'altitude': '3', 'longitudinalvelocity': '4', 'lateralvelocity': '5', 'verticalvelocity': '6', 'roll': '7', 'pitch': '8', 'heading': '9'}
        nof = {k: int(v) for k, v in nof.items()}
        with open(file, 'rb') as f, open(file.split('.')[0] + '_NMEA.txt', 'w', encoding='utf-8') as wf:
            # 时间	维度	精度	38.392	-0.007	-0.000	-0.002	-1.201	0.979	71.623
            # 453101.000	40.063220135	116.255048248	38.392	-0.007	-0.000	-0.002	-1.201	0.979	71.623
            for _ in range(startrow):
                next(f)

            for lineno, line in enumerate(f):
                """
                刨除乱码，提取有效数据
                """
                if int(istran) == 1:
                    line = line.split(b':')
                    if len(line) < 1:
                        continue
                    line = line[-1]
                    values = extraction.findall(line)
                    if len(values) < 10:
                        continue
                    line = b'\t'.join(values)
                    # pprint.pprint(line)
                try:
                    haserror = 0
                    line = line.decode('utf-8').strip().split()

                    x = float(line[0])
                    line[0] = str(x if x >= 0 else x + 604800)
                    intenger = int(line[0].split('.')[0])
                    line[nof['time']] = ''.join(['%02d' % (intenger % (24 * 3600) // 3600), '%02d' % (intenger % (24 * 3600) % 3600 // 60), '%02d' % (intenger % (24 * 3600) % 3600 % 60), '.', line[0].split('.')[-1]])
                    try:

                        line[nof['longitude']] = sd_to_dm(line[nof['longitude']])

                    except ValueError as e:
                        line[nof['longitude']] = -999
                        haserror = 1
                    try:

                        line[nof['latitude']] = sd_to_dm(line[nof['latitude']])
                    except ValueError as e:
                        line[nof['latitude']] = -999
                        haserror = 1

                    try:
                        line[nof['altitude']] = line[nof['altitude']]
                    except ValueError as e:
                        line[nof['altitude']] = -999
                        haserror = 1

                    try:
                        line[nof['longitudinalvelocity']] = "%.3f" % (sqrt(pow(float(line[nof['longitudinalvelocity']]), 2) + pow(float(line[nof['lateralvelocity']]), 2)) / (1.852 / 3.6))
                    except ValueError as e:
                        line[nof['longitudinalvelocity']] = -999
                        haserror = 1

                    try:
                        line[nof['heading']] = '%.3f' % float(line[nof['heading']])
                    except:
                        line[nof['heading']] = -999
                        haserror = 1
                    # print(line)
                    kwargs = {k: line[v] for k, v in nof.items()}
                    # print(kwargs)
                    gga = ('GNGGA,{time},{latitude},N,{longitude},E,4,13,0.76,{altitude},M,0.010,M,1,0004' if haserror == 1 else 'GNGGA,{time},{latitude},N,{longitude},E,4,13,0.76,{altitude},M,0.010,M,0,0004').format(**kwargs)
                    # gga='GNGGA,{0},{1},N,{2},E,4,13,0.76,{3},M,0.010,M,1,0004'.format(*line)
                    gga = '$' + gga + '*' + str(hex(reduce(operator.xor, map(ord, gga), 0)))[2:4].upper() + '\n'
                    wf.write(gga)
                    # print(gga)
                    rmc = 'GNRMC,{time},A,{latitude},N,{longitude},E,{longitudinalvelocity},{heading},{date},,,E,C'.format(**kwargs, date=date)
                    rmc = '$' + rmc + '*' + str(hex(reduce(operator.xor, map(ord, rmc), 0)))[2:4].upper() + '\n'
                    wf.write(rmc)
                except (TypeError, ValueError, IndexError) as e:
                    print(f'第{lineno}行有脏数据', e)


class LockTimeReleaseThread(QThread):
    result_ready = Signal(str)

    def __init__(self, paths, l, r, lock):
        super().__init__()
        self.data = paths
        self.l = l
        self.r = r
        self.locktime = lock

    def run(self):
        task = []
        pool = ThreadPoolExecutor(8)
        work = list()
        for item in self.data:
            x = pool.submit(self.find_lock_and_reset_rule, item)
            task.append(x)
        pool.shutdown()
        for x in task:
            work.append(x.result())
        url = os.path.join(top_path, 'html', "lock_and_reset" + '.html')
        with open(url, 'w', encoding='utf-8') as wf:
            template = tmplate_env.get_template('lock_and_reset.html')
            wf.write(template.render(js_list=js_list, css_list=css_list, result=work))

        self.result_ready.emit(url)

    def find_lock_and_reset_rule(self, file):
        table = []
        xdata = []
        with open(file, 'rb') as f:
            # for line in f:
            #     line = linematch.search(line)
            #     if line:
            #         line = line.group().decode().split(',')
            #         if line[1] == '':
            #             continue
            #         t = float(line[1])
            #
            #         if (self.l < self.r and t >= self.l and t <= self.r) or (
            #                 self.l > self.r and (t <= self.l or t >= self.r)):
            #             table.append(line)
            #             if (line[6] == '0' or line[6] == ''):
            #                 print(line)
            #                 # 时间和状态
            #                 x = line[1]
            #                 xdata.append((datetime.timedelta(hours=int(x[:2]), minutes=int(x[2:4]), seconds=int(x[4:6]),
            #                                                  milliseconds=int(x[-2:])).total_seconds(), line[6]))
            #                 if xdata[-1][0] == 0:
            #                     for ni, xi in enumerate(table[-1:-3:-1]):
            #                         xdata[-1] = (datetime.timedelta(hours=int(xi[1][:2]), minutes=int(xi[1][2:4]),
            #                                                         seconds=int(xi[1][4:6]),
            #                                                         milliseconds=int(xi[1][-2:])).total_seconds(),
            #                                      line[6])
            #             elif len(xdata) > 0:
            #                 # 可以计算中间经过的时间
            #                 print(xdata[-1][0] - xdata[0][0] + 1, "秒")
            #                 print(xdata)
            #                 xdata.clear()
            # print(f.readline())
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
                                x = datetime.timedelta(hours=int(x[:2]), minutes=int(x[2:4]), seconds=int(x[4:6]), milliseconds=int(x[-2:])).total_seconds()
                                y = datetime.timedelta(hours=int(left[1][:2]), minutes=int(left[1][2:4]), seconds=int(left[1][4:6]), milliseconds=int(left[1][-2:])).total_seconds()
                                if y - x < self.locktime:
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

            return os.path.split(file)[-1], table


class RpointThread(QThread):
    result_ready = Signal(list)

    def __init__(self, kwargs):
        super().__init__()
        self.kwargs = kwargs

    def run(self):
        files = [self.kwargs.get('leftfile'), self.kwargs.get('rightfile')]
        top_path = os.path.dirname(os.path.abspath(__file__))
        top_path = os.path.join(os.path.split(top_path)[0], 'report')
        CalculationThread(files, read_data2serise, top_path, self.kwargs.get("left_time"), self.kwargs.get("right_time")).run()
        AgingThread(files, self.kwargs.get("left_time"), self.kwargs.get("right_time")).run()
        in_precision_Thread(files, self.kwargs.get("left_time"), self.kwargs.get("right_time")).run()
        Precision_Thread(files, self.kwargs.get("left_time"), self.kwargs.get("right_time"), "horizontal_precision").run()
        Precision_Thread(files, self.kwargs.get("left_time"), self.kwargs.get("right_time"), "high_precision").run()
        orientation_precision_Thread(files, self.kwargs.get("left_time"), self.kwargs.get("right_time")).run()
        Precision_Thread(files, self.kwargs.get("left_time"), self.kwargs.get("right_time"), "speed_precision").run()
        # LockTimeReleaseThread(files, self.kwargs.get("left_time"),self.kwargs.get("right_time"), )


if __name__ == '__main__':
    # t = in_precision_Thread([r'F:\tmp\220-UB982-千寻-AUTO-8002.txt'],0,10000000)
    # t.in_precision_work(r'F:\tmp\220-UB982-千寻-AUTO-8002.txt',0,10000000)

    # t.run()
    # LockTimeReleaseThread([], 0, 1000000000, 2).find_lock_and_reset_rule(r"F:\RTK初始化测试\千寻.dat")
    # leach(
    #     "H:/sttsimple/20230913_F9P-六分生产-GNSS2-8005_105.NMEA",
    #     {'time': [0, 100000000], 'type': ['GGA', 'RMC']},
    #     'H:/sttsimple/20230913_F9P-六分生产-GNSS2-8005_105.NMEA-GGA.txt'
    # )
    d = [r'H:/tmp/merge\\20231205_F9P-六分生产-GNSS2-8005_105.NMEA', r'H:/tmp/merge\\20231206_F9P-六分生产-GNSS2-8005_105.NMEA', r'H:/tmp/merge\\20231207_F9P-六分生产-GNSS2-8005_105.NMEA', r'H:/tmp/merge\\20231205_F9P-六分生产-GNSS2-8005_105.NMEA']
    # m=MergeThread([
    #     r'H:/tmp/merge\\20231205_F9P-六分生产-GNSS2-8005_105.NMEA',
    #     r'H:/tmp/merge\\20231206_F9P-六分生产-GNSS2-8005_105.NMEA',
    #     r'H:/tmp/merge\\20231207_F9P-六分生产-GNSS2-8005_105.NMEA'],
    #     {'name': False, 'folder': False, 'time': [-1, 1000000000], 'type': []})
    # # m.run()
    # def cmp(x,y):
    #     print(x,y)
    #     return 1 if (x>y and os.path.getmtime(x) > os.path.getmtime(y))else 0
    # print(list(sorted(d,key=lambda x:(x,os.path.getmtime(x)))))

    t = thinning_Thread([r'F:\tmp\NMEA100HZ.txt'], {'freq': '50', 'time': '01', 'time_check': False})
    t.run()
