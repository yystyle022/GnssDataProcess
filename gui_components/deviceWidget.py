import base64
import json
import logging
import sys
import os
import time
import uuid
from itertools import chain
from socket import socket
import yaml
import serial
from PySide6.QtGui import QPainter, QIntValidator
from PySide6.QtNetwork import QTcpSocket, QAbstractSocket
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QVBoxLayout,
    QWidget,
    QGroupBox,
    QGridLayout,
    QComboBox,
    QLabel,
    QSplitter,
    QSizePolicy,
    QDialog,
    QPushButton,
    QLineEdit,
    QTextEdit,
    QCheckBox,
    QSpinBox,
    QToolTip,
    QMessageBox,
    QFileDialog,
    QButtonGroup,
    QDialogButtonBox,
    QPlainTextEdit,
)
from PySide6.QtCore import (
    Qt,
    Signal,
    QSize,
    QMetaObject,
    QCoreApplication,
    Slot,
    QObject,
    QThread,
)
from PySide6.QtSerialPort import QSerialPortInfo, QSerialPort

import serial.tools.list_ports as list_ports
from serial import Serial


def is_serial_in_use(port):
    try:
        serial.Serial(port)
        return False
    except serial.SerialException:
        return True


class AddDeviceFrame(QFrame):
    clicked = Signal()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setMouseTracking(True)
        self.svgRenderer = QSvgRenderer(":/icon/icon/add.svg")
        self.setStyleSheet("border:2px solid black;")
        # self.setFrameStyle(QFrame.Box)
        # self.setLineWidth(2)
        layout = QVBoxLayout()
        self.setLayout(layout)
        self.resize_started = False

        self.singnal = Signal()

    def paintEvent(self, event):
        painter = QPainter(self)
        self.svgRenderer.render(painter)
        # print("Paint event")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.resize_started = True
            self.resize_start_pos = event.pos()
            self.clicked.emit()
        # print("mousePressEvent",self)
        # 点击弹出一个链接设备配置的窗口
        # print("exit")

    def mouseMoveEvent(self, event):
        if self.resize_started and False:
            delta = event.pos() - self.resize_start_pos
            self.resize(self.width() + delta.x(), self.height() + delta.y())
            self.resize_start_pos = event.pos()
        # print("mouseMoveEvent",self)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.resize_started = False
        # print("mouseReleaseEvent", self)


class DeviceConfigWidgets(QDialog):
    current_page_config = Signal(dict)

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

        # 添加历史记录相关属性
        self.login_history_file = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "config",
            "diff_login_history.json",
        )
        self.max_history = 5
        self.login_history = self.load_login_history()

        self.setupUi(self)
        self.setWindowTitle("设备配置")
        self.initialize_seri()

    def load_login_history(self):
        """加载登录历史记录"""
        try:
            if os.path.exists(self.login_history_file):
                with open(self.login_history_file, "r") as f:
                    return json.load(f)
            return []
        except Exception:
            return []

    def save_login_history(self, username, password):
        """保存登录历史记录"""
        # 删除已存在的相同账号记录
        self.login_history = [
            h for h in self.login_history if h["username"] != username
        ]

        # 添加新记录到开头
        self.login_history.insert(0, {"username": username, "password": password})

        # 保持最大记录数为5
        self.login_history = self.login_history[: self.max_history]

        # 保存到文件
        try:
            with open(self.login_history_file, "w") as f:
                json.dump(self.login_history, f)
        except Exception:
            pass

    def setupUi(self, Form):
        if not Form.objectName():
            Form.setObjectName("Form")
        sizePolicy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        sizePolicy.setHorizontalStretch(1)
        sizePolicy.setVerticalStretch(1)
        sizePolicy.setHeightForWidth(False)
        Form.setSizePolicy(sizePolicy)
        self.verticalLayout = QVBoxLayout(Form)
        self.verticalLayout.setObjectName("verticalLayout")
        self.groupBox = QGroupBox(Form)
        self.groupBox.setObjectName("groupBox")
        self.gridLayout = QGridLayout(self.groupBox)
        self.gridLayout.setObjectName("gridLayout")
        # 拓展名
        self.label_4 = QLabel(self.groupBox)
        self.label_4.setObjectName("label_4")
        self.label_4.hide()

        self.lineEdit = QLineEdit(self.groupBox)
        self.lineEdit.setObjectName("lineEdit")
        self.lineEdit.hide()
        # 设备名称
        self.label_2 = QLabel(self.groupBox)
        self.label_2.setObjectName("label_2")

        self.gridLayout.addWidget(self.label_2, 2, 0, 1, 1)
        self.comboBox_2 = QComboBox(self.groupBox)
        self.comboBox_2.setObjectName("comboBox_2")
        self.comboBox_2.setEditable(True)
        self.gridLayout.addWidget(self.comboBox_2, 2, 1, 1, 2)
        # 服务类型
        self.server_name = QLabel(self.groupBox)
        self.server_name.setObjectName("server_name")
        self.gridLayout.addWidget(self.server_name, 2, 3, 1, 1)
        self.server_name_combo = QComboBox(self.groupBox)
        self.server_name_combo.setEditable(True)
        self.gridLayout.addWidget(self.server_name_combo, 2, 4, 1, 2)
        self.label_10 = QLabel(self.groupBox)
        self.label_10.setObjectName("label_10")
        self.gridLayout.addWidget(self.label_10, 3, 0, 1, 1)
        # 串口的编号
        self.serialbutton = QComboBox(self.groupBox)
        self.serialbutton.setObjectName("serialbutton")
        self.gridLayout.addWidget(self.serialbutton, 3, 1, 1, 2)
        self.label_11 = QLabel(self.groupBox)
        self.label_11.setObjectName("label_11")
        self.gridLayout.addWidget(self.label_11, 3, 3, 1, 1)
        self.baudrates_comboBox = QComboBox(self.groupBox)
        self.baudrates_comboBox.setObjectName("baudrates_comboBox")
        self.gridLayout.addWidget(self.baudrates_comboBox, 3, 4, 1, 2)

        # 命令输入
        self.label_3 = QLabel(self.groupBox)
        self.label_3.setObjectName("label_3")
        self.gridLayout.addWidget(self.label_3, 5, 0, 1, 1)
        self.instructionEdit = QPlainTextEdit(self.groupBox)
        self.instructionEdit.setFixedHeight(
            self.instructionEdit.fontMetrics().height() * 1.5
        )
        self.instructionEdit.setObjectName("textEdit")
        self.gridLayout.addWidget(self.instructionEdit, 5, 1, 1, 2)
        self.instruction_msg = QLabel(self.groupBox)
        self.instruction_msg.setObjectName("instruction_msg")
        self.gridLayout.addWidget(self.instruction_msg, 5, 3, 1, 1)
        self.pushButton = QPushButton(self.groupBox)
        self.pushButton.setObjectName("pushButton")
        self.pushButton.clicked.connect(self.send_instruction)
        self.gridLayout.addWidget(self.pushButton, 5, 4, 1, 2)

        # 周期指令设置窗口  暂时关闭
        self.label_12 = QLabel(self.groupBox)
        self.label_12.setObjectName("label_12")
        self.label_12.hide()
        self.periodic_instruction_comboBox = QComboBox(self.groupBox)
        self.periodic_instruction_comboBox.hide()
        self.periodic_instruction_comboBox.setObjectName("comboBox_7")
        self.spinBox = QSpinBox(self.groupBox)
        self.spinBox.setObjectName("spinBox")
        self.spinBox.hide()
        self.gridLayout.setColumnStretch(0, 1)
        self.gridLayout.setColumnStretch(1, 1)
        self.gridLayout.setColumnStretch(2, 1)
        self.gridLayout.setColumnStretch(3, 1)
        self.gridLayout.setColumnStretch(4, 1)
        self.gridLayout.setColumnStretch(5, 1)
        self.verticalLayout.addWidget(self.groupBox)
        self.groupBox_2 = QGroupBox(Form)
        self.groupBox_2.setObjectName("groupBox_2")
        self.gridLayout_2 = QGridLayout(self.groupBox_2)
        self.gridLayout_2.setObjectName("gridLayout_2")
        # 设置差分的地址
        self.connect_group = QButtonGroup()
        self.checkBox = QCheckBox("网络")
        self.checkBox.setChecked(True)
        self.checkBox.setObjectName("checkBox")
        self.gridLayout_2.addWidget(self.checkBox, 0, 0, 1, 1)
        self.connect_group.addButton(self.checkBox)
        self.connect_group.buttonClicked.connect(self.difftimeserverenable)
        # 差分服务地址
        self.label_5 = QLabel(self.groupBox_2)
        self.label_5.setObjectName("label_5")
        self.gridLayout_2.addWidget(self.label_5, 1, 0, 1, 1)
        self.diffservercomboBox = QComboBox(self.groupBox_2)
        self.diffservercomboBox.setObjectName("diffservercomboBox")
        self.gridLayout_2.addWidget(self.diffservercomboBox, 1, 1, 1, 2)
        # 端口
        self.label_7 = QLabel(self.groupBox_2)
        self.label_7.setObjectName("label_7")
        self.gridLayout_2.addWidget(self.label_7, 1, 3, 1, 1)
        self.connectPort = QComboBox(self.groupBox_2)
        self.connectPort.setObjectName("connectPort")
        self.gridLayout_2.addWidget(self.connectPort, 1, 4, 1, 2)
        # 挂载点
        self.mountpoint_comboBox = QComboBox(self.groupBox_2)
        self.mountpoint_comboBox.setObjectName("mountpoint_comboBox")
        self.gridLayout_2.addWidget(self.mountpoint_comboBox, 2, 1, 1, 2)
        self.label_6 = QLabel(self.groupBox_2)
        self.label_6.setObjectName("label_6")
        self.gridLayout_2.addWidget(self.label_6, 2, 0, 1, 1)
        # 用户名密码
        self.label_8 = QLabel(self.groupBox_2)
        self.label_8.setObjectName("label_8")
        self.gridLayout_2.addWidget(self.label_8, 3, 0, 1, 1)
        self.usernameEdit = QComboBox(self.groupBox_2)
        self.usernameEdit.setEditable(True)
        self.usernameEdit.setObjectName("username")
        self.gridLayout_2.addWidget(self.usernameEdit, 3, 1, 1, 2)
        self.label_9 = QLabel(self.groupBox_2)
        self.label_9.setObjectName("label_9")
        self.gridLayout_2.addWidget(self.label_9, 3, 3, 1, 1)
        self.label_com0 = QLabel(self.groupBox_2)
        self.passwordEdit = QComboBox(self.groupBox_2)
        self.passwordEdit.setEditable(True)
        self.passwordEdit.setObjectName("passwordEdit")
        self.gridLayout_2.addWidget(self.passwordEdit, 3, 4, 1, 2)
        # 串口方式
        self.checkBox_com = QCheckBox("串口")
        self.gridLayout_2.addWidget(self.checkBox_com, 4, 0, 1, 1)
        self.connect_group.addButton(self.checkBox_com)
        self.label_com0.setObjectName("label_com0")
        self.gridLayout_2.addWidget(self.label_com0, 5, 0, 1, 1)
        self.combox1 = QComboBox(self.groupBox_2)
        self.combox1.setObjectName("combox1")
        self.gridLayout_2.addWidget(self.combox1, 5, 1, 1, 2)
        self.label_baudrates = QLabel(self.groupBox_2)
        self.label_baudrates.setObjectName("label_baudrates")
        self.gridLayout_2.addWidget(self.label_baudrates, 5, 3, 1, 1)
        self.baudrates_comboBox_1 = QComboBox(self.groupBox_2)
        self.baudrates_comboBox_1.setObjectName("baudrates_comboBox_1")
        self.gridLayout_2.addWidget(self.baudrates_comboBox_1, 5, 4, 1, 2)
        # self.gridLayout_2.addWidget(self.nortcm, 6, 0, 1, 1)
        self.gridLayout_2.setColumnStretch(0, 1)
        self.gridLayout_2.setColumnStretch(1, 1)
        self.gridLayout_2.setColumnStretch(2, 1)
        self.gridLayout_2.setColumnStretch(3, 1)
        self.gridLayout_2.setColumnStretch(4, 1)
        self.gridLayout_2.setColumnStretch(5, 1)
        # =>
        self.verticalLayout.addWidget(self.groupBox_2)
        self.groupBox_4 = QGroupBox(Form)
        self.groupBox_4.setObjectName("groupBox_4")
        self.gridLayout_4 = QGridLayout(self.groupBox_4)
        self.gridLayout_4.setObjectName("gridLayout_4")
        self.label_13 = QLabel(self.groupBox_4)
        self.label_13.setObjectName("label_13")
        self.gridLayout_4.addWidget(self.label_13, 0, 0, 1, 1)
        self.comboBox_8 = QComboBox(self.groupBox_4)
        self.comboBox_8.setObjectName("comboBox_8")
        self.gridLayout_4.addWidget(self.comboBox_8, 0, 1, 1, 1)
        self.label_14 = QLabel(self.groupBox_4)
        self.label_14.setObjectName("label_14")
        self.gridLayout_4.addWidget(self.label_14, 1, 0, 1, 1)
        self.pfilepath = QLineEdit(self.groupBox_4)
        self.pfilepath.setObjectName("pfilepath")
        self.gridLayout_4.addWidget(self.pfilepath, 1, 1, 1, 4)
        self.selectfilebtn = QPushButton(self.groupBox_4)
        self.selectfilebtn.setText("选择文件")
        self.gridLayout_4.addWidget(self.selectfilebtn, 1, 5, 1, 1)
        self.gridLayout_4.setColumnStretch(0, 1)
        self.gridLayout_4.setColumnStretch(1, 1)
        self.gridLayout_4.setColumnStretch(2, 1)
        self.gridLayout_4.setColumnStretch(3, 1)
        self.gridLayout_4.setColumnStretch(4, 1)
        self.gridLayout_4.setColumnStretch(5, 1)
        self.verticalLayout.addWidget(self.groupBox_4)
        self.feedback_button = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self.groupBox_4
        )
        self.verticalLayout.addWidget(self.feedback_button)
        self.retranslateUi(Form)
        QMetaObject.connectSlotsByName(Form)
        self.groupBox.setSizePolicy(sizePolicy)
        self.groupBox_2.setSizePolicy(sizePolicy)
        self.groupBox_4.setSizePolicy(sizePolicy)

        # 添加串口同步功能
        self.setup_serial_sync()

    # setupUi
    def retranslateUi(self, Form):
        Form.setWindowTitle(QCoreApplication.translate("Form", "Form", None))
        self.groupBox.setTitle(QCoreApplication.translate("Form", "设备配置", None))
        self.label_2.setText(QCoreApplication.translate("Form", "设备名称", None))
        # self.label.setText(QCoreApplication.translate("Form", '连接方式', None))
        self.server_name.setText(QCoreApplication.translate("Form", "服务类型", None))
        self.label_3.setText(QCoreApplication.translate("Form", "发送指令", None))
        self.label_4.setText(QCoreApplication.translate("Form", "扩展名", None))
        self.pushButton.setText(QCoreApplication.translate("Form", "发送", None))
        self.groupBox_2.setTitle(
            QCoreApplication.translate("Form", "差分服务配置", None)
        )
        # self.checkBox.setText(QCoreApplication.translate("Form", '启用差分服务', None))
        self.label_com0.setText(QCoreApplication.translate("Form", "设备串口", None))
        self.label_8.setText(QCoreApplication.translate("Form", "差分账号", None))
        self.label_5.setText(QCoreApplication.translate("Form", "服务地址", None))
        self.label_6.setText(QCoreApplication.translate("Form", "挂载点", None))
        self.label_7.setText(QCoreApplication.translate("Form", "服务端口", None))
        self.label_9.setText(QCoreApplication.translate("Form", "差分密码", None))
        # self.groupBox.setTitle(QCoreApplication.translate("Form", '串口配置', None))
        self.label_10.setText(QCoreApplication.translate("Form", "串口号", None))
        self.label_11.setText(QCoreApplication.translate("Form", "波特率", None))
        self.label_12.setText(QCoreApplication.translate("Form", "周期指令", None))
        self.groupBox_4.setTitle(QCoreApplication.translate("Form", "上传位置", None))
        self.label_13.setText(QCoreApplication.translate("Form", "连接方式", None))
        self.label_14.setText(QCoreApplication.translate("Form", "位置信息", None))
        self.label_baudrates.setText(QCoreApplication.translate("Form", "波特率", None))
        self.feedback_button.button(QDialogButtonBox.Ok).setText("确认")
        self.feedback_button.button(QDialogButtonBox.Cancel).setText("取消")

    def test_value(self):
        print("Testing value")
        self.lineEdit.setText(uuid.uuid4().hex[:4])
        # 设备初始化
        self.instructionEdit.setPlainText("dcdvd ewfwv\ndfsdfew\3ffeveeve")
        self.spinBox.setValue(2)
        self.periodic_instruction_comboBox.setCurrentText("efewwdwfe")
        # 差分服务的获取方式
        # self.checkBox.setCurrentIndex(1)
        self.diffservercomboBox.setCurrentText("test1-vrs.sixents.com")
        self.connectPort.lineEdit().setText("8002")
        self.mountpoint_comboBox.addItem("RTCM32_GRECJ2", "RTCM32_GRECJ2")
        self.usernameEdit.lineEdit().setText("aaaa-100001")
        self.passwordEdit.lineEdit().setText("123456")
        # 连接的串口号
        self.serialbutton.setCurrentIndex(12)
        self.baudrates_comboBox.currentText()
        self.combox1.setCurrentIndex(1)
        self.baudrates_comboBox_1.currentText()

        # 位置的方式
        self.comboBox_8.currentData()
        self.pfilepath.setText(r"F:\angledata\6#真值NMEA10HZ.txt")
        self.comboBox_2.addItem("诺瓦泰")
        self.server_name_combo.addItem("测试")

    def init_current_device(self, config):
        print("读取配置文件的配置信息为：", config)
        self.lineEdit.setText("")
        # 设备初始化
        self.instructionEdit.setPlainText(config.get("instruction", ""))
        self.spinBox.setValue(config.get("instruction_cycle_time", 2))
        self.periodic_instruction_comboBox.setCurrentText(
            config.get("periodic_instruction", 2)
        )
        # 差分服务的获取方式
        self.diffservercomboBox.setCurrentIndex(
            self.diffservercomboBox.findData(config.get("server", ""))
        )
        self.diffservercomboBox.lineEdit().setText(config.get("server", ""))
        self.connectPort.lineEdit().setText(config.get("server_port", ""))
        # 添加新的挂载点,不清空原有的
        mountpoint = config.get("mountpoint", "")
        if mountpoint:
            # 检查是否已存在该挂载点
            exists = False
            for i in range(self.mountpoint_comboBox.count()):
                if self.mountpoint_comboBox.itemText(i) == mountpoint:
                    exists = True
                    break
            # 如果不存在则添加
            if not exists:
                self.mountpoint_comboBox.addItem(mountpoint, mountpoint)
            # 设置当前选中的挂载点
            self.mountpoint_comboBox.setCurrentText(mountpoint)
        self.usernameEdit.lineEdit().setText(config.get("username", ""))
        self.passwordEdit.lineEdit().setText(config.get("password", ""))

        # 连接的串口号
        self.serialbutton.setCurrentIndex(
            self.serialbutton.findData(config.get("device_serial", ""))
        )
        self.baudrates_comboBox.setCurrentIndex(
            self.baudrates_comboBox.findData(config.get("baudrate"))
        )
        self.baudrates_comboBox_1.setCurrentIndex(
            self.baudrates_comboBox_1.findData(config.get("baudrate"))
        )
        rtcm_serial_index = self.combox1.findData(config.get("rtcm_serial", ""))
        if rtcm_serial_index != -1:
            self.combox1.setCurrentIndex(rtcm_serial_index)
        else:
            # 如果找不到，直接设置文本
            self.combox1.setCurrentText(config.get("rtcm_serial", ""))
        # 位置的方式
        self.comboBox_8.currentData()
        self.pfilepath.setText(config.get("gfile", ""))
        for btn in self.connect_group.buttons():
            btn.setChecked(False)
            if btn.text() == config.get("connect_method", ""):
                btn.setChecked(True)

    # setupUi
    @Slot()
    def set_mountpoint(self):
        if (
                len(self.diffservercomboBox.currentData()) > 0
                and len(self.connectPort.currentData()) > 0
        ):
            host = self.diffservercomboBox.currentText()
            port = int(self.connectPort.currentData())
            source_table = {}
            try:
                client = QTcpSocket()
                client.connectToHost(host, port)
                if client.waitForConnected(3000):
                    client.write(
                        b"GET / HTTP/1.1\r\nUser-Agent: NTRIP RTKLIB/2.4.3\r\nAccept: */*\r\nConnection: close"
                    )
                    if client.waitForBytesWritten(3000) and client.waitForReadyRead():
                        qbar = client.readAll()
                        for j in qbar.data().decode("utf-8").split():
                            if j.startswith("STR;"):
                                j = j.split(";")
                                mount_point = j[1]
                                source = j[4]

                                # source_table[mount_point+' '+source]=mount_point
                                # self.mountpoint_comboBox.addItem(mount_point+' '+source,mount_point)
                                self.mountpoint_comboBox.addItem(
                                    mount_point, mount_point
                                )
                        client.close()

                        return source_table

                msg = "请检查网络及地址"

            except QAbstractSocket.SocketError as e:
                msg = str(e)
            msg_box = QMessageBox()
            msg_box.setText(msg)
            msg_box.setIcon(QMessageBox.Information)
            msg_box.setWindowTitle("错误提示")
            msg_box.setStandardButtons(QMessageBox.Ok)
            msg_box.exec()

    def start_get_mountpoint(self):
        print(
            "测试",
            self.diffservercomboBox.currentText(),
            self.connectPort.currentData(),
        )
        if (
                len(self.diffservercomboBox.currentText()) > 0
                and len(self.connectPort.currentData()) > 0
                and (not self.diffservercomboBox.hasFocus())
                and (not self.connectPort.hasFocus())
        ):
            host = self.diffservercomboBox.currentData()
            port = int(self.connectPort.currentData())
            self.thred = GetMountPointWorker(host, port)
            self.thred.finished.connect(self.update_mountpoint)
            self.thred.start()

    @Slot(dict)
    def update_mountpoint(self, table):

        if table.get("msg") is None:
            for i in range(self.mountpoint_comboBox.count()):
                if self.mountpoint_comboBox.itemData(i) in table.keys():
                    table.pop(self.mountpoint_comboBox.itemData(i))
            for k, v in table.items():
                self.mountpoint_comboBox.addItem(k, v)
        else:
            self.altert_msg(table)

    def altert_msg(self, table):
        msg_box = QMessageBox()
        msg_box.setText(table.get("msg"))
        msg_box.setIcon(QMessageBox.Information)
        msg_box.setWindowTitle("错误提示")
        msg_box.setStandardButtons(QMessageBox.Ok)
        msg_box.exec()

    @Slot()
    def validate_port(self):
        port = self.connectPort.currentData()
        if port.isalnum() and int(port) <= 65535 and int(port) >= 0:
            self.connectPort.setToolTip("")
            self.connectPort.setStyleSheet("")
            # 是一个符合的端口
            # self.set_mountpoint()
        else:
            self.connectPort.setToolTip("输入错误！请输入1-65534之间的数字")
            self.connectPort.setStyleSheet("QLineEdit{border:1px solid red }")
            self.tips_1 = QToolTip().showText(
                self.connectPort.pos(), self.connectPort.toolTip()
            )

    def set_new_mountp_combo(self):
        if len(self.mountpoint_comboBox.currentText()) > 1:

            for it in range(self.mountpoint_comboBox.count()):
                if (
                        self.mountpoint_comboBox.itemData(it)
                        == self.mountpoint_comboBox.currentText()
                ):
                    return
            self.mountpoint_comboBox.addItem(
                self.mountpoint_comboBox.currentText(),
                self.mountpoint_comboBox.currentText(),
            )
            self.mountpoint_comboBox.setCurrentText(
                self.mountpoint_comboBox.currentText()
            )

    def difftimeserverenable(self, check):
        self.mountpoint_comboBox.setEnabled(False)
        self.diffservercomboBox.setEnabled(False)
        self.connectPort.setEnabled(False)
        self.passwordEdit.setEnabled(False)
        self.usernameEdit.setEnabled(False)
        self.baudrates_comboBox_1.setEnabled(False)
        self.combox1.setEnabled(False)
        logging.debug(f"选择的数据接收方式{check.text()}")
        if check.text() == "网络" and check.isChecked():
            self.mountpoint_comboBox.setEnabled(True)
            self.diffservercomboBox.setEnabled(True)
            self.connectPort.setEnabled(True)
            self.passwordEdit.setEnabled(True)
            self.usernameEdit.setEnabled(True)
        elif check.text() != "Nortcm" and not check.isChecked():
            return
        else:
            self.baudrates_comboBox_1.setEnabled(True)
            self.combox1.setEnabled(True)

    def get_selected_values(self, button_group):
        logging.debug(f"计数")
        selected_values = [None]
        for checkbox in button_group.buttons():

            if checkbox.isChecked():
                selected_values.append(checkbox.text())
        return selected_values[-1]

    def try_login(self):
        if (
                len(self.diffservercomboBox.currentText()) > 0
                and len(self.connectPort.currentData()) > 0
                and len(self.usernameEdit.currentText()) > 0
                and len(self.passwordEdit.currentText()) > 0
                and len(self.mountpoint_comboBox.currentData()) > 0
        ):
            # 尝试测试挂载点和用户名密码
            if hasattr(self, "thred"):
                delattr(self, "thred")
            self.thred = TryLoginWorker(
                self.diffservercomboBox.currentText(),
                self.connectPort.currentData(),
                self.mountpoint_comboBox.currentData(),
                self.usernameEdit.currentText(),
                self.passwordEdit.currentText(),
            )
            self.thred.finished.connect(self.altert_msg)
            self.thred.start()

    def select_point_file(self):
        file_dialog = QFileDialog()
        file_path, _ = file_dialog.getOpenFileName(self, "选择文件")
        if file_path:
            self.pfilepath.setText(file_path)

    def on_username_selected(self, index):
        if index >= 0:
            username = self.usernameEdit.currentText()
            # 从登录历史中查找对应的密码
            password = next(
                (
                    item["password"]
                    for item in self.login_history
                    if item["username"] == username
                ),
                "",
            )
            self.passwordEdit.lineEdit().setText(password)
            logging.debug(
                f"Selected username: {username}, set password: {'*' * len(password)}"
            )

    def initialize_seri(self):
        filename = os.path.join(
            os.path.join(os.path.dirname(sys.argv[0])), "config", "fileds.yml"
        )
        # 获取内置的值
        try:
            with open(filename, "r", encoding="utf-8") as f:
                fileds = yaml.load(f, Loader=yaml.FullLoader)
        except FileNotFoundError as e:
            fileds = {}

        # 设置设备名称
        cps = fileds.get("device_name", [])
        for port in cps:
            if isinstance(cps, dict):
                self.comboBox_2.addItem(str(cps[port]), str(port))
            else:
                self.comboBox_2.addItem(str(port), str(port))

        # 初始化波特率
        baudrates = QSerialPortInfo.standardBaudRates()
        for rate in chain(baudrates, fileds.get("baudrate", [])):
            self.baudrates_comboBox.addItem(str(rate), str(rate))
            self.baudrates_comboBox_1.addItem(str(rate), str(rate))

        self.baudrates_comboBox_1.setCurrentIndex(
            self.baudrates_comboBox.findData("115200")
        )
        self.baudrates_comboBox.setCurrentIndex(
            self.baudrates_comboBox.findData("115200")
        )
        self.baudrates_comboBox.setEditable(True)
        self.baudrates_comboBox_1.setEditable(True)

        # 初始化串口号
        for port, desc, hwid in list_ports.comports():
            if is_serial_in_use(port):
                desc = desc + "-已占用"
            self.serialbutton.addItem(desc, userData=port)
            self.combox1.addItem(desc, userData=port)

        # 周期指令设置窗口
        self.periodic_instruction_comboBox.setEditable(True)

        # 差分地址设置
        self.diffservercomboBox.setEditable(True)
        cps = fileds.get("server", [])
        for port in cps:
            if isinstance(cps, dict):
                self.diffservercomboBox.addItem(str(cps[port]), str(port))
            else:
                self.diffservercomboBox.addItem(str(port), str(port))

        # 服务器名称设置
        cps = fileds.get("server_name", [])
        for port in cps:
            if isinstance(cps, dict):
                self.server_name_combo.addItem(str(cps[port]), str(port))
            else:
                self.server_name_combo.addItem(str(port), str(port))

        # 网络端口设置
        cps = fileds.get("server_port", [])
        for port in cps:
            if isinstance(cps, dict):
                self.connectPort.addItem(str(cps[port]), str(port))
            else:
                self.connectPort.addItem(str(port), str(port))

        self.connectPort.setEditable(True)
        self.connectPort.setValidator(QIntValidator(1, 65535, self.connectPort))
        self.connectPort.lineEdit().textChanged.connect(self.validate_port)

        # 挂载点设置
        self.mountpoint_comboBox.setEditable(True)
        mountpoints = fileds.get("mountpoint", [])
        for mountpoint in mountpoints:
            if isinstance(mountpoints, dict):
                self.mountpoint_comboBox.addItem(
                    str(mountpoints[mountpoint]), str(mountpoint)
                )
            else:
                self.mountpoint_comboBox.addItem(str(mountpoint), str(mountpoint))

        # 差分账号设置
        self.usernameEdit.clear()
        self.passwordEdit.lineEdit().clear()  # 确保密码输入框为空

        # 添加历史账号但不自动选择
        self.usernameEdit.addItems([item["username"] for item in self.login_history])
        self.usernameEdit.setCurrentIndex(-1)  # 设置为未选择状态

        # 连接信号
        self.usernameEdit.currentIndexChanged.connect(self.on_username_selected)
        self.passwordEdit.lineEdit().editingFinished.connect(self.try_login)

        # GGA 来源
        self.comboBox_8.addItem("串口", "com")
        self.comboBox_8.addItem("文件", "file")
        self.comboBox_8.setCurrentIndex(self.comboBox_8.findData("com"))
        self.comboBox_8.currentIndexChanged.connect(self.coordinate_source)

        # 设置文件选择
        self.selectfilebtn.clicked.connect(self.select_point_file)

        # 获取已选择的连接方式
        self.get_selected_values(self.connect_group)

        # 设置默认连接方式
        for checkbox in self.connect_group.buttons():
            if checkbox.text() == fileds.get("connect_method", "网络"):
                self.difftimeserverenable(checkbox)
                checkbox.setChecked(True)

    def on_accepted(self):
        server_name = self.server_name_combo.currentText()
        for i in range(self.server_name_combo.count()):
            if self.server_name_combo.itemText(i) == server_name:
                server_name = self.server_name_combo.itemData(i)
                break

        device_name = self.comboBox_2.currentText()
        for j in range(self.comboBox_2.count()):
            if self.comboBox_2.itemText(j) == device_name:
                device_name = self.comboBox_2.itemData(j)
                break

        data_sheet = {
            # 扩展名
            "alias": self.lineEdit.text(),
            "server_name": server_name,
            "device_name": device_name,
            # 设备初始化
            "instruction": self.instructionEdit.toPlainText(),
            "instruction_cycle_time": self.spinBox.value(),
            "periodic_instruction": self.periodic_instruction_comboBox.currentData(),
            # 差分服务的获取方式
            "connect_method": self.get_selected_values(self.connect_group),
            "server": self.diffservercomboBox.lineEdit().text(),
            "server_port": self.connectPort.lineEdit().text(),
            "mountpoint": self.mountpoint_comboBox.lineEdit().text(),
            "username": self.usernameEdit.currentText(),
            "password": self.passwordEdit.currentText(),
            # 连接的串口号
            "device_serial": self.serialbutton.currentData(),
            "baudrate": self.baudrates_comboBox.currentData(),
            "rtcm_serial": self.combox1.currentData(),
            "rtcm_baudrate": self.baudrates_comboBox_1.currentData(),
            # 位置的方式
            "gga_source": self.comboBox_8.currentData(),
            "gfile": self.pfilepath.text(),
        }

        msg = ""
        for k, v in [("server_name", "服务类型"), ("device_name", "设备名称")]:
            if (data_sheet.get(k) or "") == "":
                msg += f"请检查{v}\r\n"

        if data_sheet.get("connect_method") == "网络":
            for k, v in [
                ("server", "服务地址"),
                ("server_port", "服务端口"),
                ("mountpoint", "挂载点"),
            ]:
                if (data_sheet.get(k) or "") == "":
                    msg += f"请检查{v}\r\n"

            # 只有在所有必填项都填写完整时，才进行一次网络验证
            if not msg:  # 没有错误信息，说明所有字段都填写了
                print("执行网络连接验证...")
                n = TryLoginWorker(
                    self.diffservercomboBox.currentText(),
                    self.connectPort.currentData(),
                    self.mountpoint_comboBox.currentData(),
                    self.usernameEdit.currentText(),
                    self.passwordEdit.currentText(),
                )
                msg = n.run() or ""

                # 保存登录历史
                if (
                        not msg
                        and self.usernameEdit.currentText()
                        and self.passwordEdit.currentText()
                ):
                    self.save_login_history(
                        self.usernameEdit.currentText(),
                        self.passwordEdit.currentText(),
                    )

        elif data_sheet.get("connect_method") == "Nortcm":
            pass
        else:
            for k, v in [("rtcm_serial", "差分端口"), ("rtcm_baudrate", "差分波特率")]:
                if (data_sheet.get(k) or "") == "":
                    msg += f"请检查{v}\r\n"

        for k, v in [("device_serial", "串口号"), ("baudrate", "波特率")]:
            if (data_sheet.get(k) or "") == "":
                msg += f"请检查{v}\r\n"

        if len(msg) > 0:
            QMessageBox.warning(self, "警告", msg, QMessageBox.Ok)
            return
        print("发送配置信息到面板首页：", data_sheet)
        self.accept()
        self.current_page_config.emit(data_sheet)

    def set_device_default_value(self, initialValues: dict):
        # 设置初始化值
        for key, v in initialValues.items():
            if not hasattr(self, key):
                continue
            component = getattr(self, key)
            if isinstance(component, QLineEdit):
                component.setText(v)
            elif isinstance(component, QComboBox):
                component.setCurrentText(v)
            elif isinstance(component, QTextEdit):
                component.setText(v)
            elif isinstance(component, QCheckBox):
                component.setEnabled(v)
            elif isinstance(component, QButtonGroup):
                continue
            else:
                continue

    def coordinate_source(self):
        if self.comboBox_8.currentData() == "com":
            flag = False
        else:
            flag = True
        self.selectfilebtn.setEnabled(flag)
        self.pfilepath.setEnabled(flag)

    def send_instruction(self):
        instruction = self.instructionEdit.toPlainText()
        serno = self.serialbutton.currentData()
        serbur = self.baudrates_comboBox.currentText()

        try:
            device = serial.Serial(port=serno, baudrate=serbur)
            device.timeout = 1
            device.write_timeout = 1
            # device.writeTimeout
            lines = instruction.encode("utf-8")
            device.writelines(instruction.encode("utf-8").split(b"\n"))
            # time.sleep(2)
            # device.write(b'ces')
            device.flush()
            result = device.readline()
            print(result)
            self.instruction_msg.setText("OK")
            device.close()
        except serial.SerialException as e:
            print(e)
            self.instruction_msg.setText(str(e))

    def setup_serial_sync(self):
        """设置串口同步功能"""
        # 连接信号，实现串口选择的双向同步
        self.serialbutton.currentIndexChanged.connect(self.sync_device_serial_to_rtcm)
        self.combox1.currentIndexChanged.connect(self.sync_rtcm_serial_to_device)

    def sync_device_serial_to_rtcm(self):
        """同步设备串口到RTCM串口"""
        try:
            # 暂时断开信号，避免循环触发
            self.combox1.currentIndexChanged.disconnect(self.sync_rtcm_serial_to_device)

            # 获取设备串口的当前选择
            device_serial_data = self.serialbutton.currentData()

            # 在RTCM串口中查找相同的串口
            rtcm_index = self.combox1.findData(device_serial_data)
            if rtcm_index != -1:
                self.combox1.setCurrentIndex(rtcm_index)

            # 重新连接信号
            self.combox1.currentIndexChanged.connect(self.sync_rtcm_serial_to_device)

        except Exception:
            # 确保重新连接信号
            try:
                self.combox1.currentIndexChanged.connect(
                    self.sync_rtcm_serial_to_device
                )
            except:
                pass

    def sync_rtcm_serial_to_device(self):
        """同步RTCM串口到设备串口"""
        try:
            # 暂时断开信号，避免循环触发
            self.serialbutton.currentIndexChanged.disconnect(
                self.sync_device_serial_to_rtcm
            )

            # 获取RTCM串口的当前选择
            rtcm_serial_data = self.combox1.currentData()

            # 在设备串口中查找相同的串口
            device_index = self.serialbutton.findData(rtcm_serial_data)
            if device_index != -1:
                self.serialbutton.setCurrentIndex(device_index)

            # 重新连接信号
            self.serialbutton.currentIndexChanged.connect(
                self.sync_device_serial_to_rtcm
            )

        except Exception:
            # 确保重新连接信号
            try:
                self.serialbutton.currentIndexChanged.connect(
                    self.sync_device_serial_to_rtcm
                )
            except:
                pass


class GetMountPointWorker(QThread):
    finished = Signal(dict)
    exception = Signal(str)

    def __init__(self, host, port):
        super().__init__()
        self.host = host
        self.port = port

    def run(self) -> None:
        source_table = {}
        try:
            client = QTcpSocket()
            client.connectToHost(self.host, self.port)
            if client.waitForConnected(3000):
                client.write(
                    b"GET / HTTP/1.0\r\nUser-Agent: NTRIP RTKLIB/2.4.3\r\nAccept: */*\r\nConnection: close\r\n\r\n"
                )
                if client.waitForBytesWritten(3000) and client.waitForReadyRead():
                    qbar = client.readAll()
                    for j in qbar.data().decode("utf-8").split():
                        if j.startswith("STR;"):
                            j = j.split(";")
                            mount_point = j[1]
                            source = j[4]
                            # source_table[mount_point+' '+source]=mount_point
                            source_table[mount_point] = mount_point
                            # self.mountpoint_comboBox.addItem(mount_point + ' ' + source, mount_point)
                    client.close()
                    self.finished.emit(source_table)
                    return
            msg = "请检查网络及地址"

        except QAbstractSocket.SocketError as e:
            msg = str(e)
        # self.exception.emit(msg)

        self.finished.emit({"msg": msg})


class TryLoginWorker(QThread):
    finished = Signal(dict)

    def __init__(self, host, port, mountpoint, username, passwd):
        super().__init__()
        self.host = host
        self.port = int(port)
        self.mountpoint = mountpoint
        self.username = username
        self.passwd = passwd

    def run(self) -> None:
        try:
            client = QTcpSocket()
            client.connectToHost(self.host, self.port)
            if client.waitForConnected(3000):
                strUser = "%s:%s" % (self.username, self.passwd)
                bytesUser = base64.b64encode(strUser.encode("utf-8"))
                strLogin = (
                        "GET /%s HTTP/1.0\r\nUser-Agent: NTRIP GeneralSurvey/2.90\r\nAccept: */*\r\nAuthorization: Basic %s\r\nConnection: close\r\n\r\n"
                        % (self.mountpoint, bytesUser.decode())
                )
                client.write(strLogin.encode("utf-8"))
                if client.waitForBytesWritten(3000) and client.waitForReadyRead():
                    qbar = client.readAll()
                    print(qbar)
                    if qbar.data().startswith(b"ICY 200 OK"):
                        client.close()
                        return
                    msg = qbar.data().decode("utf-8")
            msg = "请检查网络及地址"
        except QAbstractSocket.SocketError as e:
            msg = str(e)

        self.finished.emit({"msg": msg})
        return msg


def test_main():
    import sys
    from PySide6 import QtWidgets

    app = QtWidgets.QApplication(
        sys.argv
    )  # 创建一个QApplication，也就是你要开发的软件app
    # MainWindow = QtWidgets.QDialog()  # 创建一个QMainWindow，用来装载你需要的各种组件、控件
    # MainWindow = QtWidgets.QWidget()        # 创建一个QMainWindow，用来装载你需要的各种组件、控件
    ui = DeviceConfigWidgets()  # ui是你创建的ui类的实例化对象
    # ui.setupUi(MainWindow)  # 执行类中的setupUi方法，方法的参数是第二步中创建的QMainWindow
    ui.show()  # 执行QMainWindow的show()方法，显示这个QMainWindow
    # ui.initialize_seri()
    sys.exit(app.exec_())  # 使用exit()或者点击关闭按钮退出QApplication


if __name__ == "__main__":
    import sys
    from PySide6 import QtWidgets

    app = QtWidgets.QApplication(
        sys.argv
    )  # 创建一个QApplication，也就是你要开发的软件app
    # MainWindow = QtWidgets.QDialog()  # 创建一个QMainWindow，用来装载你需要的各种组件、控件
    # MainWindow = QtWidgets.QWidget()        # 创建一个QMainWindow，用来装载你需要的各种组件、控件
    ui = DeviceConfigWidgets()  # ui是你创建的ui类的实例化对象
    # ui.setupUi(MainWindow)  # 执行类中的setupUi方法，方法的参数是第二步中创建的QMainWindow
    ui.show()  # 执行QMainWindow的show()方法，显示这个QMainWindow
    # ui.initialize_seri()
    sys.exit(app.exec_())  # 使用exit()或者点击关闭按钮退出QApplication
