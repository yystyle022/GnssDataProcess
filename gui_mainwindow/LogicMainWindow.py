import re
import datetime
import json
import logging
import os.path
import queue
import time
import uuid
import yaml
from io import BytesIO
from itertools import chain
from functools import partial
from PySide6.QtGui import QFont
from pynmeagps import NMEAReader
from config.config import LOGGIN_LEVEL
from core.convert import ConvertThread
from core.project import projectmanager
from multiprocessing.managers import RemoteError
from core.TaskBackground import DataCollectProcess
from gui_components.MyFileDialog import FileBrowserWindow
from gui_components.NMEApannel import NMEAMDialog
from gui_components.deviceWidget import DeviceConfigWidgets
from gui_components.device_pannel import DevicePannel_Form
from gui_components.earlyWidget import EarlyWidget
from gui_components.versionWidget import VersionDialog
from gui_mainwindow.ui_MainWindow import Ui_MainWindow
from gui_plan.LogicPagePlan import LogicPagePlan
from PySide6.QtWebEngineWidgets import QWebEngineView
from multiprocessing import Manager, Pipe, current_process
from gui_components.online_report_widget import OnlineReportWidget
from gui_components.project_create_widget import CreateProjectDialog
from gui_components.taglablelist import TagListWidget, TagListWidgetItem
from core.current_background import SharedVar, SyncCurrentBackground
from core.report_backend import AnalysisReport, DimensionAnalysisReport
from gui_components.MQLineEdit import MQLineEdit, SQLineEdit, FolderQLineEdit
from PySide6.QtWebEngineCore import QWebEngineSettings, QWebEngineScript
from PySide6.QtGui import (
    QIcon,
    QColor,
    QAction,
    QStandardItemModel,
    QStandardItem,
    QPixmap,
)
from PySide6.QtCore import (
    QSize,
    Slot,
    QEvent,
    Qt,
    QObject,
    QTimer,
    QThread,
    Signal,
    QUrl,
    QProcess,
)
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QMenu,
    QFileDialog,
    QMenuBar,
    QCheckBox,
    QTextEdit,
    QGridLayout,
    QGroupBox,
    QTableView,
    QListView,
    QComboBox,
    QSpinBox,
    QButtonGroup,
    QListWidgetItem,
    QHeaderView,
    QApplication,
    QDialog,
    QVBoxLayout,
    QLineEdit,
    QPushButton,
    QLabel,
    QMessageBox,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
)
from core.analyze import (
    CalculationThread,
    read_data2serise,
    leachThread,
    MergeThread,
    AgingThread,
    in_precision_Thread,
    orientation_precision_Thread,
    LockTimeReleaseThread,
    Precision_Thread,
    thinning_Thread,
)

top_path = os.path.dirname(os.path.abspath(__file__))
logging.basicConfig(
    format="%(asctime)s - %(filename)s - %(funcName)s - %(levelname)s - %(lineno)d - %(message)s",
    level=getattr(logging, LOGGIN_LEVEL),
)


class LogicMainWindow(QMainWindow, Ui_MainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.is_processing = False  # 初始化任务状态
        self.current_open_path = None  # 添加变量来存储当前打开的项目路径
        self.setupUi(self)
        self.setWindowTitle("GNSS定位数据采集及分析软件 v1.0.0")
        self.setWindowIcon(QIcon(":/icon/icon/sixents.ico"))
        icon = QIcon()
        icon.addFile(":/icon/icon/caret-right.svg", QSize(), QIcon.Normal, QIcon.On)
        self.pagePlan = LogicPagePlan()
        # 设置菜单栏
        self.set_current_menu()
        self.config = {}
        # 用于存储Cariad参数
        self.cariad_values = None
        # 添加一个页面的方法
        # self.tabWidgetModels.addTab(self.pagePlan, icon, "Plan")
        # 放到第几个界面
        self.tabWidgetModels.setCurrentIndex(0)
        # 配置 tabwidgets
        self.tabwidgets_func()
        self.plus_device.clicked.connect(self.create_devices)
        self.installEventFilter(self)
        self.update_timer = QTimer()
        self.update_timer.timeout.connect(self.lookup_devices_status)
        self.update_timer.start(1000)
        self.pageModel_1.task_pip = Pipe()
        mp = Manager()
        self.mp = mp
        self.early_queue = self.mp.Queue()
        setattr(self.pageModel_1, "p1mp", mp)
        self.pageModel_1.task_queue = mp.Queue()
        reverse_queue = mp.Queue()
        self.create_early_page()
        self.pageModel_1.run_number = 0
        self.pageModel_1.task_handle = DataCollectProcess(
            self.pageModel_1.task_pip, self.pageModel_1.task_queue, reverse_queue
        )
        self.pageModel_1.task_reverse_queue = reverse_queue
        self.pageModel_1.syncT = SYncDevices(self.deviceQGridLayout, reverse_queue)
        self.pageModel_1.syncT.show_message.connect(self.show_message)
        self.pageModel_1.syncT.daemon = True
        self.pageModel_1.syncT.start()
        self.pageModel_1.task_handle.daemon = True
        self.pageModel_1.task_handle.start()
        if not hasattr(self.pageModel_1, "msgboxs"):
            setattr(self.pageModel_1, "msgboxs", {})
        else:
            delattr(self.pageModel_1, "msgboxs")
            setattr(self.pageModel_1, "msgboxs", {})
        # 数据分析任务同步的线程
        self.scb = SyncCurrentBackground(SharedVar.TASKPUSH, SharedVar.TASKPOP)
        self.scb.start()

    def open_ask(self):
        # 上次打开的文件为
        print("self.last_open_path", self.last_open_path)
        if len(self.last_open_path or "") == 0:
            return
        msg = QMessageBox()
        msg.setWindowFlag(Qt.WindowStaysOnTopHint)
        result = msg.question(
            self,
            "打开关闭前最后一次的项目",
            f"最后一次打开的项目为{self.last_open_path},是否重新打开？",
            QMessageBox.Yes | QMessageBox.No,
        )
        del msg
        if result == QMessageBox.Yes:
            self.set_project_config(self.last_open_path)

    def add_project_menu(self):
        # 项目菜单
        self.project_menu = QMenu(self.menubar)
        self.project_menu.setObjectName("menu")
        self.project_menu.setTitle("项目")

        self.actionm1 = QAction(self)
        self.actionm1.setObjectName("actionm1")
        self.actionm1.setText("新建项目")
        self.actionm1.triggered.connect(self.create_project)

        self.actionm2 = QAction(self)
        self.actionm2.setObjectName("actionm2")
        self.actionm2.setText("打开项目")
        self.actionm2.triggered.connect(self.load_config)

        self.actionm3 = QAction(self)
        self.actionm3.setObjectName("actionm3")
        self.actionm3.setText("退出项目")
        self.actionm3.triggered.connect(lambda: self.close_project(clear=True))

        self.menum3 = QMenu(self.project_menu)
        self.menum3.setObjectName("menum3")
        self.menum3.setTitle("最近打开")
        self.menum3.aboutToShow.connect(self.open_action_history)

        self.saveac = QAction("保存", self)
        self.saveac.triggered.connect(self.save_config)

        self.saveas = QAction("另存为", self)
        self.saveas.triggered.connect(self.save_as_config)

        self.menubar.addAction(self.project_menu.menuAction())
        self.project_menu.addSeparator()
        self.project_menu.addAction(self.actionm1)
        self.project_menu.addAction(self.actionm2)
        self.project_menu.addAction(self.actionm3)
        self.project_menu.addMenu(self.menum3)
        # 最近打开的项目
        self.project_menu.addSeparator()
        self.project_menu.addAction(self.saveac)
        self.project_menu.addAction(self.saveas)
        self.menubar.addSeparator()
        # self.open_action_history()

    def add_devices_menu(self):
        self.device_menu = QMenu("设备", self.menubar)
        self.device_menu.setObjectName("device_menu")
        self.add_device = QAction("添加设备", self)
        self.add_device.triggered.connect(self.create_devices)
        self.delete_current_device = QAction("删除已选中设备")
        self.delete_current_device.triggered.connect(self.delete_current_device_method)
        self.delete_all_device = QAction("删除所有设备")
        self.delete_all_device.triggered.connect(self.delete_all_devices)

        self.device_menu.addAction(self.add_device)
        self.device_menu.addAction(self.delete_current_device)
        self.device_menu.addAction(self.delete_all_device)
        # self.menubar.addAction(self.device_menu.menuAction())
        self.menubar.addMenu(self.device_menu)

    def open_history(self, path):
        if os.path.exists(path):
            # 设置标志表明是打开已有项目
            self._is_opening_project = True
            self.set_project_config(path)
        else:
            warning_box = QMessageBox()
            warning_box.setIcon(QMessageBox.Warning)
            warning_box.setWindowTitle("警告")
            warning_box.setText("无法打开项目，项目可能已被移动或者删除")
            warning_box.exec_()

            # 删除该路径的历史记录
            projectmanager.delete_history(path=path)
            # 刷新最近打开列表
            self.open_action_history()

    def add_project_history(self, name="", path=""):
        # self.menum3.clear()
        projectmanager.insert_history(name=name, path=path)
        self.open_action_history()

    def open_action_history(self):
        self.last_open_path = None
        data = projectmanager.get_historys()

        # 清除已有菜单项
        for mc in self.menum3.actions():
            self.menum3.removeAction(mc)

        # 使用字典记录最新添加的路径
        added_paths = {}

        # 遍历历史记录
        for name, path, timestamp in data:
            # 如果路径已存在,跳过
            if path in added_paths:
                continue

            # 添加新的菜单项
            ac = QAction(path, self.menum3)
            ac.triggered.connect(partial(self.open_history, path))
            self.menum3.addAction(ac)

            # 记录这个路径已添加
            added_paths[path] = True

            # 设置最后打开的路径
            if not self.last_open_path:
                self.last_open_path = path

    def add_monitor_menu(self):
        self.monitor_menu = QMenu("采集", self.menubar)
        self.monitor_menu.setObjectName("monitor_menu")

        self.startac = QAction("开始采集", self)
        self.monitor_menu.addAction(self.startac)
        self.startac.triggered.connect(self.start_task)

        self.stopac = QAction("停止采集", self)
        self.monitor_menu.addAction(self.stopac)
        self.stopac.triggered.connect(self.stop_task)

        self.menubar.addMenu(self.monitor_menu)

    def add_early_menu(self):
        self.early_menu = QMenu("预警", self.menubar)
        self.early_menu.setObjectName("monitor_menu")
        self.menubar.addMenu(self.early_menu)
        o = QAction("设置", self)
        o.triggered.connect(self.edit_early_page)
        self.early_menu.addAction(o)

    def close_tab4id(self, _id):
        for inx in range(self.tabWidgetModels.count()):
            wig = self.tabWidgetModels.widget(inx)
            if wig.objectName() == "projectPage":
                """
                这个是默认的项目界面，不允许关闭
                """
                QMessageBox.warning(None, "项目界面", "不允许关闭")
                return
            self.tabWidgetModels.removeTab(inx)
            if wig.objectName() == _id:
                del wig

    def create_ana_page(self, title, _id):
        for inx in range(self.tabWidgetModels.count()):
            wig = self.tabWidgetModels.widget(inx)
            if wig.objectName() == _id:
                self.tabWidgetModels.setCurrentIndex(
                    self.tabWidgetModels.indexOf(wig)
                )  # 设置当前显示的页面
                break
        else:
            wig = QWidget(self)
            wig.setObjectName(_id)
            self.tabWidgetModels.addTab(wig, _id)
            self.tabWidgetModels.setTabText(self.tabWidgetModels.indexOf(wig), title)
            self.tabWidgetModels.setCurrentIndex(
                self.tabWidgetModels.indexOf(wig)
            )  # 设置当前显示的页面
            sizePolicy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            wig.setSizePolicy(sizePolicy)
        return wig

    def open_nmea_leach_page(self):
        """
        打开NMEA数据提取界面
        :return:
        """
        _id = "nmea_leach"
        wig = self.create_ana_page(self.ananlyze_page.get(_id), _id)
        if not hasattr(wig, "selected_dilog"):
            gl = QVBoxLayout(wig)
            wig.gl = gl
            tool = QGroupBox(wig)
            tool_layout = QHBoxLayout(tool)
            gl.addWidget(tool, 1)
            model = QStandardItemModel()
            columns = ["文件路径", "文件大小", "配置", "转换状态", "转换后路径"]
            model.setHorizontalHeaderLabels(columns)
            select_btn = QPushButton("选择")
            tool_layout.addWidget(select_btn, 9)

            wig.tablev = QTableView()
            wig.tablev.setModel(model)
            wig.model = model

            gl.addWidget(wig.tablev, 25)

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")
            select_btn.clicked.connect(wig.selected_dilog.show)

            def show_select_page(paths):
                wig.dialog = NMEAMDialog()
                wig.dialog.data.connect(partial(add_route_file, paths))
                wig.dialog.show()

            def update_statu(path):
                for i in range(wig.model.rowCount(), -1, -1):
                    if wig.model.item(i, 0) and wig.model.item(i, 0).text() == path:
                        wig.model.item(i, 3).setText("转换完成")
                        print(path)
                        return

            def add_route_file(paths, conf):
                wig.dialog.close()
                rc = wig.model.rowCount()
                tasks = []
                for p in paths:
                    if os.path.isfile(p):
                        wig.model.setItem(rc, 0, QStandardItem(p))
                        wig.model.setItem(
                            rc,
                            1,
                            QStandardItem(f"{round(os.path.getsize(p) / 1024, 2)} KB"),
                        )
                        wig.model.setItem(rc, 2, QStandardItem(str(conf)))
                        wig.model.setItem(rc, 3, QStandardItem("等待"))
                        tmp = p.replace("-NMEARAW", "-GGA")
                        tmp = p + "-GGA.txt" if p == tmp else tmp
                        wig.model.setItem(rc, 4, QStandardItem(tmp))
                        tasks.append((p, conf, tmp))
                        rc += 1
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                wig.model.setItem(rc, 0, QStandardItem(fp))
                                wig.model.setItem(
                                    rc,
                                    1,
                                    QStandardItem(
                                        f"{round(os.path.getsize(fp) / 1024, 2)} KB"
                                    ),
                                )
                                wig.model.setItem(rc, 2, QStandardItem(str(conf)))
                                wig.model.setItem(rc, 3, QStandardItem("等待"))
                                tmp = fp.replace("-NMEARAW", "-GGA")
                                tmp = fp + "-GGA.txt" if fp == tmp else tmp
                                wig.model.setItem(rc, 4, QStandardItem(tmp))
                                tasks.append((fp, conf, tmp))
                                rc += 1
                wig.workt = leachThread(
                    tasks,
                )
                wig.workt.result_ready.connect(update_statu)
                wig.workt.start()

            wig.selected_dilog.path.connect(show_select_page)

    def open_data_leach_page(self):
        wig = self.create_ana_page(self.ananlyze_page["data_leach"], "data_leach")
        if not hasattr(wig, "selected_dilog"):
            gl = QVBoxLayout(wig)

            # 添加数据提取框
            data_extraction_group = QGroupBox("提取NMEA文件内对应定位状态的数据", wig)
            gl.addWidget(data_extraction_group)
            extraction_layout = QVBoxLayout(data_extraction_group)

            # 源文件选择
            file_selection_layout = QHBoxLayout()
            file_label = QLabel("源文件:", wig)
            sline = MQLineEdit(wig)
            sline.setPlaceholderText("双击选择需要提取的NMEA格式文件")
            file_selection_layout.addWidget(file_label)
            file_selection_layout.addWidget(sline)

            # 目标文件选择
            dest_file_label = QLabel("目标文件:", wig)
            dline = MQLineEdit(wig)
            dline.setPlaceholderText("双击选择提取后的文件存储路径，文件名以.txt结尾")
            file_selection_layout.addWidget(dest_file_label)
            file_selection_layout.addWidget(dline)
            extraction_layout.addLayout(file_selection_layout)

            # 添加提取的状态值标题、输入框和提取按钮
            status_layout = QHBoxLayout()  # 创建一个新的水平布局
            status_label = QLabel("提取的状态值:", wig)  # 新增状态值标签
            status_line = QLineEdit(wig)  # 新增状态值输入框
            status_line.setPlaceholderText(
                "填写需要提取的状态值,用逗号隔开,例如: 4,5,6"
            )
            extract_button = QPushButton("提取", wig)  # 新增提取按钮
            status_layout.addWidget(status_label)  # 将状态值标签添加到布局
            status_layout.addWidget(status_line)  # 将状态值输入框添加到布局
            status_layout.addWidget(extract_button)  # 将提取按钮添加到布局
            extraction_layout.addLayout(
                status_layout
            )  # 将状态布局添加到提取框的垂直布局中

            # 创建数据表
            table = QTableView()
            model = QStandardItemModel()
            model.setHorizontalHeaderLabels(["源文件路径", "定位状态", "目标路径"])
            table.setModel(model)
            # 获取表头
            header = table.horizontalHeader()

            # 设置所有列宽度相同并填满整个表格
            header.setSectionResizeMode(QHeaderView.Stretch)
            # 所有列宽度相同并填满
            gl.addWidget(table)
            # 设置布局拉伸比例
            gl.setStretch(0, 1)  # 第一行的比例
            gl.setStretch(1, 3)  # 第二行的比例
            # 确保主布局更新
            wig.setLayout(gl)  # 确保将主布局设置到窗口部件

            # 定义提取状态值的方法
            def extract_status_values():
                # 获取源文件路径和目标文件路径
                source_file_path = sline.text()  # 源文件路径
                target_file_path = dline.text()  # 目标文件路径
                status_values = status_line.text().split(",")  # 提取的状态值
                print(f"源文件路径：{source_file_path}")
                print(f"目标件路径：{target_file_path}")
                print(f"提取状态值：{status_values}")

                # 检查源文件路径和目标文件路径是否有效
                if not os.path.exists(source_file_path):
                    QMessageBox.warning(self, "警告", "源文件路径无效，请检查！")
                    return
                if not target_file_path:
                    QMessageBox.warning(self, "警告", "目标文件路径不能为空！")
                    return

                # 读取源文件并进行状态值提取
                try:
                    # 判断目标文件是否存在，如果存在先删除
                    if os.path.exists(target_file_path):
                        os.remove(target_file_path)

                    # 分别打开源文件和目标文件
                    with open(source_file_path, "rb") as source_file, open(
                        target_file_path, "a"
                    ) as target_file:
                        print("开始提取NMEA定位状态...")
                        content = source_file.read()  # 读取所有行
                        gga_rmc_match = (
                            b"\r\n".join(
                                re.compile(
                                    rb"\$?\w{2}GGA,[\w,.-]*?\*\w+|\$?\w{2}RMC,[\w,.-]*?\*\w+"
                                ).findall(content)
                            )
                            + b"\r\n"
                        )
                        gga_rmc_match_io = BytesIO(gga_rmc_match)
                        nmr = NMEAReader(
                            gga_rmc_match_io,
                            validate=2,
                            nmeaonly=False,
                            quitonerror=1,
                            errorhandler=AnalysisReport.errorhandler,
                        )
                        gga_time = None
                        for raw, msg in nmr:
                            if (
                                msg is None
                                or (not hasattr(msg, "time"))
                                or (not isinstance(msg.time, datetime.time))
                            ):
                                continue

                            if msg.msgID == "GGA":
                                # 提取GGA时间
                                if (
                                    msg.quality != ""
                                    and str(msg.quality) in status_values
                                ):
                                    gga_time = msg.time
                                    target_file.write(
                                        raw.decode("utf-8").strip() + "\n"
                                    )

                            elif msg.msgID == "RMC":
                                # 提取 RMC 时间
                                if msg.time == gga_time:
                                    target_file.write(
                                        raw.decode("utf-8").strip() + "\n"
                                    )

                    print("提取完成！")
                    rc = model.rowCount()
                    model.setItem(rc, 0, QStandardItem(source_file_path))
                    model.setItem(rc, 1, QStandardItem(status_line.text()))
                    model.setItem(rc, 2, QStandardItem(target_file_path))

                except Exception as e:
                    QMessageBox.critical(self, "错误", f"处理文件时发生错误: {str(e)}")

            # 连接提取按钮的点击事件
            extract_button.clicked.connect(extract_status_values)

    def open_nmea_merge_page(self):
        wig = self.create_ana_page(self.ananlyze_page["nmea_merge"], "nmea_merge")
        if not hasattr(wig, "selected_dilog"):
            gl = QVBoxLayout(wig)
            wig.gl = gl
            tool = QGroupBox(wig)
            tool_layout = QHBoxLayout(tool)
            views = QStandardItemModel()
            listview = QListView()
            listview.setModel(views)
            listview.setContextMenuPolicy(Qt.CustomContextMenu)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(listview.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(listview.mapToGlobal(pos))

            listview.customContextMenuRequested.connect(on_context_menu)
            frame = QFrame(wig)
            frame.setFrameShape(QFrame.VLine)  # 设置为竖直分割线
            frame.setFrameShadow(QFrame.Sunken)  # 设置分割线为凹陷样式
            frame.setLineWidth(1)  # 设置分割线宽度
            frame.setMidLineWidth(0)  # 设置中间分割线宽度
            selected = QWidget(wig)
            tool_layout.addWidget(selected)
            selected_layout = QGridLayout(selected)
            ql = QLabel(wig)
            ql.setText("选择文件")
            selected_layout.addWidget(ql, 0, 0)

            btn = QPushButton(wig)
            btn.setText("选择")

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")

            selected_layout.addWidget(btn, 0, 1)
            ql = QLabel(wig)
            ql.setText("分组设置")
            selected_layout.addWidget(ql, 1, 0)
            n1 = QCheckBox("根据名称分组")
            selected_layout.addWidget(n1, 1, 1)
            n2 = QCheckBox("根据文件夹")
            selected_layout.addWidget(n2, 1, 2)
            qc1 = QCheckBox("时间区间")
            lqe = QSpinBox(wig)
            lqe.setRange(1, 1000000000)
            rqe = QSpinBox(wig)
            rqe.setRange(1, 1000000000)
            rqe.setValue(1000000000)
            selected_layout.addWidget(qc1, 2, 0)
            selected_layout.addWidget(lqe, 2, 1)
            selected_layout.addWidget(rqe, 2, 2)
            binarymode = QCheckBox("二进制模式")
            qc2 = QCheckBox("语句类型")
            selected_layout.addWidget(qc2, 3, 0)
            ql = QLineEdit(wig)
            selected_layout.addWidget(ql, 3, 1, 1, 2)
            ql.setText("GGA,RMC")
            tool_layout.addWidget(listview)
            gl.addWidget(tool)
            qp = QPushButton("开始", wig)
            cp = QPushButton("清空", wig)
            selected_layout.addWidget(binarymode, 4, 0)
            selected_layout.addWidget(qp, 4, 1)
            selected_layout.addWidget(cp, 4, 2)
            cp.clicked.connect(lambda: views.clear())

            # 这个里边添加一个左右结构的框
            # tool_layout.addWidget()
            # 文件选择
            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")

            tablev = QTableView()
            model = QStandardItemModel()
            columns = ["文件路径", "文件大小", "配置", "转换状态", "转换后路径"]
            model.setHorizontalHeaderLabels(columns)
            # wig.tablev.setModel(wig.model)
            tablev.setModel(model)
            wig.xmodel = model

            def add_task_panel():
                tsks = []
                count = views.rowCount()
                gp = {
                    "name": n1.checkState() == Qt.Checked,
                    "folder": n2.isChecked(),
                    "4name": n1.isChecked(),
                    "time": (
                        [lqe.value(), rqe.value()]
                        if qc1.checkState() == Qt.Checked
                        else [-1, 1000000000]
                    ),
                    "type": (
                        ql.text().split(",") if qc2.checkState() == Qt.Checked else []
                    ),
                    "binary": binarymode.isChecked(),
                    "uid": uuid.uuid4().hex,
                }
                mcount = model.rowCount()
                print("xxx", mcount, count)
                for i in range(count):
                    tsks.append(views.item(i, 0).text())
                    model.setItem(mcount, 0, QStandardItem(views.item(i, 0).text()))
                    model.setItem(
                        mcount,
                        1,
                        QStandardItem(
                            f"{round(os.path.getsize(views.item(i, 0).text()) / 1024, 2)} KB"
                        ),
                    )
                    model.setItem(mcount, 2, QStandardItem(json.dumps(gp)))
                    model.setItem(mcount, 3, QStandardItem("等待"))
                    model.setItem(mcount, 4, QStandardItem(""))
                    mcount += 1
                wig.workt = MergeThread(tsks, gp)
                wig.workt.state_merge.connect(update_statu)
                wig.workt.run()

            def update_statu(res):
                for i in range(model.rowCount()):
                    if wig.xmodel.item(i, 0).text() == res[0]:

                        jp = json.loads(wig.xmodel.item(i, 2).text() or "{}")
                        if jp.get("uid") == res[2]:
                            wig.xmodel.item(i, 3).setText("转换完成")
                            wig.xmodel.item(i, 4).setText(res[1])
                            return

            qp.clicked.connect(add_task_panel)
            gl.addWidget(tablev, 2)
            # 后边添加任务
            btn.clicked.connect(wig.selected_dilog.show)

            def add_route_file(paths):
                # rc = wig.model.rowCount()
                for p in paths:
                    if os.path.isfile(p):
                        views.appendRow(QStandardItem(p))
                        # wig.model.setItem(rc, 0, QStandardItem(p))
                        # wig.model.setItem(rc, 1, QStandardItem(f'{round(os.path.getsize(p) / 1024,2)} KB'))
                        # wig.model.setItem(rc, 2, QStandardItem(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                        # wig.model.setItem(rc, 3, QStandardItem('等待'))
                        # tmp = p.replace('NMEARAW.txt', '-GGA.txt')
                        # wig.model.setItem(rc, 4, QStandardItem(p + '-GGA.txt' if p == tmp else tmp))
                        # rc+=1
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                views.appendRow(QStandardItem(fp))
                                # wig.model.setItem(rc, 0, QStandardItem(fp))
                                # wig.model.setItem(rc, 1, QStandardItem(f'{round(os.path.getsize(fp) / 1024,2)} KB'))
                                # wig.model.setItem(rc, 2,
                                #                   QStandardItem(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                                # wig.model.setItem(rc, 3, QStandardItem('等待'))
                                # tmp=fp.replace('-NMEARAW.txt','-GGA.txt')
                                # wig.model.setItem(rc, 4, QStandardItem(fp+'-GGA.txt' if fp==tmp else tmp))
                                # rc += 1

            wig.selected_dilog.path.connect(add_route_file)

    def open_nmea_convert_page(self):
        wig = self.create_ana_page(self.ananlyze_page["nmea_convert"], "nmea_convert")
        if not hasattr(wig, "selected_dilog"):
            gl = QVBoxLayout(wig)
            wig.selected_dilog = gl
            wig.gl = gl
            tool = QGroupBox(wig)
            tool_layout = QHBoxLayout(tool)
            conf_pannel = QWidget(wig)
            conf_view = QVBoxLayout(conf_pannel)
            # 源文件
            source = QGroupBox(wig)
            source.setTitle("源文件")
            dest = QGroupBox(wig)
            dest.setTitle("转换后文件")
            conf_view.addWidget(source)
            conf_view.addWidget(dest)
            sourcegl = QGridLayout(source)
            destgl = QGridLayout(dest)
            dcomb = QComboBox(wig)
            dcomb.addItem("GGA语句", "gga")
            dcomb.addItem("Cariad语句", "Cariad")
            dcomb.addItem("浮点数格式", "float")
            dcomb.addItem("xlx格式", "xlx")
            dcomb.addItem("KML", "kml")
            dcomb.addItem("EI-log", "ei_log")
            dcomb.addItem("经纬高", "lntlath")
            dcomb.addItem("纬经高", "latlnth")
            dcomb.addItem("xyz", "xyz")
            sourcegl.addWidget(dcomb, 0, 0)
            dline = MQLineEdit(wig)
            sourcegl.addWidget(dline, 0, 1)
            tool_layout.addWidget(conf_pannel)
            gl.addWidget(tool)
            ccomb = QComboBox(wig)
            ccomb.addItem("GGA语句", "gga")
            ccomb.addItem("浮点数格式", "float")
            ccomb.addItem("KML", "kml")
            ccomb.addItem("经纬高", "lntlath")
            ccomb.addItem("纬经高", "latlnth")
            ccomb.addItem("xyz", "xyz")
            destgl.addWidget(ccomb, 0, 0)
            cline = SQLineEdit(wig)
            destgl.addWidget(cline, 0, 1)
            convert = QPushButton("转换", wig)
            tablev = QTableView()
            model = QStandardItemModel()
            columns = ["文件路径", "文件大小", "配置", "转换状态", "转换后路径"]
            model.setHorizontalHeaderLabels(columns)
            tablev.setModel(model)
            # 获取表头
            header = tablev.horizontalHeader()
            # 自动根据内容调整列宽
            header.setSectionResizeMode(QHeaderView.Stretch)
            gl.addWidget(tablev)
            # 在源文件选择框后添加按钮
            cariad_button = QPushButton("设置Cariad参数", wig)
            cariad_button.setVisible(False)  # 初始隐藏

            # 在源文件选择框的当前数据改变时的槽函数
            def on_source_change(index):
                if dcomb.itemData(index) == "Cariad":
                    cariad_button.setVisible(True)  # 显示按钮
                else:
                    cariad_button.setVisible(False)  # 隐藏按钮

                # 当选择EI-log时，仅显示GGA语句选项
                if dcomb.itemData(index) == "ei_log":
                    ccomb.clear()  # 清空当前选项
                    ccomb.addItem("GGA语句", "gga")  # 仅添加GGA语句选项
                else:
                    # 重新添加其他选项
                    ccomb.clear()
                    ccomb.addItem("GGA语句", "gga")
                    ccomb.addItem("浮点数格式", "float")
                    ccomb.addItem("KML", "kml")
                    ccomb.addItem("经纬高", "lntlath")
                    ccomb.addItem("纬经高", "latlnth")
                    ccomb.addItem("xyz", "xyz")

            dcomb.currentIndexChanged.connect(on_source_change)

            # 弹出对话框的函数
            def show_cariad_dialog():
                dialog = QDialog(wig)
                dialog.setWindowTitle("Cariad参数设置")
                dialog.setModal(True)
                layout = QVBoxLayout(dialog)

                # 添加第一行文字说明
                description_label = QLabel(
                    "请设置以下参数：不需要的数据，对应的行数不需要填写", dialog
                )
                layout.addWidget(description_label)
                labels = [
                    "速度",
                    "纬度",
                    "经度",
                    "海拔高",
                    "卫星数",
                    "时间",
                    "定位状态",
                    "Hdop",
                    "高程异常",
                    "航向",
                ]
                default_values = [""] * 10
                inputs = []

                for label, default_value in zip(labels, default_values):
                    row_layout = QHBoxLayout()
                    input_field = QLineEdit(dialog)
                    input_field.setText(str(default_value))
                    inputs.append(input_field)
                    row_layout.addWidget(QLabel(label, dialog))
                    row_layout.addWidget(input_field)
                    row_layout.addWidget(QLabel("列", dialog))
                    layout.addLayout(row_layout)

                def on_confirm():
                    try:
                        values = {
                            label: (
                                int(inputs_field.text()) if inputs_field.text() else 0
                            )
                            for label, inputs_field in zip(labels, inputs)
                        }
                        dialog.accept()  # 关闭对话框
                        return values  # 返回字典
                    except Exception:
                        raise ValueError("输入的数据列数有问题，请检查！")

                confirm_button = QPushButton("确认", dialog)
                confirm_button.clicked.connect(on_confirm)
                layout.addWidget(confirm_button)

                if dialog.exec_() == QDialog.Accepted:
                    self.cariad_values = on_confirm()
                else:
                    self.cariad_values = {
                        label: default_value
                        for label, default_value in zip(labels, default_values)
                    }  # 返回字典

            # 将按钮的点击事件连接到弹出对话框的函数
            cariad_button.clicked.connect(show_cariad_dialog)

            # 在源文件的布局中添加 Cariad 按钮
            sourcegl.addWidget(cariad_button, 1, 0, 1, 2)  # 添加到布局中

            def show_error(message):
                QMessageBox.critical(self, "错误", message)

            def add_route_file():
                if dcomb.currentData() == "Cariad":
                    if self.cariad_values is None:
                        QMessageBox.information(
                            self,
                            "提示",
                            "请先设置Cariad参数,否则无法提取对应的数据！！！",
                        )
                        return
                    else:
                        config = {
                            "souce": dcomb.currentData(),
                            "dest": ccomb.currentData(),
                            "sfile": dline.text(),
                            "dfile": cline.text(),
                            "date": date.text(),
                            "columns": self.cariad_values,
                        }
                else:
                    config = {
                        "souce": dcomb.currentData(),
                        "dest": ccomb.currentData(),
                        "sfile": dline.text(),
                        "dfile": cline.text(),
                        "date": date.text(),
                    }
                # print(self.config.get('columns'))
                rc = model.rowCount()
                model.setItem(rc, 0, QStandardItem(dline.text()))
                model.setItem(
                    rc,
                    1,
                    QStandardItem(
                        f"{round(os.path.getsize(dline.text()) / 1024, 2)} KB"
                    ),
                )
                model.setItem(
                    rc,
                    2,
                    QStandardItem(f"{dcomb.currentText()} ==> {ccomb.currentText()}"),
                )
                model.setItem(rc, 3, QStandardItem(""))
                model.setItem(rc, 4, QStandardItem(cline.text()))
                config["index"] = rc
                if hasattr(wig, "workt"):
                    if wig.workt.isRunning():
                        QMessageBox.information(
                            self, "提示", "有任务在运行中，请稍候！"
                        )
                        return
                    else:
                        delattr(wig, "workt")
                wig.workt = ConvertThread(config)
                wig.workt.error_signal.connect(show_error)  # 连接错误信号
                wig.workt.state.connect(
                    lambda x: model.setItem(
                        x.get("rc"), 3, QStandardItem(x.get("percent"))
                    )
                )
                wig.workt.start()

            convert.clicked.connect(add_route_file)
            destgl.addWidget(cline, 0, 1)
            date = QLineEdit(datetime.datetime.now().strftime("%Y-%m-%d"), wig)
            date.setMaximumWidth(100)
            tool_layout.addWidget(date)
            tool_layout.addWidget(convert)
            gl.addWidget(tablev, 2)

    def open_blh_convert_page(self):
        """
        BLH转换页面
        """
        wig = self.create_ana_page(self.ananlyze_page["blh_convert"], "blh_convert")
        if not hasattr(wig, "selected_dilog"):
            gl = QVBoxLayout(wig)
            wig.selected_dilog = gl
            wig.gl = gl
            tool = QGroupBox(wig)
            gl.addWidget(tool)
            tl = QGridLayout(tool)
            tl.setColumnStretch(0, 1)
            tl.setColumnStretch(1, 3)
            tl.setColumnStretch(2, 1)
            tl.setColumnStretch(3, 1)
            tl.setColumnStretch(4, 3)

            # 输入格式选择
            format_selector = QComboBox(wig)
            format_selector.addItem("度", "degree")
            format_selector.addItem("度分", "degrees_minutes")
            format_selector.addItem("度分秒", "degrees_seconds")

            tl.addWidget(QLabel("选择格式"), 0, 0)
            tl.addWidget(format_selector, 0, 1)

            # 输入框
            slat = QLineEdit(wig)
            tl.addWidget(QLabel("纬度"), 1, 0)
            tl.addWidget(slat, 1, 1)

            slon = QLineEdit(wig)
            tl.addWidget(QLabel("经度"), 2, 0)
            tl.addWidget(slon, 2, 1)

            slheight = QLineEdit(wig)
            tl.addWidget(QLabel("高度"), 3, 0)
            tl.addWidget(slheight, 3, 1)

            # 创建数据表
            table = QTableView()
            model = QStandardItemModel()
            model.setHorizontalHeaderLabels(
                [
                    "经度(度)",
                    "经度(度/分)",
                    "经度(度/分/秒)",
                    "纬度(度)",
                    "纬度(度/分)",
                    "纬度(度/分/秒)",
                    "高度(m)",
                ]
            )
            table.setModel(model)
            # 获取表头
            header = table.horizontalHeader()
            # 设置所有列宽度相同并填满整个表格
            header.setSectionResizeMode(QHeaderView.Stretch)
            # 所有列宽度相同并填满
            gl.addWidget(table)
            # 设置布局拉伸比例
            gl.setStretch(0, 1)  # 第一行的比例
            gl.setStretch(1, 3)  # 第二行的比例

            # 创建转换按钮
            convert_button = QPushButton("转换", wig)
            tl.addWidget(convert_button, 0, 2)  # 将按钮添加到布局中value

            def convert_dm_to_dms(value):
                """
                度分--->度分秒
                """
                if len(str(int(float(value)))) in (4, 5):
                    du = int(float(value) / 100)  # 度
                    fen = int(float(value) - du * 100)  # 分
                    miao = (float(float(value) - du * 100) - fen) * 60  # 秒
                    if fen < 10 and miao < 10:
                        du_fen_miao = f"{du}°0{fen}′0{miao:.6f}″"
                    elif fen < 10 and miao > 10:
                        du_fen_miao = f"{du}°0{fen}′{miao:.6f}″"
                    elif fen > 10 and miao < 10:
                        du_fen_miao = f"{du}°{fen}′0{miao:.6f}″"
                    elif fen > 10 and miao > 10:
                        du_fen_miao = f"{du}°{fen}′{miao:.6f}″"
                    return du_fen_miao
                else:
                    raise ValueError(
                        "输入的纬度或经度格式不符合要求，例如：4123.213938，小数位数无限制。"
                    )

            def convert_dm_to_d(value):
                """
                度分--->度
                """
                if len(str(int(float(value)))) in (4, 5):
                    parts = str(value).split(".")
                    if len(parts) > 1:
                        integer_part = parts[0][-2:]
                        decimal_part = parts[1]
                        fen = float(integer_part + "." + decimal_part)
                    else:
                        fen = int(float(value))[-2:]
                    du = f"{int(str(int(float(value)))[:-2]) + fen / 60:.6f}"
                    return du
                else:
                    raise ValueError(
                        "输入的纬度或经度格式不符合要求，例如：4123.213938，小数位数无限制。"
                    )

            def convert_dms_to_d(value):
                """
                度分秒--->度
                """
                try:
                    du_parts = str(value).split("°")[0]
                    fen_parts = str(value).split("°")[1].split("′")[0]
                    miao_parts = str(value).split("′")[1].split("″")[0]
                    du = f"{(float(du_parts) + float(fen_parts) / 60 + float(miao_parts) / 3600):.6f}"
                    return du
                except Exception:
                    raise ValueError(
                        "请输入正确格式的经纬度数据，格式为:45°51′28.625123″,小数的位数没有限制！"
                    )

            def convert_dms_to_dm(value):
                """
                度分秒--->度分
                """
                try:
                    du_parts = str(value).split("°")[0]
                    fen_parts = str(value).split("°")[1].split("′")[0]
                    miao_parts = str(value).split("′")[1].split("″")[0]
                    miao_fen = float(fen_parts) + float(miao_parts) / 60
                    if len(fen_parts) < 2:
                        du_fen = f"{du_parts}0{miao_fen:.6f}"
                    else:
                        du_fen = f"{du_parts}{miao_fen:.6f}"
                    return du_fen
                except Exception:
                    raise ValueError(
                        "请输入正确格式的经纬度数据，格式为:45°51′28.625123″,小数的位数没有限制！"
                    )

            def convert_d_to_dms(value):
                """
                度--->度分秒
                """
                try:
                    du = int(float(value))
                    fen = int((float(value) - du) * 60)
                    miao = ((float(value) - du) * 60 - fen) * 60
                    if fen < 10 and miao < 10:
                        du_fen_miao = f"{du}°0{fen}′0{miao:.6f}″"
                    elif fen < 10 and miao > 10:
                        du_fen_miao = f"{du}°0{fen}′{miao:.6f}″"
                    elif fen > 10 and miao < 10:
                        du_fen_miao = f"{du}°{fen}′0{miao:.6f}″"
                    elif fen > 10 and miao > 10:
                        du_fen_miao = f"{du}°{fen}′{miao:.6f}″"
                    return du_fen_miao
                except Exception:
                    raise ValueError(
                        "请输入正确格式的经纬度数据,例: 35.192735°,小数的位数没有限制。"
                    )

            def convert_d_to_dm(value):
                """
                度--->度分
                """
                try:
                    du = int(float(value))
                    fen = (float(value) - du) * 60
                    if int(fen) < 10:
                        du_fen = f"{du}0{fen:.6f}"
                    else:
                        du_fen = f"{du}{fen:.6f}"
                    return du_fen
                except Exception:
                    raise ValueError(
                        "请输入正确格式的经纬度数据,例: 35.192735°,小数的位数没有限制。"
                    )

            def tans():
                try:
                    input_format = format_selector.currentData()
                    if input_format == "degrees_minutes":
                        du_fen_lat = slat.text()
                        du_fen_lon = slon.text()
                        du_lat = convert_dm_to_d(du_fen_lat)
                        du_lon = convert_dm_to_d(du_fen_lon)
                        du_fen_miao_lat = convert_dm_to_dms(du_fen_lat)
                        du_fen_miao_lon = convert_dm_to_dms(du_fen_lon)
                    elif input_format == "degree":
                        du_lat = slat.text()
                        du_lon = slon.text()
                        du_fen_lat = convert_d_to_dm(du_lat)
                        du_fen_lon = convert_d_to_dm(du_lon)
                        du_fen_miao_lat = convert_d_to_dms(du_lat)
                        du_fen_miao_lon = convert_d_to_dms(du_lon)
                    elif input_format == "degrees_seconds":
                        du_fen_miao_lat = slat.text()
                        du_fen_miao_lon = slon.text()
                        du_lat = convert_dms_to_d(du_fen_miao_lat)
                        du_lon = convert_dms_to_d(du_fen_miao_lon)
                        du_fen_lat = convert_dms_to_dm(du_fen_miao_lat)
                        du_fen_lon = convert_dms_to_dm(du_fen_miao_lon)
                    height = f"{float(slheight.text())}"

                    # 插入新行
                    row_position = model.rowCount()
                    model.insertRow(row_position)

                    # 填充经度
                    model.setItem(row_position, 0, QStandardItem(du_lon))  # 经度(度)
                    model.setItem(
                        row_position, 1, QStandardItem(du_fen_lon)
                    )  # 经度(度分)
                    model.setItem(
                        row_position, 2, QStandardItem(du_fen_miao_lon)
                    )  # 经度(度分秒)
                    # 填充纬度
                    model.setItem(row_position, 3, QStandardItem(du_lat))  # 纬度(度)
                    model.setItem(
                        row_position, 4, QStandardItem(du_fen_lat)
                    )  # 纬度(度分)
                    model.setItem(
                        row_position, 5, QStandardItem(du_fen_miao_lat)
                    )  # 纬度(度分秒)
                    # 填充高度
                    model.setItem(row_position, 6, QStandardItem(f"{height}"))  # 高度

                    # 设置居中对齐
                    for col in range(model.columnCount()):
                        item = model.item(row_position, col)
                        if item:
                            item.setTextAlignment(Qt.AlignHCenter | Qt.AlignVCenter)

                except ValueError as e:
                    QMessageBox.warning(self, "转换错误", str(e))  # 显示异常信息
                except Exception as e:
                    QMessageBox.warning(self, "未知错误", str(e))  # 捕获其他未知异常

            # 连接按钮的点击事件到转换逻辑
            convert_button.clicked.connect(tans)  # 将按钮点击事件连接到转换函数

    def open_gps_time_convert_page(self):
        """
        时间转换
        """
        # 创建或获取标签页
        wig = self.create_ana_page("GPS时间转换", "gps_time_convert")
        if not hasattr(wig, "selected_dilog"):
            # 创建垂直布局
            gl = QVBoxLayout(wig)
            wig.selected_dilog = gl
            wig.gl = gl

            # 创建周内秒转UTC的工具组框
            week_to_utc_group = QGroupBox("周内秒转UTC时间", wig)
            gl.addWidget(week_to_utc_group)
            week_to_utc_layout = QGridLayout(week_to_utc_group)

            week_seconds_input = QLineEdit(week_to_utc_group)
            week_seconds_input.setPlaceholderText("输入周内秒")
            week_to_utc_layout.addWidget(QLabel("周内秒(s):"), 0, 0)  # 标签
            week_to_utc_layout.addWidget(week_seconds_input, 0, 1)  # 输入框

            week_number_input = QLineEdit(week_to_utc_group)
            week_number_input.setPlaceholderText("输入周数")
            week_to_utc_layout.addWidget(QLabel("周数:"), 0, 2)  # 标签
            week_to_utc_layout.addWidget(week_number_input, 0, 3)  # 输入框

            convert_to_utc_btn = QPushButton("转换为UTC时间", week_to_utc_group)
            week_to_utc_layout.addWidget(convert_to_utc_btn, 0, 4)  # 按钮

            # 显示转换结果的标签
            utc_result_label = QLabel("", week_to_utc_group)
            week_to_utc_layout.addWidget(
                utc_result_label, 1, 0, 1, 5
            )  # 结果标签，跨越五列

            # 创建UTC转周内秒的工具组框
            utc_to_week_group = QGroupBox("UTC时间转周内秒", wig)
            gl.addWidget(utc_to_week_group)
            utc_to_week_layout = QGridLayout(utc_to_week_group)

            utc_time_input = QLineEdit(utc_to_week_group)
            utc_time_input.setPlaceholderText(
                "输入UTC时间(格式:YYYY-MM-DD HH:MM:SS.ms)"
            )
            utc_to_week_layout.addWidget(QLabel("UTC时间:"), 0, 0)  # 标签
            utc_to_week_layout.addWidget(utc_time_input, 0, 1)  # 输入框

            convert_to_gps_btn = QPushButton("转换为周内秒", utc_to_week_group)
            utc_to_week_layout.addWidget(convert_to_gps_btn, 0, 2)  # 按钮

            # 显示转换结果的标签
            week_result_label = QLabel("", utc_to_week_group)
            utc_to_week_layout.addWidget(
                week_result_label, 1, 0, 1, 3
            )  # 结果标签，跨越三列

            def convert_to_utc():
                try:
                    week_seconds = float(week_seconds_input.text())
                    week_number = int(week_number_input.text())
                    # 计算UTC时间
                    utc_time = datetime.datetime(1980, 1, 6) + datetime.timedelta(
                        weeks=week_number, seconds=(week_seconds - 18)
                    )
                    utc_result_label.setText(
                        f"UTC时间:  {utc_time.strftime('%Y-%m-%d %H:%M:%S.%f')}"
                    )
                except ValueError:
                    utc_result_label.setText(
                        "输入错误: 请确保输入的周内秒和周数为有效数字。"
                    )

            def convert_to_gps():
                try:
                    utc_time_str = utc_time_input.text()
                    try:
                        utc_time = datetime.datetime.strptime(
                            utc_time_str, "%Y-%m-%d %H:%M:%S.%f"
                        )
                    except ValueError:
                        # 如果解析失败，尝试解析不带小数的时间格式
                        utc_time = datetime.datetime.strptime(
                            utc_time_str, "%Y-%m-%d %H:%M:%S"
                        )
                    # 计算GPS时间
                    gps_epoch = datetime.datetime(1980, 1, 6)
                    delta = utc_time - gps_epoch + datetime.timedelta(seconds=18)
                    week_number = delta.days // 7
                    week_seconds = delta.seconds + 86400 * (
                        delta.days - 7 * week_number
                    )
                    week_result_label.setText(
                        f"周数:  {week_number}   周内秒:  {week_seconds}.{delta.microseconds}"
                    )
                except ValueError:
                    week_result_label.setText(
                        "输入错误: 请确保输入的UTC时间格式为YYYY-MM-DD HH:MM:SS。"
                    )

            # 连接按钮点击事件
            convert_to_utc_btn.clicked.connect(convert_to_utc)
            convert_to_gps_btn.clicked.connect(convert_to_gps)

    def open_data_decode_page(self):
        QMessageBox.information(self, "提示", "功能开发中....")

    def open_data_thinning_page(self):
        wig = self.create_ana_page(self.ananlyze_page["data_thinning"], "data_thinning")
        if not hasattr(wig, "selected_dilog"):
            gl = QVBoxLayout(wig)
            wig.gl = gl
            tool = QGroupBox(wig)
            tool_layout = QHBoxLayout(tool)
            views = QStandardItemModel()
            listview = QListView()
            listview.setModel(views)
            listview.setContextMenuPolicy(Qt.CustomContextMenu)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(listview.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(listview.mapToGlobal(pos))

            listview.customContextMenuRequested.connect(on_context_menu)

            selected = QWidget(wig)
            tool_layout.addWidget(selected)
            selected_layout = QGridLayout(selected)
            ql = QLabel(wig)
            ql.setText("选择文件")
            selected_layout.addWidget(ql, 0, 0)

            btn = QPushButton(wig)
            btn.setText("选择")

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")

            selected_layout.addWidget(btn, 0, 1)
            ql = QLabel(wig)
            ql.setText("抽稀频率")
            selected_layout.addWidget(ql, 1, 0)
            n1 = QComboBox(wig)
            n1.addItem("1hz", 1)
            n1.addItem("2hz", 2)
            n1.addItem("5hz", 5)
            n1.addItem("10hz", 10)
            n1.addItem("20hz", 20)
            n1.addItem("25hz", 25)
            n1.addItem("50hz", 50)
            n1.addItem("100hz", 100)
            selected_layout.addWidget(n1, 1, 1)
            qc1 = QCheckBox("抽稀时间")
            lqe = QComboBox(wig)
            for i in range(1, 100):
                lqe.addItem("%02d" % i, "%02d" % i)

            selected_layout.addWidget(qc1, 2, 0)
            selected_layout.addWidget(lqe, 2, 1)

            qc2 = QPushButton("开始", wig)
            selected_layout.addWidget(qc2, 3, 0)
            tool_layout.addWidget(listview)
            gl.addWidget(tool)

            # 这个里边添加一个左右结构的框
            # tool_layout.addWidget()
            # 文件选择
            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")

            tablev = QTableView()
            model = QStandardItemModel()
            columns = ["文件路径", "文件大小", "配置", "转换状态", "转换后路径"]
            model.setHorizontalHeaderLabels(columns)
            # wig.tablev.setModel(wig.model)
            tablev.setModel(model)
            gl.addWidget(tablev, 2)
            btn.clicked.connect(wig.selected_dilog.show)

            def add_route_file(paths):
                views.clear()
                # rc = wig.model.rowCount()
                for p in paths:
                    if os.path.isfile(p):
                        views.appendRow(QStandardItem(p))
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                views.appendRow(QStandardItem(fp))

            wig.selected_dilog.path.connect(add_route_file)

            def update_statu(fil):
                for r in range(model.rowCount()):
                    if model.item(r, 0).text() == fil["fil"]:
                        model.setItem(r, 3, QStandardItem("完成"))
                        model.setItem(r, 4, QStandardItem(fil["dst"]))

            def on_click():
                count = views.rowCount()
                files = [views.item(item).text() for item in range(count)]
                config = {
                    "freq": n1.currentData(),
                    "time": lqe.currentData(),
                    "time_check": qc1.isChecked(),
                }
                xc = model.rowCount()
                for xi, fil in enumerate(files):
                    model.setItem(xc + xi, 0, QStandardItem(fil))
                    model.setItem(
                        xc + xi,
                        1,
                        QStandardItem(f"{round(os.path.getsize(fil) / 1024, 2)} KB"),
                    )
                    model.setItem(xc + xi, 1, QStandardItem(str(config)))
                    model.setItem(xc + xi, 1, QStandardItem(str(config)))
                wig.tk = thinning_Thread(files, config)
                wig.tk.result_ready.connect(update_statu)
                wig.tk.start()

            qc2.clicked.connect(on_click)

    def add_analyze_menu(self):
        self.ananlyze_page = {
            "nmea_leach": "NMEA提取",
            "data_leach": "NMEA定位状态提取",
            "nmea_merge": "NMEA合并",
            "nmea_convert": "NMEA转换",
            "blh_convert": "BLH转换",
            "gps_time_convert": "GPS时间转换",
            "data_decode": "数据解码",
            "data_thinning": "数据抽稀",
        }
        self.analyze_menu = QMenu("分析", self.menubar)
        self.analyze_menu.setObjectName("analyze_menu")
        self.analyze_xx = QMenu("基本功能", self.analyze_menu)
        self.analyze_menu.addMenu(self.analyze_xx)

        a = QAction("NMEA提取", self)
        a.triggered.connect(self.open_nmea_leach_page)
        self.analyze_xx.addAction(a)

        a = QAction("NMEA定位状态提取", self)
        a.triggered.connect(self.open_data_leach_page)
        self.analyze_xx.addAction(a)

        a = QAction("NMEA合并", self)
        a.triggered.connect(self.open_nmea_merge_page)
        self.analyze_xx.addAction(a)

        a = QAction("NMEA转换", self)
        a.triggered.connect(self.open_nmea_convert_page)
        self.analyze_xx.addAction(a)

        a = QAction("BLH转换", self)
        a.triggered.connect(self.open_blh_convert_page)
        self.analyze_xx.addAction(a)

        a = QAction("GPS时间转换", self)
        a.triggered.connect(self.open_gps_time_convert_page)
        self.analyze_xx.addAction(a)

        a = QAction("数据解码", self)
        a.triggered.connect(self.open_data_decode_page)
        self.analyze_xx.addAction(a)

        a = QAction("数据抽稀", self)
        a.triggered.connect(self.open_data_thinning_page)
        self.analyze_xx.addAction(a)

        # self.analyze_nanl_page = {
        #     "fix_rate": "固定率分析",
        #     "aging": "龄期分析",
        #     "in_precision": "内符合精度分析",
        #     "horizontal_precision": "水平精度分析",
        #     "high_precision": "高程精度分析",
        #     "steady_precision_of_course": "航向精度分析",
        #     "orientation_precision": "姿态精度分析",
        #     "speed_precision": "速度精度分析",
        #     "recovery_time": "重收敛时间分析",
        #     # "rtk": "RTK后处理分析",
        # }
        # # 创建数据分析的动作,加入到分析菜单
        # a = QAction("数据分析", self.analyze_menu)
        # self.analyze_menu.addAction(a)
        # # 点击数据分析按钮打开数据分析页面
        # a.triggered.connect(self.open_data_analysis_page)
        self.menubar.addMenu(self.analyze_menu)

    def add_report_menu(self):
        self.report_menu = QMenu("报告", self.menubar)
        self.report_menu.setObjectName("report_menu")
        self.menubar.addMenu(self.report_menu)

        # online_ac = QAction("上线报告", self)
        # self.report_menu.addAction(online_ac)
        # online_ac.triggered.connect(self.open_online_report_page)

        ac = QAction("通用分析报告", self)
        self.report_menu.addAction(ac)
        ac.triggered.connect(self.open_analysis_report_page)

        dimension_ac = QAction("维度分析报告", self)
        self.report_menu.addAction(dimension_ac)
        dimension_ac.triggered.connect(self.open_dimension_report_page)

    def set_current_menu(self):
        """
        创建菜单栏
        :return:
        """
        self.menubar = QMenuBar(self)
        self.setMenuBar(self.menubar)

        self.menubar.setObjectName("menubar")
        # self.setMenuBar(self.menubar)
        self.add_project_menu()
        # 设备菜单
        self.add_devices_menu()
        # 采集菜单
        self.add_monitor_menu()
        # 预警菜单
        # self.add_early_menu()
        # 分析菜单
        self.add_analyze_menu()
        # 报告菜单
        self.add_report_menu()
        # 版本菜单
        self.version_menu = QMenu("关于", self.menubar)
        self.version_menu.setObjectName("version_menu")
        self.menubar.addMenu(self.version_menu)
        self.add_other_menu()
        # 打开文件路径菜单
        self.current_path_label = QLabel(self)
        self.current_path_label.setObjectName("current_path_label")
        self.current_path_label.setStyleSheet("padding: 5px;")
        self.update_current_path_label()
        self.menubar.setCornerWidget(self.current_path_label, Qt.TopRightCorner)

    def add_other_menu(self):
        ac = QAction("使用声明", self)
        ac.triggered.connect(self.open_version_page)
        self.version_menu.addAction(ac)

    def open_version_page(self):
        if not hasattr(self, "abo"):
            self.abo = VersionDialog()
        self.abo.show()

    def create_early_page(self):
        if not hasattr(self, "early_page"):
            print("Starting edit_early_page")
            # self.early_queue = self.mp.Queue()
            self.early_page = QDialog(self)

            self.early_page.widt = EarlyWidget(self)
            lay = QHBoxLayout(self.early_page)
            self.early_page.setLayout(lay)
            self.early_page_layout = lay
            lay.addWidget(self.early_page.widt)
            self.early_page.setWindowTitle("上线报告")
            self.early_page.widt.initialize()

    def edit_early_page(self):

        self.early_page.show()

    def open_data_analysis_page(self):
        """
        文件处理分析主窗口
        :return:
        """
        page_id = uuid.uuid4().hex
        wig_id = "dataanay" + page_id
        wig = self.create_ana_page("数据分析", wig_id)
        top_layout = QGridLayout(wig)
        wig.data_pannel = QGroupBox(wig)
        wig.data_pannel.setTitle("数据导入")
        data_layout = QGridLayout(wig.data_pannel)
        top_layout.addWidget(wig.data_pannel, 0, 0, 1, 1)
        data_layout.addWidget(QLabel("导入数据"), 0, 0, 1, 1)
        listview = QListView(wig)
        filelist = QStandardItemModel()
        listview.setModel(filelist)
        # 文件导入的功能
        wig.folder = FolderQLineEdit(wig)
        data_layout.addWidget(wig.folder, 0, 1, 1, 3)
        data_layout.addWidget(QLabel("数据类型"), 1, 0, 1, 1)
        data_type = QButtonGroup(wig)
        ac1 = QCheckBox("NMEA格式", wig)
        ac1.setChecked(True)
        ac2 = QCheckBox("浮点数格式", wig)
        data_type.addButton(ac1, 1)
        data_type.addButton(ac2, 2)
        data_layout.addWidget(ac1, 1, 1, 1, 1)
        data_layout.addWidget(ac2, 1, 3, 1, 1)
        data_layout.setColumnStretch(0, 1)
        data_layout.setColumnStretch(1, 2)
        data_layout.setColumnStretch(2, 1)
        data_layout.setColumnStretch(3, 2)
        # 速度要求
        data_layout.addWidget(QLabel("速度要求>"), 2, 0, 1, 1)
        speed = QLineEdit(wig)
        speed.setText("-1")
        data_layout.addWidget(speed, 2, 1, 1, 1)
        data_layout.addWidget(QLabel("m/s"), 2, 2, 1, 1)
        # 起始时间
        data_layout.addWidget(QLabel("开始时间"), 3, 0, 1, 1)
        start_time = QLineEdit(wig)
        start_time.setText(
            (datetime.datetime.now() - datetime.timedelta(days=14)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        )
        # start_time.setRange(0,100000000000000)
        data_layout.addWidget(start_time, 3, 1, 1, 2)
        end_time = QLineEdit(wig)
        end_time.setText(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        # end_time.setRange(0,100000000000000)
        # end_time.setValue(100000000000000)
        data_layout.addWidget(QLabel("结束时间"), 4, 0, 1, 1)
        data_layout.addWidget(end_time, 4, 1, 1, 2)
        data_layout.addWidget(QLabel("数据时间"), 5, 0, 1, 1)
        # min_time = QLineEdit(wig)
        # data_layout.addWidget(min_time, 5, 1, 1, 2)
        # min_time.setPlaceholderText("无RMC或无日期使用")
        # min_time.setToolTip("部分NMEA格式无RMC输出，与其他有RMC文件混用时，方便对其指定时间，否则默认为开始时间")

        top_layout.addWidget(listview, 0, 1, 2, 1)
        func_btns = QGroupBox(wig)
        func_btns.setTitle("数据分析")
        top_layout.addWidget(func_btns, 1, 0, 1, 1)
        # 索引页签
        tab_lables = TagListWidget(wig)
        wig.tab_lables = tab_lables
        top_layout.addWidget(tab_lables, 2, 0, 1, 1)
        top_layout.setColumnStretch(0, 1)
        top_layout.setColumnStretch(1, 2)
        top_layout.setRowStretch(1, 1)
        top_layout.setRowStretch(2, 2)
        # 右键
        listview.setContextMenuPolicy(Qt.CustomContextMenu)
        selectbtn = QPushButton("重置数据", wig)
        # selectbtn.setDisabled(True) #暂时不启用
        clearbtn = QPushButton("清空", wig)
        clearbtn.clicked.connect(lambda: filelist.clear())
        # 清空文件按钮
        data_layout.addWidget(selectbtn, 6, 0, 1, 1)
        data_layout.addWidget(clearbtn, 6, 2, 1, 1)
        # 双击打开页面
        tab_lables.itemDoubleClicked.connect(lambda x: x.page.activateWindow())

        def reset_uid():
            wig.fileversion = uuid.uuid4().hex

        selectbtn.clicked.connect(reset_uid)

        # 遍历文件夹将文件添加到listview
        def traverse_file(folder):
            filelist.clear()
            for root, dirs, files in os.walk(folder):
                for file in files:
                    item = QStandardItem(os.path.join(root, file))
                    item.setCheckable(True)
                    item.setCheckState(Qt.Checked)
                    if file.find("真值") != -1:
                        item.setIcon(
                            QIcon(
                                os.path.join(
                                    os.path.split(top_path)[0], "resource", "real.png"
                                )
                            )
                        )
                    filelist.appendRow(item)
                    print("icon==>", item.icon())
            # 设置当前文件的版本
            wig.fileversion = uuid.uuid4().hex

        wig.folder.path.connect(traverse_file)
        # 生成结果的菜单
        func_btns_layout = QGridLayout(func_btns)

        # 这个方法是进行数据分析的其实按钮
        def on_config():
            """
            组装文件的配置
            :return:
            """

            allfile = []
            realfile = None
            files = []
            for i in range(filelist.rowCount()):
                if not filelist.item(i).icon().isNull():
                    realfile = filelist.item(i).text()
                    continue
                if filelist.item(i).checkState() == Qt.Checked:
                    files.append(filelist.item(i).text())
                allfile.append(filelist.item(i).text())
            if len(files) == 0 or realfile is None:
                # 两种文件不可为空
                QMessageBox.warning(wig, "警告", "没有真值文件")

            return {
                "wig_id": wig_id,
                "data_type": "nmea" if data_type.checkedId() == 1 else "float",
                "speed": speed.text(),
                "start_time": start_time.text(),
                "end_time": end_time.text(),
                "file_list": files,
                "realfile": realfile,
                "top_path": top_path,
                "fileversion": wig.fileversion,
                "allfile": allfile,
            }

        def pack_func(_xid, single_analyse_page, wig, on_config):
            current_id = _xid

            def func():
                return single_analyse_page(wig, current_id, on_config())

            return func

        for xindex, (_xid, _xtitle) in enumerate(self.analyze_nanl_page.items()):
            btn = QPushButton(_xtitle, wig)
            # fxu=partial(self.single_analyse_page,wig,_xid)

            fxuc = pack_func(_xid, self.single_analyse_page, wig, on_config)
            btn.clicked.connect(fxuc)
            # btn.clicked.connect(partial(lambda xid:getattr(self,"open_"+xid+"_page")(),_xid))
            rowi, coli = divmod(int(xindex), 2)
            func_btns_layout.addWidget(btn, rowi, coli)

        def on_context_menu(pos):
            menu = QMenu()
            ac = QAction("删除")
            ac.triggered.connect(
                lambda: filelist.removeRow(listview.indexAt(pos).row())
            )
            menu.addAction(ac)
            bc = QAction("清空")
            bc.triggered.connect(lambda: filelist.clear())
            menu.addAction(bc)
            cc = QAction("设置为真值")
            cc.triggered.connect(
                lambda: filelist.item(listview.indexAt(pos).row()).setIcon(
                    QIcon(
                        os.path.join(os.path.split(top_path)[0], "resource", "real.png")
                    )
                )
            )
            bc = QAction("取消真值设置")
            bc.triggered.connect(
                lambda: filelist.item(listview.indexAt(pos).row()).setIcon(QIcon(None))
            )
            menu.addAction(bc)
            menu.addAction(cc)
            menu.exec_(listview.mapToGlobal(pos))

        # 右键事件
        listview.customContextMenuRequested.connect(on_context_menu)

    def single_analyse_page(self, wig, xid, config, parent=None):

        # 创建一个窗口

        # 这个窗口id 告诉用于同步的页面
        _id = config.get(
            "page_id",
            uuid.uuid4().hex,
        )
        dialog_id = xid + "_" + _id
        tcls = type(dialog_id, (QDialog,), {"mess": Signal(dict)})
        config["func"] = xid
        config["viewid"] = dialog_id
        # config['wig_id']=dialog_id
        dialog = tcls()
        # setattr(self,dialog_id+'_mess',Signal(dict))
        # dialog.mess = getattr(self,dialog_id+'_mess')
        SharedVar.pages[dialog_id] = {"type": "analyse", "Signal": dialog.mess}
        # thread = QThread()
        # thread.start()

        # dialog.moveToThread(thread)
        # setattr(wig,'thread'+'_'+_id,thread)
        # wig.dialog=dialog
        setattr(wig, dialog_id, dialog)
        dialog.setWindowModality(Qt.NonModal)
        dialog.setModal(False)
        # 设置不在父窗口前固定
        dialog.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint)
        # dialog.setWindowFlags(Qt.WindowStaysOnTopHint)
        dialog.resize(QSize(1600, 900))
        dialog.setWindowTitle(self.analyze_nanl_page[xid])
        dialog.setObjectName(dialog_id)
        # 给窗口添加布局
        page_layout = QGridLayout(dialog)
        dialog.page_view = QWebEngineView(parent=dialog)
        page_view = dialog.page_view
        settings = page_view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        page_layout.addWidget(page_view, 0, 0)
        # print(os.path.join(top_path,'report','templates','loading.html'))

        items = QListView(dialog)
        items_model = QStandardItemModel()
        items.setModel(items_model)
        # 设置当前的配置
        setattr(dialog, "rconfig", config)
        # 配置文件
        for item in config["file_list"]:
            item = QStandardItem(item)
            item.setCheckable(True)
            item.setCheckState(Qt.Checked)
            items_model.appendRow(item)

        # 文件部分空间较大再次嵌套并添加子空间
        subwidget = QWidget(dialog)
        sub_layout = QVBoxLayout(subwidget)
        sub_layout.addWidget(items)
        page_layout.addWidget(subwidget, 0, 1)
        # 真正放组件的组件
        subsec = QGroupBox(dialog)
        subsec.setTitle("状态选择")
        subsec_layout = QVBoxLayout(subsec)
        sub_layout.addWidget(subsec)
        itime = QGroupBox(dialog)
        sub_layout.addWidget(itime)

        # 判断是否需要添加定位状态的选择按钮
        subrow = 1
        qulity_type = QButtonGroup(self)
        qulity_type.setExclusive(False)
        # 设置固定状态的勾选

        for qid, qname in [
            (99, "全部"),
            (4, "固定"),
            (1, "单点"),
            (5, "浮点"),
            (2, "伪距"),
        ]:
            ac = QCheckBox(qname)
            qulity_type.addButton(ac, qid)
            ac.setChecked(True)
            subsec_layout.addWidget(ac)
        # 添加时间
        iteml = QVBoxLayout(itime)
        iteml.addWidget(
            QLabel("时间间隔"),
        )
        interval = QLineEdit(itime)
        interval.setText("15")
        iteml.addWidget(interval)
        if xid in [
            "horizontal_precision",
            "high_precision",
            "speed_precision",
            "steady_precision_of_course",
        ]:
            sub_layout.setStretch(0, 8)
            sub_layout.setStretch(1, 2)
        else:
            sub_layout.setStretch(0, 10)
            sub_layout.setStretch(1, 0)
            subsec.hide()

        if xid != "recovery_time":
            """
            添加 时间
            """
            itime.hide()

        # 添加获取的操作

        time_interval = QWidget(dialog)
        page_layout.addWidget(time_interval, 1, 0)
        time_interval_layout = QHBoxLayout(time_interval)
        time_interval_layout.addWidget(
            QLabel("开始时间"),
        )
        start_time = QLineEdit(time_interval)
        start_time.setText(config["start_time"])
        end_time = QLineEdit(time_interval)
        end_time.setText(config["end_time"])
        time_interval_layout.addWidget(
            start_time,
        )
        time_interval_layout.addWidget(
            QLabel("结束时间"),
        )
        time_interval_layout.addWidget(
            end_time,
        )
        refresh_btn = QPushButton("刷新", dialog)

        # fix_btn = QPushButton("修复时间", dialog)
        def show_new_page(x):
            print("收到的返回结果", x)
            page_view.setUrl(QUrl.fromLocalFile(x.get("url")))

        dialog.mess.connect(show_new_page)

        def on_refresh():
            config["start_time"] = start_time.text()  # 开始时间
            config["end_time"] = end_time.text()  # 结束时间
            config["file_list"] = []  # 文件列表
            config["qulity_type"] = []  # 固定状态
            config["interval"] = interval.text()
            for btn in qulity_type.buttons():
                if btn.isChecked():
                    config["qulity_type"].append(qulity_type.id(btn))
            for item_index in range(items_model.rowCount()):
                item = items_model.item(item_index)
                if item.checkState() == Qt.Checked:
                    config["file_list"].append(item.text())
            page_view.setUrl(
                QUrl.fromLocalFile(
                    os.path.join(
                        os.path.split(top_path)[0],
                        "report",
                        "templates",
                        "loading.html",
                    )
                )
            )
            SharedVar.TASKPUSH.put(config)

        def on_fix():
            config["viewid"] = uuid.uuid4().hex
            on_refresh()

        refresh_btn.clicked.connect(on_refresh)
        # fix_btn.clicked.connect(on_fix)
        page_layout.addWidget(refresh_btn, 1, 1)
        # page_layout.addWidget(fix_btn,1,2)
        page_layout.setColumnStretch(0, 13)
        page_layout.setColumnStretch(1, 3)
        page_layout.setRowStretch(0, 17)
        # page_layout.setRowStretch(0,17) 设置行的高度
        page_layout.setRowStretch(1, 1)
        # .setRowStretch(1,1)
        dialog.setLayout(page_layout)

        def concat_tag_page(title, page, config, vid):
            """
            页签组
            :param title: 显示的名称
            :param page: 对应的Qdialog
            :param config: 配置
            :param vid: 对应的窗口id
            :return:
            """
            item = QListWidgetItem(wig.tab_lables)
            setattr(item, "page", page)
            item.setSelected(True)
            # print(title)
            item.setData(3, vid)
            item.setText(title)
            wd = TagListWidgetItem(title, page)
            # item.addAction(QAction("删除",item))
            wig.tab_lables.addItem(item)

            # 替换显示内容
            wd.concat(item, wig.tab_lables)
            # print(item.data(3))

        # 通过父组件添加索引
        concat_tag_page(self.analyze_nanl_page[xid], dialog, config, dialog_id)
        # 显示
        dialog.show()

        def realase_page():
            # delattr(wig, 'thread' + '_' + _id,)
            delattr(
                wig,
                dialog_id,
            )
            dialog.destroy()
            for i in range(wig.tab_lables.count()):
                if wig.tab_lables.item(i).data(3) == dialog_id:
                    wig.tab_lables.takeItem(i)
                    break

        dialog.rejected.connect(realase_page)

        # print('config===>',config)
        # func = getattr(self, "open_" + xid + "_page")
        on_refresh()
        return dialog

    def add_analye_ana(self):
        """
        添加打开的对应功能
        :return:
        """
        self.analyze_nanl_page = {
            "fix_rate": "固定率分析",
            "aging": "龄期分析",
            "in_precision": "内符合精度分析",
            "horizontal_precision": "水平精度分析",
            "high_precision": "高程精度分析",
            "steady_precision_of_course": "航向精度分析",
            "orientation_precision": "姿态精度分析",
            "speed_precision": "速度精度分析",
            "recovery_time": "重收敛时间分析",
            # "rtk": "RTK后处理分析",
        }
        a = QAction("数据分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_data_analysis_page)
        a = QAction("固定率分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_fix_rate_page)
        a = QAction("龄期分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_age_page)
        a = QAction("内符合精度分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_in_precision_page)
        a = QAction("水平精度分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_horizontal_precision_page)
        a = QAction("高程精度分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_high_precision_page)
        a = QAction("姿态精度分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_orientation_precision_page)
        a = QAction("速度精度分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_speed_precision_page)
        a = QAction("重收敛时间分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_recovery_time_page)
        a = QAction("VRS数据分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_vrs_page)
        a = QAction("RTK后处理分析", self.analyze_nanl)
        self.analyze_nanl.addAction(a)
        a.triggered.connect(self.open_rtk_page)
        # self.menubar.addAction(self.device_menu.menuAction())
        self.menubar.addMenu(self.analyze_menu)

    def open_fix_rate_page(self):
        wig = self.create_ana_page(self.analyze_nanl_page["fix_rate"], "fix_rate")
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QHBoxLayout(wig)
            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")
            box = QWebEngineView()
            wigl.addWidget(box, 3)

            control_pannel = QWidget(wig)
            wigl.addWidget(control_pannel, 1)
            cpl = QGridLayout(control_pannel)
            selectbtn = QPushButton("添加文件", wig)
            cpl.addWidget(selectbtn, 0, 0)
            # 还是以选择文件夹为优先
            selectbtn.clicked.connect(wig.selected_dilog.show)
            filepanel = QListView(wig)
            views = QStandardItemModel()
            # 设置右键
            filepanel.setModel(views)
            filepanel.setContextMenuPolicy(Qt.CustomContextMenu)
            top_path = os.path.dirname(os.path.abspath(__file__))
            top_path = os.path.join(os.path.split(top_path)[0], "report")

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(filepanel.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(filepanel.mapToGlobal(pos))

            filepanel.customContextMenuRequested.connect(on_context_menu)

            def add_route_file(paths):
                # rc = wig.model.rowCount()

                for p in paths:
                    if os.path.isfile(p):
                        item = QStandardItem(p)
                        item.setCheckable(True)
                        item.setCheckState(Qt.Checked)
                        views.appendRow(item)
                        # wig.model.setItem(rc, 0, QStandardItem(p))
                        # wig.model.setItem(rc, 1, QStandardItem(f'{round(os.path.getsize(p) / 1024,2)} KB'))
                        # wig.model.setItem(rc, 2, QStandardItem(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                        # wig.model.setItem(rc, 3, QStandardItem('等待'))
                        # tmp = p.replace('NMEARAW.txt', '-GGA.txt')
                        # wig.model.setItem(rc, 4, QStandardItem(p + '-GGA.txt' if p == tmp else tmp))
                        # rc+=1
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                item = QStandardItem(fp)
                                item.setCheckable(True)
                                item.setCheckState(Qt.Checked)
                                views.appendRow(item)

            wig.selected_dilog.path.connect(add_route_file)
            cpl.addWidget(filepanel, 1, 0, 10, 5)
            cpl.addWidget(QLabel("开始时间", wig), 11, 0)
            left = QSpinBox(wig)
            left.setRange(-1, 1000000000)
            right = QSpinBox(wig)
            right.setRange(-1, 1000000000)
            right.setValue(1000000000)
            cpl.addWidget(left, 11, 1, 1, 2)
            cpl.addWidget(right, 12, 1, 1, 2)
            cpl.addWidget(QLabel("结束时间", wig), 12, 0)
            confirm = QPushButton("开始分析", wig)
            cpl.addWidget(confirm, 12, 3)

            # 创建两个绘图的区域
            # fix_ = QWebEngineView(wig)
            # fb=QGroupBox(wig)
            #
            # fbv = QVBoxLayout(fb)
            #
            # fbv.addWidget(fix_)
            #
            #
            # boxvl.addWidget(fb,1)

            def update_fix_chart(files):
                box.setUrl(QUrl.fromLocalFile(files))

            def start_fix_rate_analysis():

                files = []
                # 获取文件列表
                # fb_chart.removeAllSeries()
                # qt_chart.removeAllSeries()
                files_count = views.rowCount()
                for i in range(files_count):
                    p = views.item(i).text()
                    print(p, views.item(i).checkState())
                    if views.item(i).checkState() == Qt.Checked:
                        files.append(p)

                l, r = left.value(), right.value()
                wig.workt = CalculationThread(files, read_data2serise, top_path, l, r)
                wig.workt.result_ready.connect(update_fix_chart)
                wig.workt.start()

            confirm.clicked.connect(start_fix_rate_analysis)

        # QMessageBox.information(self, "提示", "功能开发中....")

    def open_age_page(self):
        wig = self.create_ana_page(self.analyze_nanl_page["aging"], "aging")
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QHBoxLayout(wig)
            # left_widget = QWidget(wig)
            brower = QWebEngineView()
            settings = brower.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")
            # wigl.addWidget(left_widget,5)
            wigl.addWidget(brower, 4)
            right_widget = QGroupBox(wig, "选择")
            wigl.addWidget(right_widget, 1)
            # left_layout = QVBoxLayout(left_widget)
            # left_layout.addWidget(brower,1)
            right_layout = QGridLayout(right_widget)
            selectbtn = QPushButton("添加文件", wig)
            clearbtn = QPushButton("清空", wig)
            # 还是以选择文件夹为优先
            filepanel = QListView(wig)
            views = QStandardItemModel()
            # 设置右键
            filepanel.setModel(views)

            filepanel.setContextMenuPolicy(Qt.CustomContextMenu)
            clearbtn.clicked.connect(lambda: views.clear())
            selectbtn.clicked.connect(wig.selected_dilog.show)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(filepanel.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(filepanel.mapToGlobal(pos))

            filepanel.customContextMenuRequested.connect(on_context_menu)

            def add_nmea_file(paths):
                # rc = wig.model.rowCount()

                for p in paths:
                    if os.path.isfile(p):
                        item = QStandardItem(p)
                        item.setCheckable(True)
                        item.setCheckState(Qt.Checked)
                        views.appendRow(item)
                        # wig.model.setItem(rc, 0, QStandardItem(p))
                        # wig.model.setItem(rc, 1, QStandardItem(f'{round(os.path.getsize(p) / 1024,2)} KB'))
                        # wig.model.setItem(rc, 2, QStandardItem(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                        # wig.model.setItem(rc, 3, QStandardItem('等待'))
                        # tmp = p.replace('NMEARAW.txt', '-GGA.txt')
                        # wig.model.setItem(rc, 4, QStandardItem(p + '-GGA.txt' if p == tmp else tmp))
                        # rc+=1
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                item = QStandardItem(fp)
                                item.setCheckable(True)
                                item.setCheckState(Qt.Checked)
                                views.appendRow(item)

            wig.selected_dilog.path.connect(add_nmea_file)
            right_layout.addWidget(selectbtn, 0, 0, 1, 1)
            right_layout.addWidget(clearbtn, 0, 1, 1, 1)

            right_layout.addWidget(filepanel, 1, 0, 6, 4)
            left_time = QSpinBox(wig)
            right_time = QSpinBox(wig)
            left_time.setRange(-1, 1000000000)
            right_time.setRange(-1, 1000000000)
            right_time.setValue(10000000)
            right_layout.addWidget(QLabel("开始时间"), 8, 0, 1, 1)
            right_layout.addWidget(left_time, 8, 1, 1, 4)
            right_layout.addWidget(QLabel("结束时间"), 9, 0, 1, 1)
            right_layout.addWidget(right_time, 9, 1, 1, 4)
            start_btn = QPushButton("开始分析", wig)
            right_layout.addWidget(start_btn, 10, 0, 1, 5)

            def update_aging_page(url):
                brower.setUrl(QUrl.fromLocalFile(url))
                if hasattr(wig, "workt") and hasattr(wig.workt, "css_list"):
                    for i in wig.workt.css_list:
                        # 推测可能没有生效
                        with open(i, "r", encoding="urf-8") as f:
                            SCRIPT = """
                                (function() {
                                css = document.createElement('style');
                                css.type = 'text/css';
                                css.id = "%s";
                                document.head.appendChild(css);
                                css.innerText = `%s`;
                                })()
                                """ % (
                                i,
                                f.read(),
                            )
                            script = QWebEngineScript()
                            brower.page().runJavaScript(
                                SCRIPT, QWebEngineScript.ApplicationWorld
                            )
                            script.setName(i)
                            script.setSourceCode(SCRIPT)
                            script.setInjectionPoint(QWebEngineScript.DocumentReady)
                            script.setRunsOnSubFrames(True)
                            script.setWorldId(QWebEngineScript.ApplicationWorld)
                            brower.page().scripts().insert(script)

            def start_aging_analysis():
                count = views.rowCount()
                files = [
                    views.item(item).text()
                    for item in range(count)
                    if views.item(item).checkState() == Qt.Checked
                ]

                wig.workt = AgingThread(files, left_time.value(), right_time.value())
                wig.workt.result_ready.connect(
                    lambda x: brower.setUrl(QUrl.fromLocalFile(x))
                )
                wig.workt.start()

            start_btn.clicked.connect(start_aging_analysis)

        # QMessageBox.information(self, "提示", "功能开发中....")

    def open_in_precision_page(self):
        wig = self.create_ana_page(
            self.analyze_nanl_page["in_precision"], "in_precision"
        )
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QHBoxLayout(wig)
            # left_widget = QWidget(wig)
            brower = QWebEngineView()
            settings = brower.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")
            # wigl.addWidget(left_widget,5)
            wigl.addWidget(brower, 4)
            right_widget = QGroupBox(wig, "选择")
            wigl.addWidget(right_widget, 1)
            # left_layout = QVBoxLayout(left_widget)
            # left_layout.addWidget(brower,1)
            right_layout = QGridLayout(right_widget)
            selectbtn = QPushButton("添加文件", wig)
            clearbtn = QPushButton("清空", wig)
            # 还是以选择文件夹为优先
            filepanel = QListView(wig)
            views = QStandardItemModel()
            # 设置右键
            filepanel.setModel(views)

            filepanel.setContextMenuPolicy(Qt.CustomContextMenu)
            clearbtn.clicked.connect(lambda: views.clear())
            selectbtn.clicked.connect(wig.selected_dilog.show)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(filepanel.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(filepanel.mapToGlobal(pos))

            filepanel.customContextMenuRequested.connect(on_context_menu)

            def add_nmea_file(paths):
                # rc = wig.model.rowCount()

                for p in paths:
                    if os.path.isfile(p):
                        item = QStandardItem(p)
                        item.setCheckable(True)
                        item.setCheckState(Qt.Checked)
                        views.appendRow(item)
                        # wig.model.setItem(rc, 0, QStandardItem(p))
                        # wig.model.setItem(rc, 1, QStandardItem(f'{round(os.path.getsize(p) / 1024,2)} KB'))
                        # wig.model.setItem(rc, 2, QStandardItem(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                        # wig.model.setItem(rc, 3, QStandardItem('等待'))
                        # tmp = p.replace('NMEARAW.txt', '-GGA.txt')
                        # wig.model.setItem(rc, 4, QStandardItem(p + '-GGA.txt' if p == tmp else tmp))
                        # rc+=1
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                item = QStandardItem(fp)
                                item.setCheckable(True)
                                item.setCheckState(Qt.Checked)
                                views.appendRow(item)

            wig.selected_dilog.path.connect(add_nmea_file)
            right_layout.addWidget(selectbtn, 0, 0, 1, 1)
            right_layout.addWidget(clearbtn, 0, 1, 1, 1)

            right_layout.addWidget(filepanel, 1, 0, 6, 4)
            left_time = QSpinBox(wig)
            right_time = QSpinBox(wig)
            left_time.setRange(-1, 1000000000)
            right_time.setRange(-1, 1000000000)
            right_time.setValue(10000000)
            right_layout.addWidget(QLabel("开始时间"), 8, 0, 1, 1)
            right_layout.addWidget(left_time, 8, 1, 1, 4)
            right_layout.addWidget(QLabel("结束时间"), 9, 0, 1, 1)
            right_layout.addWidget(right_time, 9, 1, 1, 4)
            start_btn = QPushButton("开始分析", wig)
            right_layout.addWidget(start_btn, 10, 0, 1, 5)

            def update_in_precision_page(url):
                brower.setUrl(QUrl.fromLocalFile(url))

            def start_in_precision_analysis():
                count = views.rowCount()
                files = [
                    views.item(item).text()
                    for item in range(count)
                    if views.item(item).checkState() == Qt.Checked
                ]

                wig.workt = in_precision_Thread(
                    files, left_time.value(), right_time.value()
                )
                wig.workt.result_ready.connect(
                    lambda x: brower.setUrl(QUrl.fromLocalFile(x))
                )
                wig.workt.start()

            start_btn.clicked.connect(start_in_precision_analysis)

        # QMessageBox.information(self, "提示", "功能开发中....")

    def open_horizontal_precision_page(self):
        wig = self.create_ana_page(
            self.analyze_nanl_page["horizontal_precision"], "horizontal_precision"
        )
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QHBoxLayout(wig)
            # left_widget = QWidget(wig)
            brower = QWebEngineView()
            settings = brower.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")
            # wigl.addWidget(left_widget,5)
            wigl.addWidget(brower, 4)
            right_widget = QGroupBox(wig, "选择")
            wigl.addWidget(right_widget, 1)
            # left_layout = QVBoxLayout(left_widget)
            # left_layout.addWidget(brower,1)
            right_layout = QGridLayout(right_widget)
            selectbtn = QPushButton("添加文件", wig)
            clearbtn = QPushButton("清空", wig)
            # 还是以选择文件夹为优先
            filepanel = QListView(wig)
            views = QStandardItemModel()
            # 设置右键
            filepanel.setModel(views)

            filepanel.setContextMenuPolicy(Qt.CustomContextMenu)
            clearbtn.clicked.connect(lambda: views.clear())
            selectbtn.clicked.connect(wig.selected_dilog.show)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(filepanel.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(filepanel.mapToGlobal(pos))

            filepanel.customContextMenuRequested.connect(on_context_menu)

            def add_nmea_file(paths):
                # rc = wig.model.rowCount()

                for p in paths:
                    if os.path.isfile(p):
                        item = QStandardItem(p)
                        item.setCheckable(True)
                        item.setCheckState(Qt.Checked)
                        views.appendRow(item)
                        # wig.model.setItem(rc, 0, QStandardItem(p))
                        # wig.model.setItem(rc, 1, QStandardItem(f'{round(os.path.getsize(p) / 1024,2)} KB'))
                        # wig.model.setItem(rc, 2, QStandardItem(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                        # wig.model.setItem(rc, 3, QStandardItem('等待'))
                        # tmp = p.replace('NMEARAW.txt', '-GGA.txt')
                        # wig.model.setItem(rc, 4, QStandardItem(p + '-GGA.txt' if p == tmp else tmp))
                        # rc+=1
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                item = QStandardItem(fp)
                                item.setCheckable(True)
                                item.setCheckState(Qt.Checked)
                                views.appendRow(item)

            wig.selected_dilog.path.connect(add_nmea_file)
            right_layout.addWidget(selectbtn, 0, 0, 1, 1)
            right_layout.addWidget(clearbtn, 0, 1, 1, 1)

            right_layout.addWidget(filepanel, 1, 0, 6, 4)
            left_time = QSpinBox(wig)
            right_time = QSpinBox(wig)
            left_time.setRange(-1, 1000000000)
            right_time.setRange(-1, 1000000000)
            right_time.setValue(10000000)
            right_layout.addWidget(QLabel("开始时间"), 8, 0, 1, 1)
            right_layout.addWidget(left_time, 8, 1, 1, 4)
            right_layout.addWidget(QLabel("结束时间"), 9, 0, 1, 1)
            right_layout.addWidget(right_time, 9, 1, 1, 4)
            start_btn = QPushButton("开始分析", wig)
            right_layout.addWidget(start_btn, 10, 0, 1, 5)

            def update_in_precision_page(url):
                brower.setUrl(QUrl.fromLocalFile(url))

            def start_horizontal_precision_analysis():
                count = views.rowCount()
                files = [
                    views.item(item).text()
                    for item in range(count)
                    if views.item(item).checkState() == Qt.Checked
                ]

                wig.workt = Precision_Thread(
                    files, left_time.value(), right_time.value(), "horizontal_precision"
                )
                wig.workt.result_ready.connect(
                    lambda x: brower.setUrl(QUrl.fromLocalFile(x))
                )
                wig.workt.start()

            start_btn.clicked.connect(start_horizontal_precision_analysis)

    def open_high_precision_page(self):
        wig = self.create_ana_page(
            self.analyze_nanl_page["high_precision"], "high_precision"
        )
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QHBoxLayout(wig)
            # left_widget = QWidget(wig)
            brower = QWebEngineView()
            settings = brower.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")
            # wigl.addWidget(left_widget,5)
            wigl.addWidget(brower, 4)
            right_widget = QGroupBox(wig, "选择")
            wigl.addWidget(right_widget, 1)
            # left_layout = QVBoxLayout(left_widget)
            # left_layout.addWidget(brower,1)
            right_layout = QGridLayout(right_widget)
            selectbtn = QPushButton("添加文件", wig)
            clearbtn = QPushButton("清空", wig)
            # 还是以选择文件夹为优先
            filepanel = QListView(wig)
            views = QStandardItemModel()
            # 设置右键
            filepanel.setModel(views)

            filepanel.setContextMenuPolicy(Qt.CustomContextMenu)
            clearbtn.clicked.connect(lambda: views.clear())
            selectbtn.clicked.connect(wig.selected_dilog.show)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(filepanel.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(filepanel.mapToGlobal(pos))

            filepanel.customContextMenuRequested.connect(on_context_menu)

            def add_nmea_file(paths):
                # rc = wig.model.rowCount()

                for p in paths:
                    if os.path.isfile(p):
                        item = QStandardItem(p)
                        item.setCheckable(True)
                        item.setCheckState(Qt.Checked)
                        views.appendRow(item)
                        # wig.model.setItem(rc, 0, QStandardItem(p))
                        # wig.model.setItem(rc, 1, QStandardItem(f'{round(os.path.getsize(p) / 1024,2)} KB'))
                        # wig.model.setItem(rc, 2, QStandardItem(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                        # wig.model.setItem(rc, 3, QStandardItem('等待'))
                        # tmp = p.replace('NMEARAW.txt', '-GGA.txt')
                        # wig.model.setItem(rc, 4, QStandardItem(p + '-GGA.txt' if p == tmp else tmp))
                        # rc+=1
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                item = QStandardItem(fp)
                                item.setCheckable(True)
                                item.setCheckState(Qt.Checked)
                                views.appendRow(item)

            wig.selected_dilog.path.connect(add_nmea_file)
            right_layout.addWidget(selectbtn, 0, 0, 1, 1)
            right_layout.addWidget(clearbtn, 0, 1, 1, 1)

            right_layout.addWidget(filepanel, 1, 0, 6, 4)
            left_time = QSpinBox(wig)
            right_time = QSpinBox(wig)
            left_time.setRange(-1, 1000000000)
            right_time.setRange(-1, 1000000000)
            right_time.setValue(10000000)
            right_layout.addWidget(QLabel("开始时间"), 8, 0, 1, 1)
            right_layout.addWidget(left_time, 8, 1, 1, 4)
            right_layout.addWidget(QLabel("结束时间"), 9, 0, 1, 1)
            right_layout.addWidget(right_time, 9, 1, 1, 4)
            start_btn = QPushButton("开始分析", wig)
            right_layout.addWidget(start_btn, 10, 0, 1, 5)

            def update_in_precision_page(url):
                brower.setUrl(QUrl.fromLocalFile(url))

            def start_in_precision_analysis():
                count = views.rowCount()
                files = [
                    views.item(item).text()
                    for item in range(count)
                    if views.item(item).checkState() == Qt.Checked
                ]

                wig.workt = Precision_Thread(
                    files, left_time.value(), right_time.value(), "high_precision"
                )
                wig.workt.result_ready.connect(
                    lambda x: brower.setUrl(QUrl.fromLocalFile(x))
                )
                wig.workt.start()

            start_btn.clicked.connect(start_in_precision_analysis)

    def open_orientation_precision_page(self):
        wig = self.create_ana_page(
            self.analyze_nanl_page["orientation_precision"], "orientation_precision"
        )
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QHBoxLayout(wig)
            # left_widget = QWidget(wig)
            brower = QWebEngineView()
            settings = brower.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")
            # wigl.addWidget(left_widget,5)
            wigl.addWidget(brower, 4)
            right_widget = QGroupBox(wig, "选择")
            wigl.addWidget(right_widget, 1)
            # left_layout = QVBoxLayout(left_widget)
            # left_layout.addWidget(brower,1)
            right_layout = QGridLayout(right_widget)
            selectbtn = QPushButton("添加文件", wig)
            clearbtn = QPushButton("清空", wig)
            # 还是以选择文件夹为优先
            filepanel = QListView(wig)
            views = QStandardItemModel()
            # 设置右键
            filepanel.setModel(views)

            filepanel.setContextMenuPolicy(Qt.CustomContextMenu)
            clearbtn.clicked.connect(lambda: views.clear())
            selectbtn.clicked.connect(wig.selected_dilog.show)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(filepanel.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(filepanel.mapToGlobal(pos))

            filepanel.customContextMenuRequested.connect(on_context_menu)

            def add_nmea_file(paths):
                # rc = wig.model.rowCount()

                for p in paths:
                    if os.path.isfile(p):
                        item = QStandardItem(p)
                        item.setCheckable(True)
                        item.setCheckState(Qt.Checked)
                        views.appendRow(item)
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                item = QStandardItem(fp)
                                item.setCheckable(True)
                                item.setCheckState(Qt.Checked)
                                views.appendRow(item)

            wig.selected_dilog.path.connect(add_nmea_file)
            right_layout.addWidget(selectbtn, 0, 0, 1, 1)
            right_layout.addWidget(clearbtn, 0, 1, 1, 1)

            right_layout.addWidget(filepanel, 1, 0, 6, 4)
            left_time = QSpinBox(wig)
            right_time = QSpinBox(wig)
            left_time.setRange(-1, 1000000000)
            right_time.setRange(-1, 1000000000)
            right_time.setValue(10000000)
            right_layout.addWidget(QLabel("开始时间"), 8, 0, 1, 1)
            right_layout.addWidget(left_time, 8, 1, 1, 4)
            right_layout.addWidget(QLabel("结束时间"), 9, 0, 1, 1)
            right_layout.addWidget(right_time, 9, 1, 1, 4)
            start_btn = QPushButton("开始分析", wig)
            right_layout.addWidget(start_btn, 10, 0, 1, 5)

            def update_in_precision_page(url):
                brower.setUrl(QUrl.fromLocalFile(url))

            def start_orientation_precision_analysis():
                count = views.rowCount()
                files = [
                    views.item(item).text()
                    for item in range(count)
                    if views.item(item).checkState() == Qt.Checked
                ]

                wig.workt = orientation_precision_Thread(
                    files, left_time.value(), right_time.value()
                )
                wig.workt.result_ready.connect(
                    lambda x: brower.setUrl(QUrl.fromLocalFile(x))
                )
                wig.workt.start()

            start_btn.clicked.connect(start_orientation_precision_analysis)
        # QMessageBox.information(self, "提示", "功能开发中....")

    def open_speed_precision_page(self):
        wig = self.create_ana_page(
            self.analyze_nanl_page["speed_precision"], "speed_precision"
        )
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QHBoxLayout(wig)
            # left_widget = QWidget(wig)
            brower = QWebEngineView()
            settings = brower.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")
            # wigl.addWidget(left_widget,5)
            wigl.addWidget(brower, 4)
            right_widget = QGroupBox(wig, "选择")
            wigl.addWidget(right_widget, 1)
            # left_layout = QVBoxLayout(left_widget)
            # left_layout.addWidget(brower,1)
            right_layout = QGridLayout(right_widget)
            selectbtn = QPushButton("添加文件", wig)
            clearbtn = QPushButton("清空", wig)
            # 还是以选择文件夹为优先
            filepanel = QListView(wig)
            views = QStandardItemModel()
            # 设置右键
            filepanel.setModel(views)

            filepanel.setContextMenuPolicy(Qt.CustomContextMenu)
            clearbtn.clicked.connect(lambda: views.clear())
            selectbtn.clicked.connect(wig.selected_dilog.show)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(filepanel.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(filepanel.mapToGlobal(pos))

            filepanel.customContextMenuRequested.connect(on_context_menu)

            def add_nmea_file(paths):
                # rc = wig.model.rowCount()

                for p in paths:
                    if os.path.isfile(p):
                        item = QStandardItem(p)
                        item.setCheckable(True)
                        item.setCheckState(Qt.Checked)
                        views.appendRow(item)
                        # wig.model.setItem(rc, 0, QStandardItem(p))
                        # wig.model.setItem(rc, 1, QStandardItem(f'{round(os.path.getsize(p) / 1024,2)} KB'))
                        # wig.model.setItem(rc, 2, QStandardItem(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                        # wig.model.setItem(rc, 3, QStandardItem('等待'))
                        # tmp = p.replace('NMEARAW.txt', '-GGA.txt')
                        # wig.model.setItem(rc, 4, QStandardItem(p + '-GGA.txt' if p == tmp else tmp))
                        # rc+=1
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                item = QStandardItem(fp)
                                item.setCheckable(True)
                                item.setCheckState(Qt.Checked)
                                views.appendRow(item)

            wig.selected_dilog.path.connect(add_nmea_file)
            right_layout.addWidget(selectbtn, 0, 0, 1, 1)
            right_layout.addWidget(clearbtn, 0, 1, 1, 1)

            right_layout.addWidget(filepanel, 1, 0, 6, 4)
            left_time = QSpinBox(wig)
            right_time = QSpinBox(wig)
            left_time.setRange(-1, 1000000000)
            right_time.setRange(-1, 1000000000)
            right_time.setValue(10000000)
            right_layout.addWidget(QLabel("开始时间"), 8, 0, 1, 1)
            right_layout.addWidget(left_time, 8, 1, 1, 4)
            right_layout.addWidget(QLabel("结束时间"), 9, 0, 1, 1)
            right_layout.addWidget(right_time, 9, 1, 1, 4)
            start_btn = QPushButton("开始分析", wig)
            right_layout.addWidget(start_btn, 10, 0, 1, 5)

            def update_in_precision_page(url):
                brower.setUrl(QUrl.fromLocalFile(url))

            def start_in_precision_analysis():
                count = views.rowCount()
                files = [
                    views.item(item).text()
                    for item in range(count)
                    if views.item(item).checkState() == Qt.Checked
                ]

                wig.workt = Precision_Thread(
                    files, left_time.value(), right_time.value(), "speed_precision"
                )
                wig.workt.result_ready.connect(
                    lambda x: brower.setUrl(QUrl.fromLocalFile(x))
                )
                wig.workt.start()

            start_btn.clicked.connect(start_in_precision_analysis)

    def open_recovery_time_page(self):
        wig = self.create_ana_page(
            self.analyze_nanl_page["recovery_time"], "recovery_time"
        )
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QHBoxLayout(wig)
            # left_widget = QWidget(wig)
            brower = QWebEngineView()
            settings = brower.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)

            wig.selected_dilog = FileBrowserWindow()
            wig.selected_dilog.setWindowTitle("选择NMEA文件")
            # wigl.addWidget(left_widget,5)
            wigl.addWidget(brower, 4)
            right_widget = QGroupBox(wig, "选择")
            wigl.addWidget(right_widget, 1)
            # left_layout = QVBoxLayout(left_widget)
            # left_layout.addWidget(brower,1)
            right_layout = QGridLayout(right_widget)
            selectbtn = QPushButton("添加文件", wig)
            clearbtn = QPushButton("清空", wig)
            # 还是以选择文件夹为优先
            filepanel = QListView(wig)
            views = QStandardItemModel()
            # 设置右键
            filepanel.setModel(views)

            filepanel.setContextMenuPolicy(Qt.CustomContextMenu)
            clearbtn.clicked.connect(lambda: views.clear())
            selectbtn.clicked.connect(wig.selected_dilog.show)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: views.removeRow(filepanel.indexAt(pos).row())
                )
                menu.addAction(ac)
                menu.exec_(filepanel.mapToGlobal(pos))

            filepanel.customContextMenuRequested.connect(on_context_menu)

            def add_nmea_file(paths):
                # rc = wig.model.rowCount()

                for p in paths:
                    if os.path.isfile(p):
                        item = QStandardItem(p)
                        item.setCheckable(True)
                        item.setCheckState(Qt.Checked)
                        views.appendRow(item)
                    else:
                        for p, _, nps in os.walk(p):
                            for fp in nps:
                                fp = os.path.join(p, fp)
                                item = QStandardItem(fp)
                                item.setCheckable(True)
                                item.setCheckState(Qt.Checked)
                                views.appendRow(item)

            wig.selected_dilog.path.connect(add_nmea_file)
            right_layout.addWidget(selectbtn, 0, 0, 1, 1)
            right_layout.addWidget(clearbtn, 0, 1, 1, 1)

            right_layout.addWidget(filepanel, 1, 0, 6, 4)
            left_time = QSpinBox(wig)
            right_time = QSpinBox(wig)
            left_time.setRange(-1, 1000000000)
            right_time.setRange(-1, 1000000000)
            right_time.setValue(10000000)
            time_limit = QSpinBox(wig)
            right_layout.addWidget(QLabel("开始时间"), 8, 0, 1, 1)
            right_layout.addWidget(left_time, 8, 1, 1, 4)
            right_layout.addWidget(QLabel("结束时间"), 9, 0, 1, 1)
            right_layout.addWidget(right_time, 9, 1, 1, 4)
            right_layout.addWidget(QLabel("失锁时间"), 10, 0, 1, 1)
            right_layout.addWidget(time_limit, 10, 1, 1, 4)
            start_btn = QPushButton("开始分析", wig)
            right_layout.addWidget(start_btn, 11, 0, 1, 5)

            def update_in_precision_page(url):
                brower.setUrl(QUrl.fromLocalFile(url))

            def start_orientation_precision_analysis():
                count = views.rowCount()
                files = [
                    views.item(item).text()
                    for item in range(count)
                    if views.item(item).checkState() == Qt.Checked
                ]

                wig.workt = LockTimeReleaseThread(
                    files, left_time.value(), right_time.value(), time_limit.value()
                )
                wig.workt.result_ready.connect(
                    lambda x: brower.setUrl(QUrl.fromLocalFile(x))
                )
                wig.workt.start()

            start_btn.clicked.connect(start_orientation_precision_analysis)

    def open_vrs_page(self):
        QMessageBox.information(self, "提示", "功能开发中....")

    def open_rtk_page(self):
        wig = self.create_ana_page(self.analyze_nanl_page["rtk"], "rtk")
        if not hasattr(wig, "backend"):
            # 查找程序
            program = os.path.join(
                os.path.split(os.path.dirname(os.path.abspath(__file__)))[0],
                "extra",
                "rtkconv.exe",
            )
            wig.backend = QProcess(self)
            wig.backend.start(program)

            def realprocess(*args):
                delattr(wig, "backend")
                self.close_tab4id("rtk")

            wig.backend.finished.connect(realprocess)

        # QMessageBox.information(self, "提示", "功能开发中....")

    def open_online_report_page(self):
        if not hasattr(self, "online_report"):
            self.online_report = QDialog(self)
            self.online_report.widt = OnlineReportWidget(self.online_report)
            lay = QHBoxLayout(self.online_report)
            self.online_report.setLayout(lay)
            self.online_report_layout = lay
            lay.addWidget(self.online_report.widt)
            self.online_report.setWindowTitle("上线报告")
        self.online_report.show()

    def open_dimension_report_page(self):
        wig = self.create_ana_page("维度分析报告", "dimension_report")
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QVBoxLayout(wig)
            config = QGroupBox(wig)
            configl = QGridLayout(config)
            wigl.addWidget(config)

            # 文件导入的功能
            file_model = QStandardItemModel()
            file_model.setHorizontalHeaderLabels(["文件和文件夹"])
            folder = FolderQLineEdit(wig)
            folder.setPlaceholderText("双击选择主文件夹")
            configl.addWidget(QLabel("选择文件"), 0, 0, 1, 1)
            configl.addWidget(folder, 0, 1, 1, 6)

            # 服务名称
            configl.addWidget(QLabel("服务名称"), 1, 0, 1, 1)
            service_mode = QButtonGroup(config)
            mode_one = QCheckBox("六分")
            service_mode.addButton(mode_one, 1)
            mode_one.setChecked(True)  # 模式一设置默认选中
            service_mode.addButton(QCheckBox("千寻"), 2)
            service_mode.addButton(QCheckBox("中移"), 3)
            service_mode.addButton(QCheckBox("腾讯"), 4)
            # 允许多选
            service_mode.setExclusive(False)
            for btni, btn in enumerate(service_mode.buttons(), 1):
                configl.addWidget(btn, 1, btni, 1, 1)

            # 设备名称
            configl.addWidget(QLabel("设备名称"), 2, 0, 1, 1)
            device_mode = QButtonGroup(config)
            mode_one = QCheckBox("F9P")
            device_mode.addButton(mode_one, 1)
            mode_one.setChecked(True)  # 模式一设置默认选中
            device_mode.addButton(QCheckBox("982"), 2)
            device_mode.addButton(QCheckBox("C385"), 3)
            device_mode.addButton(QCheckBox("LG69T"), 4)
            # 允许多选
            device_mode.setExclusive(False)
            for btni, btn in enumerate(device_mode.buttons(), 1):
                configl.addWidget(btn, 2, btni, 1, 1)

            # 取消，确定按钮
            cancel_btn = QPushButton("取消")
            accept_btn = QPushButton("确定")
            configl.addWidget(accept_btn, 3, 2, 1, 1)
            configl.addWidget(cancel_btn, 3, 3, 1, 1)

            # 结果展示列表
            result = QTableView()
            model = QStandardItemModel()

            # 列名称
            columns = ["文件路径", "服务名称", "设备名称", "结果文件", "状态"]
            model.setHorizontalHeaderLabels(columns)
            result.setModel(model)
            # 获取表头
            header = result.horizontalHeader()
            # 自动根据内容调整列宽
            header.setSectionResizeMode(QHeaderView.Stretch)
            wigl.addWidget(result)

            # 设置布局拉伸比例
            wigl.setStretch(0, 1)
            wigl.setStretch(1, 3)

            def start_process():
                """
                开始处理数据
                """
                # 判断任务处理状态，处理中无法再点击确定
                if self.is_processing:
                    QMessageBox.information(
                        wig, "提示", "数据处理中，请稍后再试。", QMessageBox.Ok
                    )
                    return
                if not folder.text():
                    QMessageBox.information(
                        wig, "提示", "请选择文件路径!", QMessageBox.Ok
                    )
                    return

                # 重置状态
                self.is_processing = True
                self.config.update(
                    {
                        "path": folder.text(),
                        "service_mode": [
                            btn.text()
                            for btn in service_mode.buttons()
                            if btn.isChecked()
                        ],
                        "device_mode": [
                            btn.text()
                            for btn in device_mode.buttons()
                            if btn.isChecked()
                        ],
                    }
                )

                print("页面选择的配置信息为：", self.config)

                # 立即在列表中添加信息，状态为“处理中”
                self.row_position = model.rowCount()

                model.appendRow(
                    [
                        QStandardItem(self.config["path"]),
                        QStandardItem(str(self.config["service_mode"])),
                        QStandardItem(str(self.config["device_mode"])),
                        QStandardItem(""),
                        QStandardItem("处理中"),
                    ]
                )
                # 设置居中对齐
                for col in range(model.columnCount()):
                    item = model.item(self.row_position, col)
                    if item:
                        item.setTextAlignment(Qt.AlignHCenter | Qt.AlignVCenter)

                wig.task = DimensionAnalysisReport(self.config)

                if hasattr(wig, "task_thread"):
                    """
                    先关闭再开启
                    """
                    wig.task_thread.quit()
                    wig.task_thread.wait()
                    delattr(wig, "task_thread")

                wig.task_thread = QThread()

                # 任务完成后更新状态
                def on_worker_finished():
                    self.is_processing = False
                    wig.task_thread.quit()
                    wig.task_thread.wait()
                    delattr(wig, "task_thread")
                    delattr(wig, "task")

                def on_message(message):
                    if message.get("file"):
                        # 查找刚刚添加的行，并更新文件路径和状态
                        model.setItem(
                            self.row_position, 3, QStandardItem(message.get("file"))
                        )  # 更新文件路径
                        model.setItem(
                            self.row_position, 4, QStandardItem("完成")
                        )  # 更新状态为“成功”
                    else:
                        model.setItem(
                            self.row_position, 4, QStandardItem("失败")
                        )  # 更新状态为“失败”
                        QMessageBox.information(
                            wig, "提示", message.get("msg"), QMessageBox.Ok
                        )

                wig.task.moveToThread(wig.task_thread)
                wig.task.message.connect(on_message)
                wig.task.finished.connect(on_worker_finished)
                wig.task_thread.started.connect(wig.task.run)
                wig.task_thread.start()

            def canal_task():
                if self.is_processing:
                    if hasattr(wig, "task_thread") and wig.task_thread.isRunning():
                        # 创建和显示任务取消中的弹窗
                        self.cancel_dialog = QMessageBox(wig)
                        self.cancel_dialog.setWindowTitle("任务取消中")
                        self.cancel_dialog.setText(
                            "任务取消中，正在终止进程，请稍等几秒钟..."
                        )
                        self.cancel_dialog.setStandardButtons(
                            QMessageBox.StandardButton.Ok
                        )
                        self.cancel_dialog.button(
                            QMessageBox.StandardButton.Ok
                        ).setEnabled(False)
                        self.cancel_dialog.show()

                        # 强制刷新界面以确保弹窗正确显示内容
                        QApplication.processEvents()

                        # 调用取消方法
                        wig.task.cancel()

                        def on_worker_canaled():
                            # 更新状态为“取消”
                            model.setItem(self.row_position, 4, QStandardItem("取消"))

                            # 关闭弹窗
                            if self.cancel_dialog.isVisible():
                                self.cancel_dialog.close()

                            # 提示用户任务已取消
                            QMessageBox.information(
                                wig, "提示", "任务已取消！", QMessageBox.Ok
                            )
                            self.is_processing = False

                        wig.task.canceled.connect(on_worker_canaled)

                else:
                    QMessageBox.information(
                        wig, "提示", "没有开始的任务，无法取消！", QMessageBox.Ok
                    )
                    return

            cancel_btn.clicked.connect(canal_task)
            accept_btn.clicked.connect(start_process)

    def open_analysis_report_page(self):
        wig = self.create_ana_page("通用分析报告", "analysis_report")
        if not hasattr(wig, "backend"):
            wig.backend = 1
            # 未初始化
            wigl = QVBoxLayout(wig)
            # 数据配置
            config = QGroupBox(
                wig,
            )
            wigl.addWidget(config)
            configl = QGridLayout(config)
            configl.addWidget(QLabel("报告名称"), 0, 0, 1, 1)
            name = QLineEdit()
            name.setText(f"系统测试报告-{datetime.date.today().strftime('%Y%m%d')}")
            configl.addWidget(name, 0, 1, 1, 3)
            configl.addWidget(QLabel("测试路线"), 0, 4, 1, 1)
            route = QLineEdit()
            route.setPlaceholderText("北京综合全程")
            configl.addWidget(route, 0, 5, 1, 3)

            # 测试数据类型
            configl.addWidget(QLabel("测试数据类型"), 1, 0, 1, 1)
            data_type = QButtonGroup(config)
            nmeabtn = QCheckBox("NMEA")
            data_type.addButton(nmeabtn, 0)
            nmeabtn.setChecked(True)
            floatbtn = QCheckBox("浮点数")
            data_type.addButton(floatbtn, 1)
            floatplusbtn = QCheckBox("浮点数+")
            data_type.addButton(floatplusbtn, 2)
            configl.addWidget(nmeabtn, 1, 1, 1, 1)
            configl.addWidget(floatbtn, 1, 2, 1, 1)
            configl.addWidget(floatplusbtn, 1, 3, 1, 1)

            # 真值数据类型
            configl.addWidget(QLabel("真值数据类型"), 2, 0, 1, 1)
            truth_data_type = QButtonGroup(config)
            truthnmeabtn = QCheckBox("NMEA")
            truth_data_type.addButton(truthnmeabtn, 0)
            truthnmeabtn.setChecked(True)
            truthfloatbtn = QCheckBox("浮点数")
            truth_data_type.addButton(truthfloatbtn, 1)
            truthfloatplusbtn = QCheckBox("浮点数+")
            truth_data_type.addButton(truthfloatplusbtn, 2)
            configl.addWidget(truthnmeabtn, 2, 1, 1, 1)
            configl.addWidget(truthfloatbtn, 2, 2, 1, 1)
            configl.addWidget(truthfloatplusbtn, 2, 3, 1, 1)

            # 报告模式
            configl.addWidget(QLabel("报告模式"), 3, 0, 1, 1)
            report_mode = QButtonGroup(config)
            mode_one = QCheckBox("模式一")
            report_mode.addButton(mode_one, 1)
            mode_one.setChecked(True)  # 模式一设置默认选中
            report_mode.addButton(QCheckBox("模式二"), 2)
            report_mode.addButton(QCheckBox("模式三"), 3)
            report_mode.addButton(QCheckBox("模式四"), 4)
            report_mode.addButton(QCheckBox("误差图"), 5)
            report_mode.addButton(QCheckBox("浮点精度"), 6)  # 新增浮点精度选项
            # 允许多选
            report_mode.setExclusive(False)
            for btni, btn in enumerate(report_mode.buttons(), 1):
                if btni <= 5:  # 前5个按钮放在第一行
                    configl.addWidget(btn, 3, btni, 1, 1)
                else:  # 第6个按钮放在第二行
                    configl.addWidget(btn, 4, btni - 5, 1, 1)

            # 速度要求
            configl.addWidget(QLabel("速度要求>"), 5, 0, 1, 1)
            speed = QLineEdit()
            speed.setText("-1")
            speed.setMaximumWidth(65)
            configl.addWidget(speed, 5, 1, 1, 1)
            configl.addWidget(
                QLabel("m/s   (卫导数据处理需限制速度>10m/s)"), 5, 2, 1, 4
            )

            # 水平固定错误阈值
            configl.addWidget(QLabel("水平固定错误阈值>"), 6, 0, 1, 1)
            distance = QLineEdit()
            distance.setText("10")
            distance.setMaximumWidth(50)
            configl.addWidget(distance, 6, 1, 1, 1)
            configl.addWidget(QLabel("cm"), 6, 2, 1, 1)

            # 高程固定错误阈值
            label = QLabel("高程固定错误阈值>")
            label.setAlignment(Qt.AlignmentFlag.AlignRight)
            configl.addWidget(label, 6, 3, 1, 2)
            height = QLineEdit()
            height.setText("20")
            height.setMaximumWidth(50)
            configl.addWidget(height, 6, 5, 1, 1)
            configl.addWidget(QLabel("cm"), 6, 6, 1, 1)

            # 测试设备误差补偿按钮
            configl.addWidget(QLabel("测试设备误差补偿"), 7, 0, 1, 1)
            compensation_btn = QPushButton("点击设置姿态误差补偿")
            distance_compensation_btn = QPushButton("点击设置距离误差补偿")
            configl.addWidget(compensation_btn, 7, 1, 1, 3)
            configl.addWidget(distance_compensation_btn, 7, 4, 1, 3)
            config.setLayout(configl)
            wigl.addWidget(config)
            self.setLayout(wigl)

            # 统计时间
            configl.addWidget(QLabel("开始时间"), 8, 0, 1, 1)
            left_time = QLineEdit()
            right_time = QLineEdit()
            left_time.setText(
                f"{(datetime.date.today() - datetime.timedelta(days=1)).strftime('%Y-%m-%d')} 00:00:00"
            )
            right_time.setText(f"{datetime.date.today().strftime('%Y-%m-%d')} 23:59:59")
            configl.addWidget(left_time, 8, 1, 1, 2)
            configl.addWidget(QLabel("结束时间"), 8, 4, 1, 1)
            configl.addWidget(right_time, 8, 5, 1, 2)

            # 统计结果
            cancel_btn = QPushButton("取消")
            accept_btn = QPushButton("确定")
            configl.addWidget(accept_btn, 10, 2, 1, 1)
            configl.addWidget(cancel_btn, 10, 3, 1, 1)
            listview = QListView(wig)
            filelist = QStandardItemModel()
            listview.setModel(filelist)

            # 文件导入的功能
            folder = FolderQLineEdit(wig)
            folder.setPlaceholderText("双击选择文件夹")
            configl.addWidget(QLabel("选择文件"), 9, 0, 1, 1)
            configl.addWidget(folder, 9, 1, 1, 6)
            configl.addWidget(listview, 0, 8, 11, 1)

            def select_file(folder):
                # 清除以前选择的
                filelist.clear()
                for root, dirs, files in os.walk(folder):
                    for file in files:
                        if (
                            file.endswith(".txt")
                            or file.endswith(".nmea")
                            or file.endswith(".NMEA")
                        ):

                            # 展示文件路径和文件名
                            # item = QStandardItem(os.path.join(root, file))

                            # 展示文件名
                            item = QStandardItem(file)
                            item.setData(os.path.join(root, file), Qt.UserRole)
                            item.setCheckable(True)
                            item.setCheckState(Qt.Checked)
                            if file.find("真值") != -1:
                                item.setIcon(
                                    QIcon(
                                        os.path.join(
                                            os.path.split(top_path)[0],
                                            "resource",
                                            "real.png",
                                        )
                                    )
                                )
                            filelist.appendRow(item)

            # 设置当前文件的版本
            wig.fileversion = uuid.uuid4().hex

            folder.path.connect(select_file)

            def on_context_menu(pos):
                menu = QMenu()
                ac = QAction("删除")
                ac.triggered.connect(
                    lambda: filelist.removeRow(listview.indexAt(pos).row())
                )
                menu.addAction(ac)
                bc = QAction("清空")
                bc.triggered.connect(lambda: filelist.clear())
                menu.addAction(bc)
                cc = QAction("设置为真值")
                cc.triggered.connect(
                    lambda: filelist.item(listview.indexAt(pos).row()).setIcon(
                        QIcon(
                            os.path.join(
                                os.path.split(top_path)[0], "resource", "real.png"
                            )
                        )
                    )
                )
                bc = QAction("取消真值设置")
                bc.triggered.connect(
                    lambda: filelist.item(listview.indexAt(pos).row()).setIcon(
                        QIcon(None)
                    )
                )
                menu.addAction(bc)
                menu.addAction(cc)
                menu.exec_(listview.mapToGlobal(pos))

            # 右键事件
            listview.setContextMenuPolicy(Qt.CustomContextMenu)
            listview.customContextMenuRequested.connect(on_context_menu)

            # 初始化列表区域
            result = QTableView()
            model = QStandardItemModel()

            # 列名称
            columns = [
                "报告名称",
                "测试路线",
                "报告模式",
                "时间区间",
                "结果文件",
                "状态",
            ]
            model.setHorizontalHeaderLabels(columns)
            result.setModel(model)

            # 获取表头
            header = result.horizontalHeader()
            # 自动根据内容调整列宽
            header.setSectionResizeMode(QHeaderView.Stretch)
            wigl.addWidget(result)

            # 设置布局拉伸比例
            wigl.setStretch(0, 1)
            wigl.setStretch(1, 3)

            def execute2excel():
                """
                处理逻辑
                @return:
                """
                # 判断任务处理状态，处理中无法再点击确定
                if self.is_processing:
                    QMessageBox.information(
                        wig, "提示", "数据处理中，请稍后再试。", QMessageBox.Ok
                    )
                    return

                # 重置状态
                self.is_processing = True

                # 获取选择的测试文件
                a_selected_files = [
                    item.data(Qt.UserRole)
                    for item in filelist.findItems("", Qt.MatchContains)
                    if item.checkState() == Qt.CheckState.Checked
                    and item.icon().isNull()
                ]

                # 从 self.config 中获取补偿数据
                pitch_er_dict = {
                    file: self.config.get("pitch_er", {}).get(file, 0)
                    for file in a_selected_files
                }
                roll_er_dict = {
                    file: self.config.get("roll_er", {}).get(file, 0)
                    for file in a_selected_files
                }
                yaw_er_dict = {
                    file: self.config.get("yaw_er", {}).get(file, 0)
                    for file in a_selected_files
                }

                self.config.update(
                    {
                        "name": name.text(),
                        "route": route.text(),
                        "data_type": data_type.checkedId(),
                        "truth_data_type": truth_data_type.checkedId(),
                        "report_mode": [
                            report_mode.id(btn)
                            for btn in report_mode.buttons()
                            if btn.isChecked()
                        ],
                        "start_time": left_time.text(),
                        "end_time": right_time.text(),
                        "speed": speed.text(),
                        "distance": distance.text(),
                        "height": height.text(),
                        "pitch_er": pitch_er_dict,
                        "roll_er": roll_er_dict,
                        "yaw_er": yaw_er_dict,
                        "realfile": [
                            item.data(Qt.UserRole)
                            for item in filelist.findItems("", Qt.MatchContains)
                            if item.checkState() == Qt.CheckState.Checked
                            and not item.icon().isNull()
                        ],
                        "files": a_selected_files,
                        "version": wig.fileversion,
                    }
                )

                if len(self.config["realfile"]) == 1:
                    self.config["realfile"] = self.config["realfile"][0]
                else:
                    QMessageBox.information(
                        wig,
                        "提示",
                        "选择的真值文件数量不正确，应该只选择一个真值文件，请重新选择文件！",
                        QMessageBox.Ok,
                    )
                    self.is_processing = False  # 重置状态为 False
                    return

                # 立即在列表中添加信息，状态为“处理中”
                self.row_position = model.rowCount()

                model.appendRow(
                    [
                        QStandardItem(self.config["name"]),
                        QStandardItem(self.config["route"]),
                        QStandardItem(str(self.config["report_mode"])),
                        QStandardItem(
                            f"{self.config['start_time']}-{self.config['end_time']}"
                        ),
                        QStandardItem(""),  # 结果文件还未生成
                        QStandardItem("处理中......"),  # 设置状态为“处理中”
                    ]
                )

                wig.task = AnalysisReport(self.config, tmp=os.path.split(top_path)[0])

                if hasattr(wig, "task_thread"):
                    """
                    先关闭再开启
                    """
                    wig.task_thread.quit()
                    wig.task_thread.wait()
                    delattr(wig, "task_thread")
                wig.task_thread = QThread()

                def on_worker_finished():
                    self.is_processing = False  # 任务完成后更新状态
                    wig.task_thread.quit()
                    wig.task_thread.wait()
                    delattr(wig, "task_thread")
                    delattr(wig, "task")

                def on_message(message):
                    if message.get("file"):
                        # 查找刚刚添加的行，并更新文件路径和状态
                        model.setItem(
                            self.row_position, 4, QStandardItem(message.get("file"))
                        )  # 更新文件路径
                        model.setItem(
                            self.row_position, 5, QStandardItem("完成")
                        )  # 更新状态为“成功”
                    else:
                        model.setItem(
                            self.row_position, 5, QStandardItem("失败")
                        )  # 更新状态为“失败”
                        QMessageBox.information(
                            wig, "提示", message.get("msg"), QMessageBox.Ok
                        )

                wig.task.moveToThread(wig.task_thread)
                wig.task.message.connect(on_message)
                wig.task.finished.connect(on_worker_finished)
                wig.task_thread.started.connect(wig.task.run)
                wig.task_thread.start()

            def open_compensation_config_page():
                """
                打开姿态补偿配置页面
                @return:
                """
                # 获取选择的测试文件
                selected_files = [
                    item.data(Qt.UserRole)
                    for item in filelist.findItems("", Qt.MatchContains)
                    if item.checkState() == Qt.CheckState.Checked
                    and item.icon().isNull()
                ]
                if not selected_files:
                    QMessageBox.warning(
                        wig,
                        "提示",
                        "请先勾选右侧列表内的测试文件之后再进行姿态补偿配置！",
                        QMessageBox.StandardButton.Ok,
                    )
                    return

                dialog = QDialog()
                dialog.setWindowTitle("姿态补偿配置")
                layout = QGridLayout()

                # 从 self.config 中获取补偿数据
                pitch_er_inputs = {
                    file: self.config.get("pitch_er", {}).get(file, 0)
                    for file in selected_files
                }
                roll_er_inputs = {
                    file: self.config.get("roll_er", {}).get(file, 0)
                    for file in selected_files
                }
                yaw_er_inputs = {
                    file: self.config.get("yaw_er", {}).get(file, 0)
                    for file in selected_files
                }

                # 遍历测试文件列表内的文件
                row = 0
                for file in selected_files:
                    # 提取文件名而不展示路径
                    filename = os.path.basename(file)
                    # 显示文件名在单独一行
                    layout.addWidget(
                        QLabel(f"【{filename}】"), row, 0, 1, 6
                    )  # 文件名占据整行，1行3列
                    # 下一行
                    row += 1
                    # 在下一行显示 pitch, roll, yaw，并放在同一行
                    layout.addWidget(QLabel("Pitch (°):"), row, 0)
                    pitch_input = QLineEdit()
                    pitch_input.setText(
                        str(int(pitch_er_inputs[file]))
                        if isinstance(pitch_er_inputs[file], (float, int))
                        and pitch_er_inputs[file] == int(pitch_er_inputs[file])
                        else str(pitch_er_inputs[file])
                    )
                    layout.addWidget(pitch_input, row, 1)
                    pitch_er_inputs[file] = pitch_input
                    layout.addWidget(QLabel("Roll (°):"), row, 2)
                    roll_input = QLineEdit()
                    roll_input.setText(
                        str(int(roll_er_inputs[file]))
                        if isinstance(roll_er_inputs[file], (float, int))
                        and roll_er_inputs[file] == int(roll_er_inputs[file])
                        else str(roll_er_inputs[file])
                    )
                    layout.addWidget(roll_input, row, 3)
                    roll_er_inputs[file] = roll_input
                    layout.addWidget(QLabel("Yaw (°):"), row, 4)
                    yaw_input = QLineEdit()
                    yaw_input.setText(
                        str(int(yaw_er_inputs[file]))
                        if isinstance(yaw_er_inputs[file], (float, int))
                        and yaw_er_inputs[file] == int(yaw_er_inputs[file])
                        else str(yaw_er_inputs[file])
                    )
                    layout.addWidget(yaw_input, row, 5)
                    yaw_er_inputs[file] = yaw_input
                    row += 1  # 下一行

                submit_btn = QPushButton("提交")
                clear_btn = QPushButton("清除")
                # 添加提交按钮，放在最后一行,居中展示
                layout.addWidget(submit_btn, row + 1, 1, 1, 2)
                # 添加提交按钮，放在最后一行,居中展示
                layout.addWidget(clear_btn, row + 1, 4, 1, 2)
                dialog.setLayout(layout)

                def on_submit():
                    submit_compensations = {}
                    for submit_file in selected_files:
                        pitch_er_value = pitch_er_inputs[submit_file].text()
                        roll_er_value = roll_er_inputs[submit_file].text()
                        yaw_er_value = yaw_er_inputs[submit_file].text()
                        submit_compensations[submit_file] = {
                            "pitch_er": float(pitch_er_value) if pitch_er_value else 0,
                            "roll_er": float(roll_er_value) if roll_er_value else 0,
                            "yaw_er": float(yaw_er_value) if yaw_er_value else 0,
                        }
                    return submit_compensations

                    # 定义清除按钮的槽函数

                def on_clear():
                    for clear_file in selected_files:
                        pitch_er_inputs[clear_file].clear()  # 清空 pitch 输入框
                        roll_er_inputs[clear_file].clear()  # 清空 roll 输入框
                        yaw_er_inputs[clear_file].clear()  # 清空 yaw 输入框

                submit_btn.clicked.connect(lambda: dialog.accept())
                clear_btn.clicked.connect(on_clear)
                button_result = dialog.exec()

                # 点击提交按钮
                if button_result == QDialog.Accepted:
                    compensations = on_submit()  # 只有点击“确定”时才获取补偿数据
                    # 重新获取姿态补偿值
                    pitch_er_dict = {
                        file: compensations.get(file, {}).get("pitch_er", 0)
                        for file in selected_files
                    }
                    roll_er_dict = {
                        file: compensations.get(file, {}).get("roll_er", 0)
                        for file in selected_files
                    }
                    yaw_er_dict = {
                        file: compensations.get(file, {}).get("yaw_er", 0)
                        for file in selected_files
                    }

                    # 更新配置中的补偿数据
                    self.config.update(
                        {
                            "pitch_er": pitch_er_dict,
                            "roll_er": roll_er_dict,
                            "yaw_er": yaw_er_dict,
                        }
                    )
                else:
                    return

            def open_distance_compensation_config_page():
                """
                打开距离补偿配置页面
                @return:
                """
                # 获取选择的测试文件
                selected_files = [
                    item.data(Qt.UserRole)
                    for item in filelist.findItems("", Qt.MatchContains)
                    if item.checkState() == Qt.CheckState.Checked
                    and item.icon().isNull()
                ]
                if not selected_files:
                    QMessageBox.warning(
                        wig,
                        "提示",
                        "请先勾选右侧列表内的测试文件之后再进行距离补偿配置！",
                        QMessageBox.StandardButton.Ok,
                    )
                    return

                dialog = QDialog()
                dialog.setWindowTitle("距离误差补偿配置")
                layout = QGridLayout()

                # 从 self.config 中获取补偿数据
                horizontal_dist_inputs = {
                    file: self.config.get("horizontal_dist", {}).get(file, 0)
                    for file in selected_files
                }
                vertical_dist_inputs = {
                    file: self.config.get("vertical_dist", {}).get(file, 0)
                    for file in selected_files
                }

                # 遍历测试文件列表内的文件
                row = 0
                for file in selected_files:
                    # 提取文件名而不展示路径
                    filename = os.path.basename(file)
                    # 显示文件名在单独一行
                    layout.addWidget(
                        QLabel(f"【{filename}】"), row, 0, 1, 4
                    )  # 文件名占据整行
                    # 下一行
                    row += 1
                    # 在下一行显示水平距离和高程补偿，并放在同一行
                    layout.addWidget(QLabel("水平误差补偿 (m):"), row, 0)
                    horizontal_input = QLineEdit()
                    horizontal_input.setText(
                        str(int(horizontal_dist_inputs[file]))
                        if isinstance(horizontal_dist_inputs[file], (float, int))
                        and horizontal_dist_inputs[file]
                        == int(horizontal_dist_inputs[file])
                        else str(horizontal_dist_inputs[file])
                    )
                    layout.addWidget(horizontal_input, row, 1)
                    horizontal_dist_inputs[file] = horizontal_input

                    layout.addWidget(QLabel("高程误差补偿 (m):"), row, 2)
                    vertical_input = QLineEdit()
                    vertical_input.setText(
                        str(int(vertical_dist_inputs[file]))
                        if isinstance(vertical_dist_inputs[file], (float, int))
                        and vertical_dist_inputs[file]
                        == int(vertical_dist_inputs[file])
                        else str(vertical_dist_inputs[file])
                    )
                    layout.addWidget(vertical_input, row, 3)
                    vertical_dist_inputs[file] = vertical_input
                    row += 1  # 下一行

                submit_btn = QPushButton("提交")
                clear_btn = QPushButton("清除")
                # 添加提交按钮，放在最后一行,居中展示
                layout.addWidget(submit_btn, row + 1, 0, 1, 2)
                # 添加清除按钮，放在最后一行,居中展示
                layout.addWidget(clear_btn, row + 1, 2, 1, 2)
                dialog.setLayout(layout)

                def on_submit():
                    submit_compensations = {}
                    for submit_file in selected_files:
                        horizontal_dist_value = horizontal_dist_inputs[
                            submit_file
                        ].text()
                        vertical_dist_value = vertical_dist_inputs[submit_file].text()
                        submit_compensations[submit_file] = {
                            "horizontal_dist": (
                                float(horizontal_dist_value)
                                if horizontal_dist_value
                                else 0
                            ),
                            "vertical_dist": (
                                float(vertical_dist_value) if vertical_dist_value else 0
                            ),
                        }
                    return submit_compensations

                def on_clear():
                    for clear_file in selected_files:
                        horizontal_dist_inputs[clear_file].clear()  # 清空水平距离输入框
                        vertical_dist_inputs[clear_file].clear()  # 清空高程补偿输入框

                submit_btn.clicked.connect(lambda: dialog.accept())
                clear_btn.clicked.connect(on_clear)
                button_result = dialog.exec()

                # 点击提交按钮
                if button_result == QDialog.Accepted:
                    compensations = on_submit()  # 只有点击"确定"时才获取补偿数据
                    # 重新获取距离补偿值
                    horizontal_dist_dict = {
                        file: compensations.get(file, {}).get("horizontal_dist", 0)
                        for file in selected_files
                    }
                    vertical_dist_dict = {
                        file: compensations.get(file, {}).get("vertical_dist", 0)
                        for file in selected_files
                    }

                    # 更新配置中的补偿数据
                    self.config.update(
                        {
                            "horizontal_dist": horizontal_dist_dict,
                            "vertical_dist": vertical_dist_dict,
                        }
                    )
                else:
                    return

            def canal_task():
                if self.is_processing:
                    if hasattr(wig, "task_thread") and wig.task_thread.isRunning():
                        # 创建和显示任务取消中的弹窗
                        self.cancel_dialog = QMessageBox(wig)
                        self.cancel_dialog.setWindowTitle("任务取消中")
                        self.cancel_dialog.setText(
                            "任务取消中，正在终止进程，请稍等几秒钟..."
                        )
                        self.cancel_dialog.setStandardButtons(
                            QMessageBox.StandardButton.Ok
                        )
                        self.cancel_dialog.button(
                            QMessageBox.StandardButton.Ok
                        ).setEnabled(False)
                        self.cancel_dialog.show()

                        # 强制刷新界面以确保弹窗正确显示内容
                        QApplication.processEvents()

                        # 调用取消方法
                        wig.task.cancel()

                        def on_worker_canaled():
                            # 更新状态为“取消”
                            model.setItem(self.row_position, 5, QStandardItem("取消"))

                            # 关闭弹窗
                            if self.cancel_dialog.isVisible():
                                self.cancel_dialog.close()

                            # 提示用户任务已取消
                            QMessageBox.information(
                                wig, "提示", "任务已取消！", QMessageBox.Ok
                            )
                            self.is_processing = False

                        wig.task.canceled.connect(on_worker_canaled)

                else:
                    QMessageBox.information(
                        wig, "提示", "没有开始的任务，无法取消！", QMessageBox.Ok
                    )
                    return

            compensation_btn.clicked.connect(open_compensation_config_page)
            distance_compensation_btn.clicked.connect(
                open_distance_compensation_config_page
            )
            cancel_btn.clicked.connect(canal_task)
            accept_btn.clicked.connect(execute2excel)

    def delete_current_device_status(self):
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if (
                    self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None
                    and self.deviceQGridLayout.itemAtPosition(
                        rowi, coli
                    ).wid.__class__.__name__
                    != "AddDeviceFrame"
                ):
                    device = self.deviceQGridLayout.itemAtPosition(rowi, coli).widget()
                    if (
                        device.checkBox.checkState() == Qt.CheckState.Checked
                        and device.islive
                    ):
                        QMessageBox.information(
                            self, "请先停止采集设备", "无法删除", QMessageBox.Ok
                        )
                        return False
        return True

    def delete_current_device_method(self):
        removes = []
        if not self.delete_current_device_status():
            return
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "AddDeviceFrame"
                    ):
                        removes.append((rowi, coli))
                        continue

                    device = self.deviceQGridLayout.itemAtPosition(rowi, coli).widget()
                    if device.checkBox.checkState() == Qt.CheckState.Checked:
                        device = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        self.deviceQGridLayout.removeWidget(device)
                        if device.islive:
                            device.datasheet["task"] = False
                            device.modify_device()
                        device.setParent(None)
                        del device
                    else:
                        removes.append((rowi, coli))

        for x, (rowi, coli) in enumerate(removes):
            _rowi, _coli = x // 4, x % 4
            if self.deviceQGridLayout.itemAtPosition(rowi, coli) is None:
                continue
            device = self.deviceQGridLayout.itemAtPosition(rowi, coli).widget()
            self.deviceQGridLayout.removeWidget(device)
            self.deviceQGridLayout.addWidget(device, _rowi, _coli)
            try:
                device.checkBox.setText(f"设备{x + 1}")
            except AttributeError:
                pass

        # 删除设备后保存配置
        self.save_config()

    def delete_all_devices(self):
        if not self.check_device_status(devids=range(self.deviceQGridLayout.count())):
            return
        configfile = None
        if hasattr(self.pageModel_1, "configfile"):
            configfile = getattr(self.pageModel_1, "configfile")
        self.close_project(clear=False)
        if configfile:
            setattr(self.pageModel_1, "configfile", configfile)
            # 清空并保存配置文件
            with open(configfile, "w", encoding="utf-8") as f:
                yaml.dump([], f, allow_unicode=True, encoding="utf-8")

    def check_device_status(self, devids=None, removes=None):

        for did in chain(devids or [], (i * 4 + j for i, j in (removes or []))):
            print("did", did)
            x = self.deviceQGridLayout.itemAt(did)
            if x is not None and x.widget().__class__.__name__ == "DevicePannel_Form":

                device = x.widget()
                print(device)
                if device.islive:
                    QMessageBox.information(
                        self, "请先停止采集设备", "采集任务已停止", QMessageBox.Ok
                    )
                    return False
        return True

    def start_task(self):
        """
        创建一个后台进程用于执行任务
        :return:
        """
        print("开始执行任务...")
        icon3 = QIcon()
        icon3.addFile(":/icon/icon/stop-circle-1.svg", QSize(), QIcon.Normal, QIcon.On)

        # 检查是否有配置文件
        if not hasattr(self.pageModel_1, "configfile"):
            QMessageBox.warning(self, "警告", "请选择项目或保存为项目", QMessageBox.Ok)
            return
        while not self.pageModel_1.task_queue.empty():
            try:
                self.pageModel_1.task_queue.get()
            except Exception as e:
                ...

        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "DevicePannel_Form"
                    ):
                        wig_ = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        file_path = getattr(self.pageModel_1, "configfile")
                        if not wig_.islive:
                            wig_.file_path = file_path
                            _c = wig_.get_config()
                            _c["path"], _ = os.path.split(file_path)
                            _id = "wig_device_%s_%d_%d" % (uuid.uuid4().hex, rowi, coli)
                            _c["id"] = _id
                            localdate = datetime.date.today().strftime("%Y%m%d")
                            _c["localdate"] = localdate
                            wig_.update_config(_c)
                            wig_.datasheet["task"] = True
                            wig_.modify_device()
                            self.pageModel_1.run_number += 1

    def update_service_device(self, config):
        """
        更新完配置后进行生效
        :param config:
        :return:
        """
        if hasattr(self.pageModel_1, "task_queue"):
            self.pageModel_1.task_queue.put(config)

    def stop_task(self):
        """
        停止任务前检查是否有运行中的任务
        """
        # 检查是否有运行中的任务
        has_running_task = False
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "DevicePannel_Form"
                    ):
                        device = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        if device.islive:
                            has_running_task = True
                            break

        if not has_running_task:
            QMessageBox.warning(self, "警告", "没有正在运行的任务！")
            return

        # 执行停止任务操作
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "DevicePannel_Form"
                    ):
                        device = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        if device.islive:
                            device.modify_device()

    def limit_devices_grid(self):
        # 设置每个设备显示的区域大小
        rownum = self.tab_33i.layout().rowCount()
        colnum = self.tab_33i.layout().columnCount()
        h = self.tab_33.size().height() // 3
        w = self.tab_33.size().width() // 4.5
        for rowi in range(rownum if rownum > 3 else 3):
            self.deviceQGridLayout.setRowStretch(rowi, 1)
            self.tab_33i.layout().setRowMinimumHeight(rowi, h)
        for coli in range(colnum if colnum > 4 else 4):
            self.tab_33i.layout().setColumnMinimumWidth(coli, w)
            # self.tab_33i.layout()
            self.deviceQGridLayout.setColumnStretch(coli, 1)

    def changeEvent(self, event):
        # 当窗口发生变化时判断
        if event.type() == QEvent.ActivationChange:
            ...
            # print(event,event.type())
            self.limit_devices_grid()
        super().changeEvent(event)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Resize:
            # 窗口初始化完成的事件处理
            self.limit_devices_grid()
            # print(self.size(),self.tab_33.size(),self.tab_33i.size())
            # print("eve1", event.type())
        return super().eventFilter(obj, event)

    @Slot()
    def create_devices(self):
        if not hasattr(self.pageModel_1, "configfile"):
            self.create_project()
            if not hasattr(self.pageModel_1, "configfile"):
                QMessageBox.information(
                    None, "项目", "请先选择一个项目或者创建一个项目"
                )
                return
        wind = DeviceConfigWidgets(self)
        wind.show()
        wind.feedback_button.accepted.connect(wind.on_accepted)
        wind.feedback_button.rejected.connect(wind.reject)
        wind.current_page_config.connect(self.create_device_panel)

    def lookup_devices_status(self):
        """
        循环已添加涉笔并进行状态的更新
        :return:
        """
        if (
            hasattr(self.pageModel_1, "task_handle")
            and self.pageModel_1.task_handle.is_alive()
        ):
            if hasattr(self.pageModel_1, "task_reverse_queue"):
                try:
                    for rowi in range(self.deviceQGridLayout.rowCount()):
                        for coli in range(self.deviceQGridLayout.columnCount()):
                            if (
                                self.deviceQGridLayout.itemAtPosition(rowi, coli)
                                is not None
                            ):
                                if (
                                    self.deviceQGridLayout.itemAtPosition(
                                        rowi, coli
                                    ).wid.__class__.__name__
                                    == "AddDeviceFrame"
                                ):
                                    continue
                                device = self.deviceQGridLayout.itemAtPosition(
                                    rowi, coli
                                ).wid
                                if not device.islive:
                                    rd = device.setStates()
                                    if hasattr(self, "early_queue"):
                                        self.early_queue.put(rd)
                                    continue
                                rd = device.setStates(
                                    QColor(13, 248, 21)
                                    if int(time.time()) % 2 == 0
                                    else "green"
                                )
                                # print(hasattr(self, 'early_queue'),rd)
                                if hasattr(self, "early_queue"):
                                    self.early_queue.put(rd)
                                device.set_display_content()
                except queue.Empty as e:
                    logging.warning(e)
        else:
            for rowi in range(self.deviceQGridLayout.rowCount()):
                for coli in range(self.deviceQGridLayout.columnCount()):
                    if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                        if (
                            self.deviceQGridLayout.itemAtPosition(
                                rowi, coli
                            ).wid.__class__.__name__
                            == "AddDeviceFrame"
                        ):
                            continue
                        device = self.deviceQGridLayout.itemAtPosition(rowi, coli).wid
                        # print(rowi, coli, device)
                        # 更新状态灯
                        rd = device.setStates()
                        if hasattr(self, "early_queue"):
                            self.early_queue.put(rd)
                        # 更新显示的内容
                        device.set_display_content()
                        # 读取设备的内容判断是否有需要播报的信息

        # print(self.pageModel_1.task_handle.is_alive())

    def save_config(self, *args, **kwargs):
        config = []
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "DevicePannel_Form"
                    ):
                        wig_ = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        config.append(wig_.get_config())

        if not hasattr(self.pageModel_1, "configfile"):
            dialog = QFileDialog()
            dialog.setFileMode(QFileDialog.Directory)
            directory = dialog.getExistingDirectory(self.pageModel_1, "选择目录")
            setattr(
                self.pageModel_1, "configfile", os.path.join(directory, "config.yml")
            )

        try:
            # 使用UTF-8编码写入文件
            with open(
                getattr(self.pageModel_1, "configfile"), "w", encoding="utf-8"
            ) as f:
                yaml.dump(config, f, allow_unicode=True, encoding="utf-8")
            logging.debug("配置已保存")

        except Exception as e:
            logging.error(f"保存配置时出错: {str(e)}")
            QMessageBox.warning(self, "错误", f"保存配置文件失败: {str(e)}")

    def save_as_config(self):
        config = []
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "DevicePannel_Form"
                    ):
                        wig_ = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        config.append(wig_.get_config())

        dialog = QFileDialog()
        dialog.setFileMode(QFileDialog.Directory)
        directory = dialog.getExistingDirectory(self.pageModel_1, "选择目录")

        try:
            file_path = os.path.join(directory, "config.yml")
            setattr(self.pageModel_1, "configfile", file_path)

            # 使用UTF-8编码保存
            with open(file_path, "w", encoding="utf-8") as f:
                yaml.dump(config, f, allow_unicode=True, encoding="utf-8")

        except Exception as e:
            logging.error(f"保存配置文件失败: {str(e)}")
            QMessageBox.warning(self, "错误", f"保存配置文件失败: {str(e)}")

    def load_config(self):
        if (
            self.deviceQGridLayout.itemAtPosition(0, 0).wid.__class__.__name__
            != "AddDeviceFrame"
        ):
            warning_box = QMessageBox()
            warning_box.setIcon(QMessageBox.Warning)
            warning_box.setWindowTitle("警告")
            warning_box.setText("工作区已存在项目，是否打开新的项目？")
            warning_box.setStandardButtons(QMessageBox.Close | QMessageBox.Discard)
            warning_box.setButtonText(QMessageBox.Close, "放弃")
            warning_box.setButtonText(QMessageBox.Discard, "继续")

            choice = warning_box.exec()
            if choice == QMessageBox.Close:
                return

        self.close_project()
        file_dialog = QFileDialog()
        file_path, _ = file_dialog.getOpenFileName(self, "选择文件")

        # 检查文件是否存在
        if not file_path:  # 用户取消选择
            return

        if not os.path.exists(file_path):
            QMessageBox.warning(self, "错误", f"文件 {file_path} 不存在!")
            return

        # 设置标志表明是打开已有项目
        self._is_opening_project = True
        self.set_project_config(file_path)

    def validate_config_file(self, file_path):
        """验证配置文件的有效性"""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)

            # 配置文件为空时返回空列表
            if not data:
                return []

            # 基础必需参数(两种模式都需要的)
            base_required_fields = [
                "connect_method",
                "device_name",
                "device_serial",
                "baudrate",
                "id",
                "path",
            ]

            # 网络模式需要的额外参数
            network_required_fields = [
                "server_name",
                "username",
                "server",
                "server_port",
                "mountpoint",
                "password",
                "gga_source",
            ]

            # 检查每个设备配置
            for index, config in enumerate(data):
                # 首先检查是否有连接方式参数
                if "connect_method" not in config:
                    raise ValueError(f"设备 {index + 1} 缺少连接方式参数")

                # 检查基础参数
                missing_base_fields = [
                    field for field in base_required_fields if not config.get(field)
                ]
                if missing_base_fields:
                    raise ValueError(
                        f"设备 {index + 1} 缺少基础参数: {', '.join(missing_base_fields)}"
                    )

                # 根据连接方式检查额外参数
                if config["connect_method"] == "网络":
                    missing_network_fields = [
                        field
                        for field in network_required_fields
                        if not config.get(field)
                    ]
                    if missing_network_fields:
                        raise ValueError(
                            f"设备 {index + 1} 缺少网络模式所需参数: {', '.join(missing_network_fields)}"
                        )

                elif config["connect_method"] == "串口":
                    # 串口模式可能需要的特定参数检查
                    pass  # 如果串口模式有特殊参数要求可以在这里添加
                else:
                    raise ValueError(
                        f"设备 {index + 1} 的连接方式无效: {config['connect_method']}"
                    )

            return data

        except Exception as e:
            raise ValueError(f"配置文件验证失败: {str(e)}")

    def set_project_config(self, file_or_path):
        """设置项目配置"""
        if file_or_path == "":
            return

        # 检查是否有正在运行的采集任务
        has_running_task = False
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "DevicePannel_Form"
                    ):
                        device = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        if device.islive:
                            has_running_task = True
                            break

        if has_running_task:
            # 如果有运行中的任务,提示用户
            reply = QMessageBox.question(
                self,
                "警告",
                "当前有正在运行的采集任务,是否停止当前任务并打开新项目?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )

            if reply == QMessageBox.Yes:
                # 用户确认,停止当前任务
                self.stop_task()
            else:
                # 用户取消,不执行后续操作
                return

        # 关闭当前项目
        self.close_project()

        if os.path.isdir(file_or_path):
            file_or_path = os.path.join(file_or_path, "config.yml")

        try:
            # 如果是打开已有项目,需要验证配置文件
            if hasattr(self, "_is_opening_project") and self._is_opening_project:
                data = self.validate_config_file(file_or_path)
            else:
                with open(file_or_path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f)

            # 更新路径和配置
            self.current_open_path = file_or_path
            self.update_current_path_label()

            setattr(self.pageModel_1, "configfile", file_or_path)
            self.add_project_history(path=file_or_path)

            # 创建设备面板
            if data:
                for config in data:
                    self.create_device_panel(config)

        except ValueError as e:
            error_msg = f"加载配置文件失败: {str(e)}"
            logging.error(error_msg)
            QMessageBox.warning(self, "错误", error_msg)
            return
        except Exception as e:
            error_msg = f"加载配置文件失败: {str(e)}"
            logging.error(error_msg)
            QMessageBox.warning(self, "错误", error_msg)
            return
        finally:
            # 重置标志
            if hasattr(self, "_is_opening_project"):
                delattr(self, "_is_opening_project")

    def create_project(self):
        dia = CreateProjectDialog(self)
        dia.mpath.connect(self.set_project_config)
        dia.show()
        dia.exec()
        dia.mpath.disconnect(self.set_project_config)
        del dia

    def create_device_panel(self, config):
        """
        创建一个设备的看板
        :param config:
        :return:
        """
        logging.debug(config)
        self.limit_devices_grid()
        places = None
        find_ok = False
        # 限制每行最多5个设备
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(5):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "AddDeviceFrame"
                    ):
                        # 当达到3个设备时换行
                        if coli == 3:
                            xcoli = 0  # 重置为第一列
                            xrowi = rowi + 1  # 移到下一行
                        else:
                            xcoli = coli + 1  # 移到下一列
                            xrowi = rowi

                        places = (rowi, coli, xrowi, xcoli)
                        find_ok = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        break
            if find_ok:
                break
        # print(find_ok)
        self.deviceQGridLayout.removeWidget(find_ok)
        self.deviceQGridLayout.addWidget(find_ok, places[2], places[3])
        # devicepannel = QWidget()
        devicepannel = DevicePannel_Form(self)
        # devicepannel_ui = DevicePannel_Form()
        devicepannel.setupUi(devicepannel)
        # 设备名称
        tname = f"设备{places[2] * 4 + places[3]}"
        devicepannel.checkBox.setText(tname)
        # 串口信息
        devicepannel.label_6.setText(
            config.get("device_serial", "error") + "/" + str(config.get("baudrate"))
        )
        # devicepannel.comboBox.setText()
        devicepannel.label_10.setText(config.get("username"))
        devicepannel.label_11.setText("挂载点:" + config.get("mountpoint"))
        _id = "wig_device_%s_%d_%d" % (uuid.uuid4().hex, places[0], places[1])
        localdate = datetime.date.today().strftime("%Y%m%d")
        config["localdate"] = localdate
        file_path = getattr(self.pageModel_1, "configfile")
        config["id"] = _id
        config["path"], _ = os.path.split(file_path)
        devicepannel.update_config(config)
        devicepannel.checkBox.setText(tname)
        devicepannel.setObjectName(_id)
        devicepannel.setStyleSheet("#%s { border: 2px solid black; }" % _id)
        devicepannel.setStyleSheet(
            """QLCDNumber {
                                    background-color: #E5E7E9;
                                    border: 1px solid #969696;
                                    color: #2E4053;
                                    border-radius: 2px;
                                    }"""
        )

        # 任务相关的配置
        devicepannel.update_config(config)
        self.deviceQGridLayout.addWidget(devicepannel, places[0], places[1])
        devicepannel.run_state.connect(self.update_service_device)
        file_path = getattr(self.pageModel_1, "configfile")
        devicepannel.file_path = file_path
        _c = devicepannel.get_config()
        _c["path"], _ = os.path.split(file_path)
        self.save_config()

    def update_device_panel(self, _c): ...

    def close_project(self, clear=True):
        logging.info(f"开始关闭项目,clear={clear}")
        # 1. 先停止所有运行中的设备
        has_running_devices = False
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "DevicePannel_Form"
                    ):
                        device = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        if device.islive:
                            has_running_devices = True
                            device.modify_device()
                            device.datasheet["task"] = False

        # 2. 如果有运行中的设备,提示用户
        if has_running_devices:
            reply = QMessageBox.question(
                self,
                "警告",
                "有正在运行的设备,是否确认关闭?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply == QMessageBox.No:
                return

        # 3. 清理设备面板
        for rowi in range(self.deviceQGridLayout.rowCount()):
            for coli in range(self.deviceQGridLayout.columnCount()):
                if self.deviceQGridLayout.itemAtPosition(rowi, coli) is not None:
                    if (
                        self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).wid.__class__.__name__
                        == "AddDeviceFrame"
                    ):
                        # 保留并移动添加设备按钮到初始位置
                        find_ok = self.deviceQGridLayout.itemAtPosition(
                            rowi, coli
                        ).widget()
                        self.deviceQGridLayout.removeWidget(find_ok)
                        self.deviceQGridLayout.addWidget(find_ok, 0, 0)
                    else:
                        # 删除设备面板
                        d = self.deviceQGridLayout.itemAtPosition(rowi, coli).widget()
                        self.deviceQGridLayout.removeWidget(d)
                        d.setParent(None)
                        del d

        # 4. 清理配置和路径
        if clear:
            print("开始清理路径......")
            if hasattr(self.pageModel_1, "configfile"):
                delattr(self.pageModel_1, "configfile")
            self.current_open_path = None
            self.update_current_path_label()

    def release_message_widget(self, _id):
        widget = self.pageModel_1.msgboxs.pop(_id)["widget"]
        widget.close()
        widget.destroy()

    def show_message(self, msg):
        try:
            msgboxs = getattr(self.pageModel_1, "msgboxs")
            # print('msgboxs',self.pageModel_1.msgboxs,msg)
            if self.pageModel_1.msgboxs.get(msg.get("_id")) is None:
                messagebox = QDialog()

                messagebox.setWindowTitle("警告")
                self.pageModel_1.msgboxs[msg.get("_id")] = {"widget": messagebox}
                messagebox.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
                messagebox.vlayout = QVBoxLayout()
                messagebox.setLayout(messagebox.vlayout)
                messagebox.edit = QTextEdit(messagebox)
                button = QPushButton("清空")
                button.clicked.connect(
                    lambda: self.pageModel_1.msgboxs[msg.get("_id")][
                        "widget"
                    ].edit.clear()
                )
                messagebox.vlayout.addWidget(messagebox.edit)
                messagebox.vlayout.addWidget(button)
                self.pageModel_1.msgboxs[msg.get("_id")][msg.get("msg")] = time.time()
                messagebox.edit.append(
                    f"<div>{datetime.datetime.now()}->{msg.get('msg')}</div>"
                )
                messagebox.edit.document().setMaximumBlockCount(30)
                # 点击×时显式销毁组件
                messagebox.rejected.connect(
                    lambda: self.release_message_widget(msg.get("_id"))
                )
                # messagebox.vlayout.addWidget(QLabel(msg.get("msg")))
                messagebox.show()

                # QMessageBox.warning(None, "警告", msg.get("msg"), QMessageBox.Ok)
                # QMessageBox.warning(None, "警告", msg.get("msg"), QMessageBox.Ok)
            else:
                if (
                    self.pageModel_1.msgboxs[msg.get("_id")].get(msg.get("msg"))
                    and time.time()
                    - self.pageModel_1.msgboxs[msg.get("_id")].get(msg.get("msg"))
                    < 5
                ):
                    return
                self.pageModel_1.msgboxs[msg.get("_id")][msg.get("msg")] = time.time()
                self.pageModel_1.msgboxs.get(msg.get("_id"))["widget"].edit.append(
                    f"<div>{datetime.datetime.now()}->{msg.get('msg')}</div>"
                )
        except Exception as e:
            logging.error(e)
            # exit(0)

    def close_tab(self, index):
        # print("close",index,self.tabWidgetModels.widget(index))

        o = self.tabWidgetModels.widget(index)
        if o.objectName() == "projectPage":
            """
            这个是默认的项目界面，不允许关闭
            """
            QMessageBox.warning(None, "项目界面", "不允许关闭")
            return
        self.tabWidgetModels.removeTab(index)
        del o

    def tabwidgets_func(self):
        self.tabWidgetModels.tabCloseRequested.connect(self.close_tab)

    # def closeEvent(self, event):
    #     logging.debug("close")
    #     self.pageModel_1.task_handle.terminate()
    #     self.pageModel_1.syncT.terminate()
    #     super(QMainWindow, self).closeEvent(event)

    def closeEvent(self, event):
        """
        关闭程序时的处理逻辑
        """
        try:
            # 保存配置信息
            if hasattr(self.pageModel_1, "configfile"):
                self.save_config()
                logging.debug("配置已保存")

            # 终止后台进程
            if hasattr(self.pageModel_1, "task_handle"):
                self.pageModel_1.task_handle.terminate()
                logging.debug("已终止任务进程")

            if hasattr(self.pageModel_1, "syncT"):
                self.pageModel_1.syncT.terminate()
                logging.debug("已终止同步进程")

            # 调用父类关闭事件
            super(QMainWindow, self).closeEvent(event)

        except Exception as e:
            logging.error(f"关闭程序时出错: {str(e)}")
            # 出错时仍然关闭程序
            super(QMainWindow, self).closeEvent(event)

    def update_current_path_label(self):
        """
        更新当前项目路径标签
        """
        if self.current_open_path:
            # 直接显示完整路径
            self.current_path_label.setText(f"当前项目路径: {self.current_open_path}")
            print(f"当前打开的路径为: {self.current_path_label.text()}")
        else:
            self.current_path_label.setText("当前项目路径: 无")
            print("当前打开的路径为: 无")

            # 调整标签宽度以避免遮盖
        self.current_path_label.setFixedWidth(500)  # 增加宽度以适应更长的路径
        self.current_path_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)


class SYncDevices(QThread):
    show_message = Signal(dict)

    def __init__(self, obj, task_reverse_queue):
        super().__init__()
        self.obj = obj
        self.task_reverse_queue = task_reverse_queue

    def run(self):
        print("process ", current_process().name, current_process().pid)
        self.setObjectName("sixentsSyncT")
        while True:
            try:

                msg = self.task_reverse_queue.get(block=False)
                # print(msg)
                ii = msg.get("_id", "")
                # print('recv',msg)
                device = None
                if msg.get("msg"):
                    # print("唤起提醒窗口")
                    self.show_message.emit(msg)
                try:
                    if len(ii) > 0:
                        # _, _row, _col = ii.rsplit('_', 2)
                        # device = self.obj.itemAtPosition(int(_row), int(_col)).wid
                        for rowi in range(self.obj.rowCount()):
                            for coli in range(self.obj.columnCount()):
                                if self.obj.itemAtPosition(rowi, coli) is not None:
                                    device_ = self.obj.itemAtPosition(rowi, coli).wid
                                    # print(device_, getattr(device_, '_config',{}))
                                    nwt = getattr(device_, "_config", {})
                                    if nwt.get("id", "") == ii:
                                        device = device_
                                        break

                        if device is None:
                            continue
                        # print(msg)
                        if msg.get("run") == False:
                            device.datasheet["comStatus"] = False
                            device.datasheet["netStatus"] = False
                            device.self_state.emit(False)
                        else:
                            device.self_state.emit(True)
                            device.datasheet["comStatus"] = msg.get("device")
                            device.datasheet["netStatus"] = msg.get("service")
                            device.datasheet.update(msg)
                except AttributeError as e:
                    logging.error(e)
            except queue.Empty as e:
                ...
            except RemoteError as e:
                logging.error(e)
                return


class LoginWindow(QDialog):
    """
    登录窗口
    """

    def __init__(self):
        super().__init__()
        # 设置窗口标题和图标
        self.setWindowTitle("GNSS定位数据采集及分析软件 v1.0.0")
        self.setWindowIcon(QIcon(":/icon/icon/sixents.ico"))
        self.resize(800, 600)

        # 创建主布局
        main_layout = QVBoxLayout()
        main_layout.setSpacing(20)

        # 创建表单布局
        form_layout = QVBoxLayout()
        form_layout.setSpacing(20)  # 调整输入框之间的间距
        form_layout.setContentsMargins(250, 50, 250, 50)  # 调整左右边距使表单居中

        # 创建水平布局来容纳图标和文字
        title_layout = QHBoxLayout()
        title_layout.setAlignment(Qt.AlignCenter)

        # 创建图标标签
        icon_label = QLabel()
        icon_pixmap = QPixmap(":/icon/icon/sixents.ico")  # 使用你的图标路径
        icon_pixmap = icon_pixmap.scaled(
            32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        icon_label.setPixmap(icon_pixmap)
        icon_label.setFixedSize(32, 32)

        # 标题文字
        title_label = QLabel("GNSS定位数据采集及分析软件")
        title_label.setFont(QFont("Microsoft YaHei", 25, QFont.Bold))
        title_label.setStyleSheet("color: #333333;")

        # 将图标和文字添加到水平布局
        title_layout.addWidget(icon_label)
        title_layout.addWidget(title_label)
        title_layout.setSpacing(10)  # 设置图标和文字之间的间距

        # 用户名输入框
        self.username = QLineEdit()
        self.username.setPlaceholderText("用户名")
        self.username.setMinimumHeight(45)
        self.username.setFixedWidth(250)  # 设置固定宽度
        self.username.setStyleSheet(
            """
            QLineEdit {
                border: 1px solid #ddd;
                border-radius: 5px;
                padding: 5px 15px;
                font-size: 14px;
            }
            QLineEdit:focus {
                border: 1px solid #0078d4;
            }
        """
        )

        # 密码输入框
        self.password = QLineEdit()
        self.password.setPlaceholderText("密码")
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setMinimumHeight(45)
        self.password.setFixedWidth(250)  # 设置固定宽度
        self.password.setStyleSheet(self.username.styleSheet())

        # 登录按钮
        login_btn = QPushButton("登 录")
        login_btn.setMinimumHeight(45)
        login_btn.setFixedWidth(250)  # 设置固定宽度
        login_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #666666;  /* 修改为灰色 */
                color: white;
                border: none;
                border-radius: 5px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #777777;  /* 悬停时稍微亮一点的灰色 */
            }
            QPushButton:pressed {
                background-color: #555555;  /* 按下时稍微暗一点的灰色 */
            }
        """
        )
        login_btn.clicked.connect(self.check_login)

        # 将所有组件添加到表单布局
        form_layout.addLayout(title_layout)  # 添加包含图标和文字的水平布局
        form_layout.addSpacing(30)
        form_layout.addWidget(
            self.username, alignment=Qt.AlignHCenter
        )  # 水平居中输入框
        form_layout.addWidget(
            self.password, alignment=Qt.AlignHCenter
        )  # 水平居中密码框
        form_layout.addSpacing(30)
        form_layout.addWidget(login_btn, alignment=Qt.AlignHCenter)  # 水平居中按钮

        # 添加弹性空间
        form_layout.addStretch()

        # 设置主布局
        main_layout.addLayout(form_layout)
        self.setLayout(main_layout)

        # 设置窗口样式
        self.setStyleSheet(
            """
            QDialog {
                background-color: #f5f5f5;
            }
        """
        )

    def check_login(self):
        username = self.username.text().strip()
        password = self.password.text().strip()

        if not username:
            QMessageBox.warning(self, "提示", "请输入用户名！")
            self.username.setFocus()
            return

        if not password:
            QMessageBox.warning(self, "提示", "请输入密码！")
            self.password.setFocus()
            return

        if username == "admin" and password == "ceshi123":
            self.accept()
        else:
            QMessageBox.warning(self, "错误", "账号或密码错误！")
            self.password.clear()
            self.password.setFocus()
