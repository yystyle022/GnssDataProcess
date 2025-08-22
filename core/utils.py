import base64
import datetime
import time
import re

STATE_D = {0: "无效解", 1: "单点定位解", 2: "伪距差分", 4: "固定解", 5: "浮动解", 6: "正在估算", 7: "人工输入固定值", 8: "模拟模式", 9: "WAAS差分"}

gga_ewc = re.compile(rb'\$?\w{2}GGA,[0-9A-Z.\-,]*\*\w{2}')


def gen_ntriplogin(monutpoint: str, username: str, password: str, ):
    '''
    登录语句
    :param username:
    :param password:
    :param monutpoint:
    :return:
    '''
    strUser = '%s:%s' % (username, password)
    bytesUser = base64.b64encode(strUser.encode('utf-8'))
    strLogin = 'GET /%s HTTP/1.0\r\nUser-Agent: NTRIP GeneralSurvey/2.90\r\nAccept: */*\r\nAuthorization: Basic %s\r\nConnection: close\r\n\r\n' % (
        monutpoint, bytesUser.decode())
    return strLogin


def gen_gga(lat: float, lon: float, hgt: float = 1):
    '''
    生成gga语句主体
    :param lat:
    :param lon:
    :param hgt:
    :return:
    '''
    lat = float(lat)
    lon = float(lon)
    hgt = float(hgt)
    if lat >= 0:
        bflg = 'N'
    else:
        bflg = 'S'
        lat = 0 - lat
    sb = '%02d%09.6f' % (int(lat), (lat - int(lat)) * 60.0)

    if lon >= 0:
        lflg = 'E'
    else:
        lflg = 'W'
        lon = 0 - lon
    sl = '%03d%09.6f' % (int(lon), (lon - int(lon)) * 60.0)

    h = hgt
    t = time.time()
    utc = time.strftime('%H%M%S', time.gmtime(t))
    ggaNocheck = '$GPGGA,%s,%s,%s,%s,%s,1,20,1.00,%.3f,M,0.000,M,1,0000' % (utc, sb, bflg, sl, lflg, h)
    return gen_validate_code(ggaNocheck)


def gen_validate_code(row: str):
    '''
    计算校验码
    :param row:
    :return:
    '''
    checkxor = 0
    row + "*" + str(hex(checkxor))[2:4].upper()
    for c in row[1:]:
        checkxor = checkxor ^ ord(c)
    return (row + "*" + str(hex(checkxor))[2:4].upper() + '\n').encode('utf-8')


def dmm2ddd(pos, att=0) -> float:
    """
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


def ddd2dmm(degrees: float, att: str) -> str:
    """
    Convert decimal degrees to degrees decimal minutes string
    (i.e. the native NMEA format).

    :param float degrees: degrees
    :param str att: 'LA' (lat) or 'LN' (lon)
    :return: degrees as dm.m formatted string
    :rtype: str

    """

    if not isinstance(degrees, (float, int)) or att not in ('LA', 'LN'):
        return ""
    degrees = abs(degrees)
    degrees, minutes = divmod(degrees * 60, 60)
    degrees = int(degrees * 100)
    if att == "LA":
        dmm = format(degrees + minutes, "011f")[0:10]
    else:  # LN
        dmm = format(degrees + minutes, "012f")[0:11]
    return dmm


def date2utc(dates: str) -> datetime.date:
    """
    Convert NMEA Date to UTC datetime.

    :param str dates: NMEA date ddmmyy
    :return: UTC date YYyy:mm:dd
    :rtype: datetime.date
    """

    if dates == "":
        return ""
    utc = datetime.datetime.strptime(dates, "%d%m%y")
    return utc.date()


def time2utc(times: str) -> datetime.time:
    """
    Convert NMEA Time to UTC datetime.

    :param str times: NMEA time hhmmss.ss
    :return: UTC time hh:mm:ss.ss
    :rtype: datetime.time
    """

    if times == "":
        return ""
    utc = datetime.strptime(times, "%H%M%S.%f")
    return utc.time()


def time2str(tim: datetime.time) -> str:
    """
    Convert datetime.time to NMEA formatted string.

    :param datetime.time tim: time
    :return: NMEA formatted time string hhmmss.ss
    :rtype: str
    """

    return tim.strftime("%H%M%S.%f")[0:9]


import math


def get_average(records):
    """
    平均值
    """
    return sum(records) / len(records)


def get_variance(records):
    """
    方差 反映一个数据集的离散程度
    """
    average = get_average(records)
    return sum([(x - average) ** 2 for x in records]) / len(records)


def get_standard_deviation(records):
    """
    标准差 == 均方差 反映一个数据集的离散程度
    """
    variance = get_variance(records)
    return math.sqrt(variance)


def get_rms(records):
    """
    均方根值 反映的是有效值而不是平均值
    """
    return math.sqrt(sum([x ** 2 for x in records]) / len(records))


def get_mse(records_real, records_predict):
    """
    均方误差 估计值与真值 偏差
    """
    if len(records_real) == len(records_predict):
        return sum([(x - y) ** 2 for x, y in zip(records_real, records_predict)]) / len(records_real)
    else:
        return None


def get_rmse(records_real, records_predict):
    """
    均方根误差：是均方误差的算术平方根
    """
    mse = get_mse(records_real, records_predict)
    if mse:
        return math.sqrt(mse)
    else:
        return None


def get_mae(records_real, records_predict):
    """
    平均绝对误差
    """
    if len(records_real) == len(records_predict):
        return sum([abs(x - y) for x, y in zip(records_real, records_predict)]) / len(records_real)
    else:
        return None
