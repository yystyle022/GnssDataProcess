import math
import numpy as np

# 地球半径（单位：米）
R = 6378137.0

# WGS-84椭圆体的第一偏心率
e1 = 0.00669447819799
D2R  = math.pi/180
def ellipsoid_radius(latitude):
    lat = latitude * math.pi / 180.0
    dtemp = 1.0 - e1 * math.pow(math.sin(lat), 2)
    return R * (1.0 - e1) / math.pow(dtemp, 1.5),R /math.sqrt(dtemp)

def convert_coordinates(lat1, lon1, lat2, lon2):
    # 计算两个坐标之间的距离（单位：米）
    Rm, Rn = ellipsoid_radius(lat1)
    print(Rm,Rn)
    dLat = (lat2 - lat1) * math.pi / 180.0
    dLon = (lon2 - lon1) * math.pi / 180.0
    print("%.16f,%.16f"%(dLat,dLon))
    a = math.pow(math.sin(dLat/2), 2) + math.cos(lat1 * math.pi / 180.0) * math.cos(lat2 * math.pi / 180.0) * math.pow(math.sin(dLon/2), 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    distance = Rn * c
    e = (dLat)/(Rn+0)/math.cos(lat1)
    n = (dLon)/(Rm+0)/math.cos(lat2)
    print("%.16f,%.16f"%(e,n))
    # 计算侧向误差、前向误差和向上误差
    E_x = distance * math.cos(dLat) * math.sin(dLon) - Rm * math.sin(dLat) * math.cos(dLon)
    E_y = distance * math.cos(dLat) * math.cos(dLon) + Rm * math.sin(dLat) * math.sin(dLon)
    E_z = distance * math.sin(dLat) - Rn * math.cos(dLat)

    # 返回转换后的坐标
    return (E_x, E_y, E_z)

def convert2(x,y,z,x1,y1,z1):
    import numpy as np

    # 定义常数
    a = 6378137.0  # 地球长半轴
    f = 1 / 298.257223563  # 地球扁率
    b = a * (1 - f)  # 地球短半轴
    e2 = 1 - (b ** 2) / (a ** 2)  # 第一偏心率的平方

    # 定义两个经纬高坐标
    lat1 = np.radians(x)  # 第一个点的纬度，单位为弧度
    lon1 = np.radians(y)  # 第一个点的经度，单位为弧度
    h1 = z  # 第一个点的高度，单位为米

    lat2 = np.radians(x1)  # 第二个点的纬度，单位为弧度
    lon2 = np.radians(y1)  # 第二个点的经度，单位为弧度
    h2 = z1  # 第二个点的高度，单位为米

    # 计算两点间的大地方向角和距离
    def geodetic_distance(lat1, lon1, h1, lat2, lon2, h2):
        N1 = a / np.sqrt(1 - e2 * np.sin(lat1) ** 2)
        N2 = a / np.sqrt(1 - e2 * np.sin(lat2) ** 2)
        cos_d_lambda = np.cos(lon2 - lon1)
        sin_d_lambda = np.sin(lon2 - lon1)
        cos_phi1 = np.cos(lat1)
        sin_phi1 = np.sin(lat1)
        cos_phi2 = np.cos(lat2)
        sin_phi2 = np.sin(lat2)

        A = N1 * cos_phi1 * cos_d_lambda
        B = N1 * cos_phi1 * sin_d_lambda
        C = N1 * (1 - e2) * sin_phi1
        X = (A, B, C)

        A = N2 * cos_phi2
        B = N2 * sin_phi2
        C = N2 * (1 - e2) * sin_phi2
        Y = (A, B, C)

        delta_XY = np.array(Y) - np.array(X)
        return delta_XY

    delta_XY = geodetic_distance(lat1, lon1, h1, lat2, lon2, h2)

    # 定义方向余弦矩阵
    def direction_cosine_matrix(lat, lon):
        cos_lat = np.cos(lat)
        sin_lat = np.sin(lat)
        cos_lon = np.cos(lon)
        sin_lon = np.sin(lon)

        M = np.array([
            [-sin_lat * cos_lon, -sin_lat * sin_lon, cos_lat],
            [-sin_lon, cos_lon, 0],
            [-cos_lat * cos_lon, -cos_lat * sin_lon, -sin_lat]
        ])

        return M

    # 将大地方向误差转换为右前上坐标系下的侧向、前向和向上误差
    def convert_to_local(delta_XY, lat1, lon1):
        M = direction_cosine_matrix(lat1, lon1)
        local_error = np.dot(M, delta_XY)
        return local_error

    local_error = convert_to_local(delta_XY, lat1, lon1)
    print("侧向误差: {:.2f} 米".format(local_error[0]))
    print("前向误差: {:.2f} 米".format(local_error[1]))
    print("向上误差: {:.2f} 米".format(local_error[2]))


if __name__ == '__main__':
    # print(convert_coordinates(40.12839409,116.2624954,40.1283945,116.2624945))
    # print(convert2(40.12839409,116.2624954,0,40.1283945,116.2624945,0))
    tm=''
    with open(r'F:\tmp\xxx\路测工具自测样例数据及答案\HP3测试样例数据1hz\测试数据\真值 - 副本.txt','r') as f,open(r'F:\tmp\xxx\路测工具自测样例数据及答案\HP3测试样例数据1hz\测试数据\真值x1.txt','w') as wf:
        for line in f.readlines():
            if line.startswith('$GPGGA'):
                line1 = line.split(',')
                if line1[6] != '4':
                   continue
                tm = line1[1]
            if line.split(',')[1] !=tm:
                continue
            wf.write(line)
