import os
import sys
from PySide6.QtGui import QIcon
from multiprocessing import freeze_support
from core.current_background import SharedVar
from gui_components.deviceWidget import test_main
from gui_mainwindow.LogicMainWindow import LogicMainWindow
from gui_plan.LogicWidgetFraction import LogicWidgetFraction
from PySide6.QtWidgets import QApplication, QWidget, QSystemTrayIcon
from core.auth_checker import AuthChecker


def main():
    """主程序入口函数"""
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


if __name__ == "__main__":
    # 在程序启动前进行授权验证
    if not AuthChecker.check_authorization():
        print("授权验证失败，该设备不在授权列表中！")
        # 创建临时应用程序实例用于显示对话框
        temp_app = QApplication(sys.argv)
        AuthChecker.show_auth_dialog()
        sys.exit(1)

    # 授权验证通过，启动主程序
    print("授权验证通过，启动软件...")
    main()
