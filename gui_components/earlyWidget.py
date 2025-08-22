import copy
import logging
import os
import time
from multiprocessing import Process
from threading import Thread
import yaml
import pyttsx4
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMainWindow, QDialog, QWidget, QToolButton, QMenu, QFileDialog, QMessageBox, QMenuBar, \
    QCheckBox, QVBoxLayout, QPushButton, QLabel, QTextEdit, QGridLayout, QSpinBox, QApplication, QFrame, QLineEdit
from PySide6.QtGui import QIcon, QColor, QAction, QFont
import psutil
from gui_components.line_frame import LineFrame

top_path = os.path.split(os.path.dirname(os.path.abspath(__file__)))[0]


class VoiceProcess(Process):
    def __init__(self, xqueue, config ,parent_id=None):
        super().__init__()
        self.xqueue = xqueue
        self.parent_id = parent_id
        self.config = config
    def run(self):
        '''
        根据传出的消息进行判断是否需要播报
        双线程设计  子线程进行消息的维护
        :return:
        '''
        engine = pyttsx4.init()
        rate = engine.getProperty('rate')
        engine.setProperty('rate', 400)

        self.parent = psutil.Process(self.parent_id or os.getppid())
        txt_map ={
            'location':"定位",
            'fix_location':'固定',
            'transfer_data':'传输数据',
            'server_data':'差分',
            'server_data_age':'龄期',
            'server_connect':'差分服务',
        }

        self.engine = engine

        self.nodes = {}
        self.msgs = {}
        self.update_thread = Thread(target=self.update_thread)
        self.update_thread.daemon=True
        self.update_thread.start()
        template = self.config.get("voice_template", "{{msg}}")
        # print(2222222222222222222)
        while self.parent.is_running():

            if len(self.msgs) == 0:
                time.sleep(1)
                continue
            msgs = copy.deepcopy(self.msgs)
            self.msgs = {}
            a = set()
            for k,v in msgs.items():
                a.update(v.keys())
            for k in a:
                txt = [v.get(k) for v in msgs.values() if v.get(k)]
                self.engine.say(template.replace("{{msg}}",",".join(txt)+txt_map.get(k, k)))
                print(template.replace("{{msg}}",",".join(txt)+txt_map.get(k, k)))
            # print("say")
            self.engine.runAndWait()
            # print("say end")
    def update_thread(self):
        while self.parent.is_running():
            # logging.info("listen waring message")
            data = self.xqueue.get()
            # logging.info(data)
            current_time = time.time()
            if data.get("task") == False and self.nodes.get(data.get('name')):
                del self.nodes[data.get('name')]
                if self.msgs.get(data.get('name')):
                    del self.msgs[data.get('name')]
            else:
                if (prev := self.nodes.get(data.get('name'))) !=None:
                    #可以更新一下存储的信息
                    msgs = {}
                    # logging.info(prev)
                    # template = self.config.get("voice_template","{{msg}}")
                    # self.nodes[data.get('name')]={}
                    current = {}
                    current.update(prev)
                    # print(current_time-prev.get("location"))
                    if (self.config.get("location") and
                            data.get("state") is None and
                            (sec :=current_time-prev.get("location") )>= self.config.get("location_seconds",60)) :
                        # 认为需要播报
                        # txt = template.replace("{{msg}}",data.get("name","")+"定位")
                        msgs['location'] = data.get("name", "")
                    elif self.config.get("location") and data.get("state"):
                        current['location'] = current_time


                    if (self.config.get("fix_location") and
                            str(data.get("state"))!=4  and
                            (sec :=current_time-prev.get("fix_location") )>= self.config.get("fix_location_seconds",60)):
                        # 认为需要播报
                        # txt = template.replace("{{msg}}",data.get("name","")+"固定")
                        msgs['fix_location'] = data.get("name", "")
                    elif self.config.get("fix_location") and str(data.get("state"))==4:
                        current['fix_location'] = current_time
                        current['state'] = data.get("state")
                    if (self.config.get("transfer_data") and
                            data.get('recv')== prev.get('recv') and
                            (sec :=current_time-prev.get("transfer_data") )>= self.config.get("transfer_data_seconds",60)):
                        # 认为需要播报
                        # txt = template.replace("{{msg}}",data.get("name","")+"传输数据")
                        msgs['transfer_data'] = data.get("name", "")
                    elif self.config.get("transfer_data") and data.get('recv') != prev.get('recv'):
                        current['recv'] = data.get('recv')
                        current['transfer_data'] = current_time
                    if (self.config.get("server_data") and
                            data.get('rtcm')!= prev.get('rtcm') and
                            (sec :=current_time-prev.get("server_data") )>= self.config.get("server_data_seconds",60)):
                        # txt = template.replace("{{msg}}",data.get("name","")+"差分")
                        msgs['server_data'] = data.get("name", "")
                    elif self.config.get("server_data") and data.get('rtcm') != prev.get('rtcm'):
                        current['rtcm'] = data.get('rtcm')
                        current['server_data'] = current_time
                    if (self.config.get("server_data_age") and
                            data.get('age')>= self.config.get("server_data_age_seconds",60)):
                        # txt = template.replace("{{msg}}",data.get("name","")+"差分龄期")
                        msgs['server_data_age'] = data.get("name", "")
                    if self.config.get("server_connect") and data.get('netStatus'):
                        # txt = template.replace("{{msg}}",data.get("name","")+"差分服务")
                        msgs['server_connect'] = data.get("name", "")
                    self.msgs[data.get('name')] = msgs
                    # print(msgs)
                    self.nodes[data.get("name", "")]=current

                else:
                    # print(data)
                    self.nodes[data.get('name')]= {
                        "location": current_time,
                        "fix_location": current_time,
                        "transfer_data": current_time,
                        "server_data": current_time,
                        "server_data_age": 0,
                        "server_connect": None,
                        "recv": data.get('recv'),
                        "rtcm": data.get('rtcm'),
                        "state": data.get('state')
                    }




class EarlyWidget(QWidget):
    config = Signal(dict)
    def __init__(self,parent=None):
        super().__init__(parent)
        self.xparent = parent
        self.setupUi()
        # print(parent,self.parent())


        self.setWindowTitle("预警设置")
    def setupUi(self):
        self.obj = object()
        layout = QGridLayout()
        row = 0
        layout.addWidget(QLabel("终端预警"), row, 0)
        layout.itemAtPosition(row,0).widget().setFont(QFont("黑体", 16))
        row+=1
        self.location = QCheckBox("连续")
        layout.addWidget(self.location, row, 0)
        self.location_seconds = QSpinBox()
        layout.addWidget(self.location_seconds, row, 1)
        layout.addWidget(QLabel("秒未定位"),row,2)
        row+=1
        self.fix_location = QCheckBox("连续")
        layout.addWidget(self.fix_location, row, 0)
        self.fix_location_seconds = QSpinBox()
        layout.addWidget(self.fix_location_seconds, row, 1)
        layout.addWidget(QLabel("秒未固定"),row,2)
        row += 1
        self.transfer_data = QCheckBox("串口连续")
        layout.addWidget(self.transfer_data, row, 0)
        self.transfer_data_seconds = QSpinBox()
        layout.addWidget(self.transfer_data_seconds, row, 1)
        layout.addWidget(QLabel("秒未传输数据"),row,2)
        self.setLayout(layout)
        layout.addWidget(QLabel("|"),0,3)
        row = 0
        layout.addWidget(QLabel("服务预警"), row, 4)
        layout.itemAtPosition(row, 4).widget().setFont(QFont("黑体", 16))
        row += 1
        self.server_data = QCheckBox("连续")
        layout.addWidget(self.server_data, row, 4)
        self.server_data_seconds = QSpinBox()
        layout.addWidget(self.server_data_seconds, row, 5)
        layout.addWidget(QLabel("秒差分数据未下发"), row, 6)
        row += 1
        self.server_data_age = QCheckBox("差分龄期大于")
        layout.addWidget(self.server_data_age, row, 4)
        self.server_data_age_seconds = QSpinBox()
        layout.addWidget(self.server_data_age_seconds, row, 5)
        layout.addWidget(QLabel("秒"), row, 6)
        row += 1
        self.server_connect = QCheckBox("网络中断导致差分中断")
        layout.addWidget(self.server_connect, row, 4)
        row +=1
        layout.addWidget(LineFrame(),row,0,1,6)
        layout.itemAtPosition(row,0).widget().setMinimumHeight(10)
        row +=1
        self.voice = QCheckBox("语音提醒")
        layout.addWidget(self.voice,row,0,1,1)
        self.voice_template = QLineEdit()
        # self.voice_template.setText("{{msg}}异常，请停车检查")
        layout.addWidget(self.voice_template,row,1,1,4)
        row += 1
        self.alarm = QCheckBox("提示音")
        layout.addWidget(self.alarm, row, 0, 1, 1)
        row += 1
        self.apply_btn = QPushButton("应用")
        self.apply_btn.clicked.connect(self.update)
        layout.addWidget(self.apply_btn, row, 4, 1, 1)
        self.setLayout(layout)
        self.initialize()

    def update(self):
        config = {
            'location': self.location.isChecked(),
            'location_seconds': self.location_seconds.value(),
            'fix_location': self.fix_location.isChecked(),
            'fix_location_seconds': self.fix_location_seconds.value(),
            'transfer_data': self.transfer_data.isChecked(),
            'transfer_data_seconds': self.transfer_data_seconds.value(),
            'server_data': self.server_data.isChecked(),
            'server_data_seconds': self.server_data_seconds.value(),
            'server_data_age': self.server_data_age.isChecked(),
            'server_data_age_seconds': self.server_data_age_seconds.value(),
            'server_connect': self.server_connect.isChecked(),
            'voice': self.voice.isChecked(),
            'voice_template': self.voice_template.text(),
            'alarm': self.alarm.isChecked(),
        }
        print(config)
        with open(os.path.join(top_path, 'config', 'early.yaml'), 'w',encoding="utf-8") as f:
            yaml.dump(config, f, allow_unicode=True)
        self.config.emit(config)
        #判断是否需要播报的进程
        print("xxxxxxxxx",hasattr(self.xparent, 'voice_process'))
        if not config.get('voice') and hasattr(self.xparent, 'voice_process'):
            print(88888888888,self.xparent.voice_process)
            self.xparent.voice_process.terminate()

            delattr(self.xparent,'early_queue')
            delattr(self.xparent,'voice_process')
        elif config.get('voice') and not hasattr(self.xparent, 'voice_process'):
            print(777777777)
            self.xqueue = self.xparent.mp.Queue()
            self.xparent.early_queue=self.xqueue
            self.xparent.voice_process = VoiceProcess(self.xqueue,config)
            self.xparent.voice_process.start()
        elif not config.get('voice') and not hasattr(self.xparent, 'voice_process'):
            return

        else:
            print(666666666)
            self.xparent.voice_process.terminate()
            self.xparent.voice_process = VoiceProcess(self.xqueue, config)
            self.xparent.voice_process.start()

    def initialize(self):
        if not os. path.exists(os.path.join(top_path, 'config', 'early.yaml')):
            with open(os.path.join(top_path, 'config', 'early.yaml'), 'w', encoding="utf-8") as f:
                pass
        with open(os.path.join(top_path, 'config', 'early.yaml'), 'r',encoding="utf-8") as f:
            config = yaml.load(f, Loader=yaml.FullLoader) or {}
            self.location.setChecked(config.get('location', False))
            self.location_seconds.setValue(config.get('location_seconds', 0))
            self.fix_location.setChecked(config.get('fix_location', False))
            self.fix_location_seconds.setValue(config.get('fix_location_seconds', 0))
            self.transfer_data.setChecked(config.get('transfer_data', False))
            self.transfer_data_seconds.setValue(config.get('transfer_data_seconds', 0))
            self.server_data.setChecked(config.get('server_data', False))
            self.server_data_seconds.setValue(config.get('server_data_seconds', 0))
            self.server_data_age.setChecked(config.get('server_data_age', False))
            self.server_data_age_seconds.setValue(config.get('server_data_age_seconds', 0))
            self.server_connect.setChecked(config.get('server_connect', False))
            self.voice.setChecked(config.get('voice', False))
            self.voice_template.setText(config.get('voice_template', '【异常提醒】{{msg}}异常，请停车检查'))
            self.alarm.setChecked(config.get('alarm', False))
        self.update()

if __name__ == '__main__':
    app = QApplication([])
    # mp = Manager()
    window = EarlyWidget()

    window.show()
    app.exec()
