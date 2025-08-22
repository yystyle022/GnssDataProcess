import logging
import os
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import (
    QMainWindow,
    QDialog,
    QGridLayout,
    QLabel,
    QComboBox,
    QLineEdit,
    QLCDNumber,
    QCheckBox,
    QPushButton,
    QWidget,
)
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen
from PySide6.QtCore import (
    QSize,
    Slot,
    QEvent,
    Qt,
    QObject,
    QCoreApplication,
    QMetaObject,
    Signal,
)
from PySide6.QtCore import SIGNAL

from gui_components.deviceWidget import DeviceConfigWidgets


def size_format(size):
    if size < 1024:
        return str(size) + "B"
    elif size < 1024 * 1024:
        return str(round(size / 1024, 2)) + "KB"
    elif size < 1024 * 1024 * 1024:
        return str(round(size / 1024 / 1024, 2)) + "MB"
    elif size < 1024 * 1024 * 1024 * 1024:
        return str(round(size / 1024 / 1024 / 1024, 2)) + "GB"


def create_circle_image(obj, color):
    size = obj.size()
    size.setWidth(size.height())
    r = size.height() // 2
    pixmap = QPixmap(QSize(size.height() // 2, size.height() // 2))
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(0, 0, r, r)
    painter.end()
    return pixmap


class DevicePannel_Form(QWidget):
    config = Signal(dict)
    run_state = Signal(dict)
    self_state = Signal(bool)

    def __init__(self, parent=None):
        super().__init__()
        if parent:
            self.setParent(parent)
            self.setWindowTitle(parent.windowTitle())
        self.datasheet = dict()
        self._config = dict()
        self.islive = False
        self.pr = parent
        self.setWindowTitle("设备配置")

    def update_config(self, _c):
        self._config.update(_c)
        _c = self.get_config()
        print("更新后", self.get_config())
        self.pr.save_config()
        # 串口信息
        self.label_6.setText(
            _c.get("device_serial", "error") + "/" + str(_c.get("baudrate"))
        )
        self.label_10.setText(_c.get("username"))
        self.label_11.setText("挂载点:" + _c.get("mountpoint"))
        self.device_name_display.setText(_c.get("device_name"))
        self.update_service(_c)

    def update_service(self, _c):
        _c = self.get_config()
        _c["run"] = "update"
        self.run_state.emit(_c)
        del _c["run"]

    def get_config(self):
        return self._config

    def set_push_button(self, fl):
        # 只在从停止变为开始或从开始变为停止时记录
        if self.islive != fl:
            action = "启动" if fl else "停止"
            logging.debug(f"设备按钮状态变更: {action}")

        if fl:
            self.pushButton.setText(QCoreApplication.translate("Form", "停止", None))
            self.datasheet["task"] = False
            self.islive = True
        else:
            self.pushButton.setText(QCoreApplication.translate("Form", "开始", None))
            self.datasheet["task"] = True
            self.islive = False

    def modify_device(self):
        print(
            f"点击修改设备按钮 - 当前状态: islive={self.islive}, datasheet={self.datasheet}"
        )

        if self.islive:
            print("准备停止任务...")
            _c = self.get_config()
            _c["run"] = "stop"

            # 禁用按钮防止重复点击
            self.pushButton.setDisabled(True)

            # 更新状态指示器
            self.datasheet["comStatus"] = 0
            self.datasheet["netStatus"] = 0
            self.setStates()

            # 清空数据显示
            self.lcdNumber.setText("0")
            self.lcdNumber_2.setText("0")
            self.recv_size.setText("0B")
            self.send_size.setText("0B")

            # 发送停止信号
            logging.info(f"发送停止信号: {_c}")
            self.run_state.emit(_c)

            # 清理状态
            del _c["run"]
            if self.datasheet.get("run"):
                del self.datasheet["run"]

            # 重新启用按钮并更新状态
            self.pushButton.setDisabled(False)
            self.islive = False
            logging.info("停止任务处理完成，状态已重置")

        else:
            print("准备启动任务...")
            _c = self.get_config()
            print(f"发送启动信号: {_c}")
            self.run_state.emit(_c)
            print("启动任务处理完成")

    def setupUi(self, Form):
        self.gridLayout = QGridLayout(Form)
        self.gridLayout.setObjectName("gridLayout")
        self.gridLayout.setRowStretch(0, 1)
        self.gridLayout.setRowStretch(1, 1)
        self.gridLayout.setRowStretch(2, 1)
        self.gridLayout.setRowStretch(3, 1)
        self.gridLayout.setRowStretch(4, 1)
        self.gridLayout.setRowStretch(5, 1)
        # 设备的标识名称
        self.checkBox = QCheckBox(Form)
        self.checkBox.setObjectName("checkBox")
        self.gridLayout.addWidget(self.checkBox, 0, 0, 1, 2)
        # 开始/停止
        self.pushButton = QPushButton(Form)
        self.pushButton.setObjectName("pushButton")
        self.pushButton.clicked.connect(self.modify_device)
        self.gridLayout.addWidget(self.pushButton, 0, 5, 1, 1)
        # 设备名称
        self.label_20 = QLabel(Form)
        self.label_20.setObjectName("label_20")
        self.gridLayout.addWidget(self.label_20, 1, 0, 1, 1)
        # 展示设备名称
        self.device_name_display = QLabel(Form)
        self.device_name_display.setObjectName("device_name_display")
        self.gridLayout.addWidget(self.device_name_display, 1, 1, 1, 1)
        # 挂载点
        self.label_11 = QLabel(Form)
        self.label_11.setObjectName("label_11")
        self.gridLayout.addWidget(self.label_11, 1, 3, 1, 2)
        # 配置按钮
        self.pushButton_2 = QPushButton(Form)
        self.pushButton_2.setObjectName("pushButton_2")
        self.gridLayout.addWidget(self.pushButton_2, 1, 5, 1, 1)
        # 定位状态标题
        self.label = QLabel(Form)
        self.label.setObjectName("label")
        self.gridLayout.addWidget(self.label, 2, 0, 1, 1)
        # 固定
        self.label_2 = QLabel(Form)
        self.label_2.setObjectName("label_2")
        self.gridLayout.addWidget(self.label_2, 2, 1, 1, 1)
        # 串口信息
        self.label_5 = QLabel(Form)
        self.label_5.setObjectName("label_5")
        self.gridLayout.addWidget(self.label_5, 3, 0, 1, 1)
        # 串口号
        self.label_6 = QLabel(Form)
        self.label_6.setObjectName("label_6")
        self.gridLayout.addWidget(self.label_6, 3, 1, 1, 1)
        # 绿色的圆形标识
        self.label_8 = QLabel(Form)
        self.label_8.setObjectName("label_8")
        self.gridLayout.addWidget(self.label_8, 3, 3, 1, 1)
        # 卫星数
        self.label_3 = QLabel(Form)
        self.label_3.setObjectName("label_3")
        self.gridLayout.addWidget(self.label_3, 3, 4, 1, 1)
        # 卫星数量数字
        self.lcdNumber = QLabel(Form)
        self.lcdNumber.setObjectName("xx")
        self.gridLayout.addWidget(self.lcdNumber, 3, 5, 1, 1)
        # 差分信息
        self.label_9 = QLabel(Form)
        self.label_9.setObjectName("label_9")
        self.gridLayout.addWidget(self.label_9, 4, 0, 1, 1)
        # 账号
        self.label_10 = QLabel(Form)
        self.label_10.setObjectName("label_10")
        self.gridLayout.addWidget(self.label_10, 4, 1, 1, 1)
        # 差分连接状态（圆形标识）
        self.label_13 = QLabel(Form)
        self.label_13.setObjectName("label_13")
        self.gridLayout.addWidget(self.label_13, 4, 3, 1, 1)
        # 龄期
        self.label_4 = QLabel(Form)
        self.label_4.setObjectName("label_4")
        self.gridLayout.addWidget(self.label_4, 4, 4, 1, 1)
        # 龄期数字
        self.lcdNumber_2 = QLabel(Form)
        self.lcdNumber_2.setObjectName("xx_2")
        self.gridLayout.addWidget(self.lcdNumber_2, 4, 5, 1, 1)
        # self.gridLayout.addWidget(self.label_4, 4, 4, 1, 1)
        # 接收
        self.label_14 = QLabel(Form)
        self.label_14.setObjectName("label_14")
        self.gridLayout.addWidget(self.label_14, 5, 0, 1, 1)
        # 接收的数据量
        self.recv_size = QLabel(Form)
        self.recv_size.setObjectName("label_15")
        self.gridLayout.addWidget(self.recv_size, 5, 1, 1, 1)
        # 上传
        self.label_17 = QLabel(Form)
        self.label_17.setObjectName("label_17")
        self.gridLayout.addWidget(self.label_17, 5, 3, 1, 1)
        # 上传的数据量
        self.send_size = QLabel(Form)
        self.send_size.setObjectName("label_18")
        self.gridLayout.addWidget(self.send_size, 5, 4, 1, 1)
        # 点击配置按钮，弹出配置编辑弹窗
        self.pushButton_2.clicked.connect(self.edit_config)
        # 更新开始和停止按钮
        self.self_state.connect(self.set_push_button)
        # 调用显示页面信息方法
        self.retranslateUi(Form)
        # 自动连接事件和槽函数
        QMetaObject.connectSlotsByName(Form)

    def edit_config(self):
        wind = DeviceConfigWidgets(self)
        wind.init_current_device(self._config)
        wind.show()
        wind.feedback_button.accepted.connect(wind.on_accepted)
        wind.feedback_button.rejected.connect(wind.reject)
        wind.current_page_config.connect(self.update_config)
        self.set_display_content()
        logging.debug("保存到文件")
        # 更新完成后需要先停止已经在运行的任务，然后将新的任务更新给后台

    def setStates(self, color="gray"):
        _tmp = None
        for status, widget_ in (
            (self.datasheet.get("comStatus", 0), self.label_8),
            (self.datasheet.get("netStatus", 0), self.label_13),
        ):
            _tmp = _tmp or widget_
            if status:
                widget_.setPixmap(create_circle_image(_tmp, color))
            else:
                widget_.setPixmap(create_circle_image(_tmp, "grey"))
        config = self._config
        try:
            age = float(self.datasheet.get("age", 0))
        except Exception:
            age = 0
        return {
            "name": config.get("device_serial"),
            "state": self.datasheet.get("state"),
            "recv": float(self.datasheet.get("recv", 0)),
            "rtcm": float(self.datasheet.get("rtcm", 0)),
            "age": age,
            "task": self.islive,
        }

    def set_display_content(self):
        self.lcdNumber.setText(f"{int(self.datasheet.get('nsat') or 0)}")
        # 龄期
        self.lcdNumber_2.setText(f"{float(self.datasheet.get('age') or '0')}")
        self.label_2.setText(self.datasheet.get("state", "nan"))
        # 数据量
        # 根据保存的文件进行判断
        try:
            self.send_size.setText(f"{size_format(self.datasheet.get('recv', 0))}")
            # logging.debug(self.datasheet)
            self.recv_size.setText(f"{size_format(self.datasheet.get('rtcm', 0))}")
        except FileNotFoundError as e:
            ...

        for row in range(self.gridLayout.rowCount()):
            # print('==>',row)
            for column in range(self.gridLayout.columnCount()):
                item = self.gridLayout.itemAtPosition(row, column)
                if item:
                    # print(item.widget(),column,item.sizeHint())
                    ...
            # print('*'*40)
        # 调用父亲的方法将配置保存
        # self.pr.save_config()

    def retranslateUi(self, Form):
        Form.setWindowTitle(QCoreApplication.translate("Form", "设备信息", None))
        self.label_4.setText(QCoreApplication.translate("Form", "龄期:", None))
        self.label_9.setText(QCoreApplication.translate("Form", "差分信息:", None))
        self.label_10.setText(QCoreApplication.translate("Form", "账号", None))
        self.send_size.setText("0B")
        self.label_6.setText(QCoreApplication.translate("Form", "串口号", None))
        self.label_17.setText(QCoreApplication.translate("Form", "上传:", None))
        self.checkBox.setText(QCoreApplication.translate("Form", "设备名称", None))
        self.label_11.setText(QCoreApplication.translate("Form", "挂载点:", None))

        self.recv_size.setText("0B")
        self.label_14.setText(QCoreApplication.translate("Form", "接收:", None))
        self.label.setText(QCoreApplication.translate("Form", "定位状态:", None))
        self.label_3.setText(QCoreApplication.translate("Form", "卫星数:", None))

        self.label_5.setText(QCoreApplication.translate("Form", "串口信息:", None))
        self.label_2.setText(QCoreApplication.translate("Form", "固定", None))
        self.pushButton_2.setText(QCoreApplication.translate("Form", "配置", None))
        self.pushButton.setText(QCoreApplication.translate("Form", "开始", None))

        self.label_8.setPixmap(create_circle_image(self.label_8, "green"))
        self.label_8.setToolTip("串口连接状态")
        self.label_13.setPixmap(create_circle_image(self.label_13, "grey"))
        self.label_13.setToolTip("差分连接状态")
        self.label_20.setText(QCoreApplication.translate("Form", "设备名称：", None))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QPen(Qt.black, 2))
        painter.drawRect(self.rect())
