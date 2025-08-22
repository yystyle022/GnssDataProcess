import datetime
from copy import deepcopy
import os.path
import re
import geohash_tools as ght
from fastapi import FastAPI, File, UploadFile
import uuid

from pydantic import BaseModel
from fastapi import applications
from fastapi.openapi.docs import get_swagger_ui_html


def swagger_monkey_patch(*args, **kwargs):
    """
    Wrap the function which is generating the HTML for the /docs endpoint and
    overwrite the default values for the swagger js and css.
    """
    # 国内优秀的资源库 https://www.liangwei.cc/website_tech/jsdelivr_zha_le_guo_nei_ti_dai_fang_an.html, 这里用的是七牛云的
    return get_swagger_ui_html(
        *args, **kwargs,
        swagger_js_url="https://cdn.staticfile.org/swagger-ui/5.9.0/swagger-ui-bundle.min.js",
        swagger_css_url="https://cdn.staticfile.org/swagger-ui/5.9.0/swagger-ui.min.css")


# Actual monkey patch
applications.get_swagger_ui_html = swagger_monkey_patch
app = FastAPI()

template={
    "trackId": "222",
    "taskId": "222",
    "token": {
        "username": "baidu",
        "pwd": "471ef38aa1cf1cec"
    },
    "epoch": 3,
    "queryNum": 10,
    "queryInfo": [


    ],
    "mountPoint": "RTCM32_GRECJ",
    "timestamp": 12345432
}
linematch = re.compile((rb'\$?\w{2}GGA,[\w,.-]*?\*\w+'))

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


def merge_grid4time(file,precision=5,dtype="geohash"):
    grid4time=dict()
    with open(os.path.join('files',file), 'rb') as f:
        for line in f:
            if linematch.match(line):
                line  = linematch.search(line).group(0).decode('utf-8').split(',')
                try:
                    gridId = ght.encode(dmm2ddd(line[2]), dmm2ddd(line[4], 1), precision=precision)
                except Exception as e:
                    print(e)
                    continue
                if grid4time.get(gridId):
                    grid4time[gridId].append(datetime.timedelta(hours=int(line[1][:2]), minutes=int(line[1][2:4]),seconds=int(line[1][4:6])))
                else:
                    grid4time[gridId]=[datetime.timedelta(hours=int(line[1][:2]), minutes=int(line[1][2:4]),
                                                      seconds=int(line[1][4:6]))]
    return grid4time


class FileTaskItem(BaseModel):
    uid : str
    precision: int = 5
    dtype : str = "geohash"
    startTime : str = "2023-11-12 00:00:00"
@app.post("/files/")
async def create_file(file: bytes = File()):
    '''上传文件等待执行'''
    fi = uuid.uuid4().hex

    with open('files/'+fi,'wb') as f:
        f.write(file)
    return {"uid": fi}

@app.post("/exec/")
async def exec_file(item:FileTaskItem):
    """
    将已经上传的文件生成网格对应的时间
    :param item:
    :return:
    """
    result = []
    rs = merge_grid4time(item.uid,item.precision,item.dtype)
    date_object = datetime.datetime.strptime(item.startTime, "%Y-%m-%d %H:%M:%S")
    pre = uuid.uuid4().hex[:6]
    num = 0
    tc = deepcopy(template)
    for k,v in rs.items():
        left = date_object+v[0]
        right = date_object+v[-1]
        tc = deepcopy(template)
        o =  {
            "queryCount": 0,
            "grid": k,
            "startTime": int(left.timestamp()),
            "endTime": int(right.timestamp())
        }
        tc['queryInfo'].append(o)
        tc['trackId'] = pre+'-'+str(num)
        tc['taskId'] = pre+'-'+str(num)
        num+=1
        result.append(o)
    return result




if __name__ == '__main__':
    # import uvicorn
    # uvicorn.run(app, host='0.0.0.0', port=8000)
    print(ght.encode(40.15398823, 116.72727420, precision=5))