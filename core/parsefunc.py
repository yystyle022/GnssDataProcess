import os
import pyproj
import datetime
import simplekml
import zipfile
import tempfile
import xml.etree.ElementTree as ET
from pyproj import Transformer
from core.analyze import sd_to_dm
from core.utils import gen_validate_code


def parse_xml(file_path):
    tmp = tempfile.TemporaryDirectory()
    print(tmp.name)
    with zipfile.ZipFile(file_path, 'r') as zp:
        zp.extractall(tmp.name)
    with open(os.path.join(tmp.name, 'doc.kml'), 'rb') as f:
        with open(os.path.join(tmp.name, 'doc1.kml'), 'wb') as wf:
            for i in f:
                try:
                    i.decode()
                    wf.write(i)
                except UnicodeError as e:
                    pass

    tree = ET.parse(os.path.join(tmp.name, 'doc1.kml'))
    root = tree.getroot()
    line = ''
    points = []
    for Document in root:
        # print(placemark)
        for gp in Document:
            # print(list(point))
            # print(dir(point.tag))
            if gp.tag.endswith('Placemark'):
                for t in gp:

                    if t.tag.endswith('LineString'):
                        for l in t:
                            line = l.text.strip()
            elif gp.tag.endswith('Folder'):
                # print(gp)
                for pl in gp:
                    if pl.tag.endswith('Placemark'):
                        # print(pl)
                        poi = {
                            "time": '',
                            "latitude": '',
                            "latitude_direction": '',
                            "longitude": '',
                            "longitude_direction": '',
                            "fix_quality": '',
                            "satellites": '',
                            "horizontal_dilution": '',
                            "altitude": '',
                            "altitude_units": '',
                            "geoidal_separation": '',
                            "geoidal_separation_units": '',
                            "age_of_differential": '',
                            "differential_reference": '',
                            'roll': ''
                        }
                        for coordinates_elem in pl:
                            # print(coordinates_elem)

                            # 这个是详细的数据

                            if coordinates_elem.tag.endswith('Point'):

                                # print(list(coordinates_elem))
                                a, b, c = list(coordinates_elem)[0].text.strip().split(',')
                                poi['latitude'] = float(a)
                                poi['latitude_direction'] = "N" if float(a) > 0 else "S"
                                poi['longitude'] = float(b)
                                poi['altitude'] = float(c)
                                poi['longitude_direction'] = "E" if float(b) > 0 else "W"
                            elif coordinates_elem.tag.endswith('description'):
                                # print(coordinates_elem.text)
                                poi['description'] = coordinates_elem.text.strip()
                        points.append(poi)

                        # print(mp.text,)
                        # print(coordinates_str)
            #     coordinates_str = coordinates_elem.text.strip()
            #     longitude, latitude, altitude = coordinates_str.split(',')
            #     print(coordinates_str.split(','))
    # print(points)
    # print(line)
    return points


def pack_kml(data, filename, st=None, index=0):
    colors = {
        '1': 'FF000000',
        '5': 'FF0000FF',
        '4': 'FFFF0000',
    }
    kml = simplekml.Kml()
    kml.document.name = filename

    fol = kml.newfolder(name="points")
    lines = []
    base = """Time:{time}
                Mode:{fix_quality}
                SatNo:{satellites}
                dAge:{age_of_differential}
                Lat :{latitude}
                Lon :{longitude}
                Alt :{altitude}
                Speed: 0.000Km/h
                Azim: 0.000
                Roll:{roll}
                Pitch:0.000
                """
    al = len(data)
    for ii, p in enumerate(data):
        try:
            # fol.newpoint(description=base.format(**p),coords=(str(p.get('latitude')),str(p.get('longitude')),str(p.get('altitude'))))
            p['fix_quality'] = p['fix_quality'] if p.get('fix_quality') else ''
            p['satellites'] = p['satellites'] if p.get('satellites') else ''
            p['age_of_differential'] = p['age_of_differential'] if p.get('age_of_differential') else ''
            p['roll'] = p['roll'] if p.get('roll') else ''
            op = fol.newpoint(description=base.format(**p), coords=((p.get('longitude'), p.get('latitude'), p.get('altitude')),))
            op.style.iconstyle.color = colors.get(p.get('fix_quality'), 'EE666600')
            op.style.iconstyle.scale = 0.5
            lines.append((p.get('longitude'), p.get('latitude'), p.get('altitude')))
            st.emit({'rc': index, 'percent': str(ii // al * 100) + '%'})
        except Exception as e:
            print(e)
    li = kml.newlinestring(coords=lines)
    li.style.linestyle.color = 'FF000000'
    kml.save(filename.rsplit('.', 1)[0] + '.kml')
    kml.savekmz(filename.rsplit('.', 1)[0] + '.kmz')
    print(filename.rsplit('.', 1)[0] + '.kml')
    return filename.rsplit('.', 1)[0] + '.kmz'


def transform_xyz(data, filename):
    # 如果希望轴的顺序总是按 x、y 或 lon、lat 的顺序排列，你可以在创建转换器时使用 always_xy 选项。
    # 转换为伪墨卡托坐标，，也叫web墨卡托坐标，用于谷歌地图等
    transformer1 = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    # 转换成中国地区的通用横轴墨卡托坐标(UTM投影)，用于计算等
    transformer2 = Transformer.from_crs(4326, 32650, always_xy=True)
    points = []
    with open(filename + '.xyz', 'w', encoding='utf8') as f:
        for p in data:
            x, y, z = transformer1.transform(float(p['longitude']), float(p['latitude']), float(p['altitude']))
            poi = {
                "time": '',
                "latitude": x,
                "latitude_direction": "N" if x > 0 else "S",
                "longitude": y,
                "longitude_direction": "E" if y > 0 else "W",
                "fix_quality": '',
                "satellites": '',
                "horizontal_dilution": '',
                "altitude": z,
                "altitude_units": '',
                "geoidal_separation": '',
                "geoidal_separation_units": '',
                "age_of_differential": '',
                "differential_reference": '',
                'roll': ''
            }
            points.append(poi)
            f.write(f'{x} {y} {z}\r\n')
    return points


def parse_ana(filename):
    data = []
    mercator = pyproj.Proj(init='epsg:3857')

    with open(filename, 'r', encoding='utf-8') as f:
        for line in f:
            x, y, z = line.strip().split(',')
            x, y, z = float(x), float(y), float(z)
            x, y = mercator(x, y, inverse=True)

            data.append({
                "time": '',
                "latitude": x,
                "latitude_direction": "N" if x > 0 else "S",
                "longitude": y,
                "longitude_direction": "E" if y > 0 else "W",
                "fix_quality": '0',
                "satellites": '0',
                "horizontal_dilution": '0',
                "altitude": z,
                "altitude_units": '0',
                "geoidal_separation": '0',
                "geoidal_separation_units": '0',
                "age_of_differential": '0',
                "differential_reference": '0',
                'roll': '0'
            })

    return data


def to_float_file(data, filename):
    with open(filename + '.txt', 'w', encoding='utf8') as f:
        for p in data:
            f.write('  '.join((f"{p.get('gps_time'):.3f}" if isinstance(p.get('dt'), datetime.datetime) else 'None',
                               f"{float(p['lat']):.9f}" if p.get('lat') is not None else 'None',
                               f"{float(p['lon']):.9f}" if p.get('lon') is not None else 'None',
                               f"{float(p['alt']):.3f}" if p.get('alt') is not None else 'None',
                               f"{float(p['ev']):.3f}" if p.get('ev') is not None else 'None',
                               f"{float(p['nv']):.3f}" if p.get('nv') is not None else 'None',
                               f"{float(p['dv']):.3f}" if p.get('dv') is not None else 'None',
                               f"{float(p['pitch']):.3f}" if p.get('pitch') is not None else 'None',
                               f"{float(p['roll']):.3f}" if p.get('roll') is not None else 'None',
                               f"{float(p['yaw']):.3f}" if p.get('yaw') is not None else 'None')) + '\r')
    return


def format_float(value):
    """
    转换数据
    @param value:
    @return:
    """
    if value is None:
        return ""
    try:
        return f"{float(value):.3f}"
    except (ValueError, TypeError):
        return ""


def to_gga_file(point_data, filename):
    with open(filename + '.txt', 'wb') as f:
        for p in point_data:
            p = p.copy()
            p['lat'] = sd_to_dm(p.get('lat', 0))[1:]
            p['lon'] = sd_to_dm(p.get('lon', 0))
            gga = f'$GNGGA,{p.get("time", "")},{p.get("lat", "")},{p.get("latitude_direction", "N")},{p.get("lon", "")},{p.get("longitude_direction", "E")},{p.get("fix_quality", 1)},{p.get("numSv", "0")},{p.get("hdop", 0.00)},{p.get("alt", "")},M,{p.get("alt_error", 0.00)},M,{p.get("diffage", "0")},0004'
            gga = gen_validate_code(gga)
            rmc = f'$GNRMC,{p.get("time", "")},A,{p.get("lat", "")},{p.get("latitude_direction", "N")},{p.get("lon", "")},{p.get("longitude_direction", "E")},{format_float(p.get("jie_spd"))},{format_float(p.get("heading", p.get("yaw", "")))},{p.get("date", "")},0.0,E,A'
            rmc = gen_validate_code(rmc)
            f.write(gga)
            f.write(rmc)
    return filename + '.gga'


def ei_log_to_gga_file(point_data, filename):
    # 获取文件所在目录
    directory = os.path.dirname(filename)
    # 获取文件名（不包括扩展名）
    file_name = os.path.splitext(os.path.basename(filename))[0]
    # 拼接目录和文件名
    result_file = os.path.join(directory, file_name)
    for key, value in point_data.items():
        if len(value) != 0:
            with open(result_file + f'_{key}.txt', 'wb') as f:
                for p in value:
                    p = p.copy()
                    p['lat'] = sd_to_dm(p.get('lat', 0))[1:]
                    p['lon'] = sd_to_dm(p.get('lon', 0))
                    gga = f'$GNGGA,{p.get("time", "")},{p.get("lat", "")},{p.get("latitude_direction", "N")},{p.get("lon", "")},{p.get("longitude_direction", "E")},{p.get("fix_quality", 1)},{p.get("numSv", "0")},{p.get("hdop", 0.00)},{p.get("alt", "")},M,{p.get("alt_error", 0.00)},M,{p.get("diffage", "0")},0004'
                    gga = gen_validate_code(gga)
                    rmc = f'$GNRMC,{p.get("time", "")},A,{p.get("lat", "")},{p.get("latitude_direction", "N")},{p.get("lon", "")},{p.get("longitude_direction", "E")},{format_float(p.get("jie_spd"))},{format_float(p.get("heading", p.get("yaw", "")))},{p.get("date", "")},0.0,E,A'
                    rmc = gen_validate_code(rmc)
                    f.write(gga)
                    f.write(rmc)
    return directory


def to_lntlath_file(data, filename):
    with open(filename + '.lntlath', 'w', encoding='utf8') as f:
        for p in data:
            f.write('\t'.join(
                (
                    str(p.get('time', '')),
                    str(p.get('longitude', '')),
                    str(p.get('latitude', '')),
                    str(p.get('altitude', '')),

                )
            ) + '\r\n')
    return filename + '.lntlath'


def to_latlnth_file(data, filename):
    with open(filename + '.latlnth', 'w', encoding='utf8') as f:
        for p in data:
            f.write('\t'.join(
                (
                    str(p.get('time', '')),
                    str(p.get('latitude', '')),
                    str(p.get('longitude', '')),
                    str(p.get('altitude', '')),

                )
            ) + '\r\n')
    return filename + '.latlnth'


if __name__ == '__main__':
    data = parse_xml(r"F:\Temp\20231207_C385-六分生产-GRECJ2-8005_109.NMEA.kmz")
    pack_kml(data, r"F:\Temp\20231207_C385-六分生产-GRECJ2-8005_109.NMEA.kmz")
    # print(transform_xyz(data,r"F:\Temp\20231207_C385-六分生产-GRECJ2-8005_109.NMEA.kmz"))
