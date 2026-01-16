import platform
import subprocess
import uuid
import sys
from PySide6.QtWidgets import QMessageBox, QApplication
from PySide6.QtCore import Qt


class AuthChecker:
    """电脑唯一码授权验证类"""

    # 在这里写死授权的电脑UUID列表
    AUTHORIZED_CODES = [
        "20230309-6449-7D18-8EFE-64497D188F02",  # 杨阳
        "E0D201A9-7A6F-11EC-810F-E4A8DFACFD04",  # 王峥
        "0EACE5A5-682A-11EB-810A-7C8AE16A32A9",  # 宋义臣1
        "46989CB1-16AF-11EC-810D-7C8AE19FC813",  # 宋义臣2
        "BB3761CC-209C-11B2-A85C-F4A47C025C12",  # 宋义臣3
        "6E019547-FA87-11EA-80E7-5405DB6EB8D9",  # 刘颖慧
        "BAA3776A-7F37-11EC-810F-E4A8DFAF2924",  # 生婷婷
        "6E019822-FA87-11EA-80E7-5405DB6EBBB4",  # 赵达1
        "BDBD5B78-7A56-11EC-810F-E4A8DFACF44D",  # 赵达2
        "B5E6FAE5-A651-11EB-810A-7C8AE17D28D0",  # 郭宇帅
        "218077E3-6E0E-11EC-810F-E4A8DFA6BC85",  # 王鹏
        "DB1FAB2B-FF1E-11EB-810C-7C8AE195D8C1",  # 李兔兔
        "E0D20793-7A6F-11EC-810F-E4A8DFACFC57",  # 孟广东
        "B5E6FAE5-A651-11EB-810A-7C8AE17D28D0",  # 秦征
        "E0D20793-7A6F-11EC-810F-E4A8DFACFC57",  # 孟广东
    ]

    @staticmethod
    def get_machine_id():
        """获取电脑的UUID唯一标识码"""
        try:
            if platform.system() == "Windows":
                try:
                    # 方法1：获取Windows机器GUID
                    result = subprocess.run(["wmic", "csproduct", "get", "UUID"], capture_output=True, text=True, check=True)
                    lines = result.stdout.strip().split("\n")

                    # 查找非空的UUID行
                    machine_uuid = ""
                    for line in lines[1:]:  # 跳过标题行
                        line = line.strip()
                        if line and line.upper() != "UUID" and len(line) > 10:
                            machine_uuid = line
                            break

                    # 如果获取到有效的UUID就使用它
                    if machine_uuid and machine_uuid.lower() not in ["", "ffffffff-ffff-ffff-ffff-ffffffffffff"]:
                        return machine_uuid

                except Exception:
                    pass

                # 方法2：如果机器GUID无效，使用MAC地址生成UUID
                mac = uuid.getnode()
                machine_uuid = str(uuid.uuid1(node=mac))
                return machine_uuid

            else:
                # 非Windows系统使用MAC地址生成UUID
                mac = uuid.getnode()
                machine_uuid = str(uuid.uuid1(node=mac))
                return machine_uuid

        except Exception as e:
            print(f"授权验证失败: {e}")
            # 备选方案：使用随机UUID（注意：这会导致每次运行都不同）
            # 更好的备选方案是使用MAC地址
            mac = uuid.getnode()
            return str(uuid.uuid1(node=mac)) @ staticmethod

    def check_authorization():
        """检查当前电脑是否被授权"""
        current_machine_id = AuthChecker.get_machine_id()

        # 如果授权列表为空，输出当前UUID供添加
        if not AuthChecker.AUTHORIZED_CODES:
            print("授权列表为空！")
            print(f"'{current_machine_id}'")
            return False

        return current_machine_id in AuthChecker.AUTHORIZED_CODES

    @staticmethod
    def show_auth_dialog():
        """显示授权验证对话框"""
        app = QApplication.instance()
        if app is None:
            app = QApplication(sys.argv)

        msg_box = QMessageBox()
        msg_box.setWindowTitle("软件授权验证")
        msg_box.setIcon(QMessageBox.Icon.Critical)
        msg_box.setText("软件授权验证失败")
        msg_box.setInformativeText(f"此软件只能在授权的电脑上运行。\n\n" f"如需获取使用授权，请联系软件开发者。")
        msg_box.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg_box.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint)
        return msg_box.exec()


if __name__ == "__main__":

    # 测试授权验证
    print("\n--- 测试授权验证 ---")
    if AuthChecker.check_authorization():
        print("授权验证通过！当前电脑已被授权使用此软件。")
    else:
        print("授权验证失败！当前电脑未被授权使用此软件。")
