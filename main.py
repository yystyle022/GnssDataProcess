import os
import sys
from PySide6.QtGui import QIcon
from multiprocessing import freeze_support
from core.current_background import SharedVar
from gui_components.deviceWidget import test_main
from gui_mainwindow.LogicMainWindow import LogicMainWindow
from gui_plan.LogicWidgetFraction import LogicWidgetFraction
from PySide6.QtWidgets import QApplication, QWidget, QSystemTrayIcon


if __name__ == "__main__":
    freeze_support()
    top_path = os.path.dirname(os.path.abspath(__file__))
    # 初始化化子进程及信息que
    SharedVar.init()
    app = QApplication(sys.argv)
    win = LogicMainWindow()
    tray_icon = QSystemTrayIcon()
    icon = QIcon(":/icon/icon/sixents.ico")
    tray_icon.setIcon(icon)
    app.setWindowIcon(icon)
    win.setWindowIcon(icon)
    win.show()
    # win.open_ask()
    sys.exit(app.exec())
