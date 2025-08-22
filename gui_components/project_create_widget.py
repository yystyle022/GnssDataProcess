import os
import sys
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLabel, QLineEdit, QPushButton, QGridLayout, \
    QFileDialog, QMessageBox


class CreateProjectDialog(QDialog):
    mpath = Signal(str)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.setWindowTitle("创建项目")
        self.layout = QGridLayout()
        self.layout.setColumnStretch(0, 1)
        self.layout.setColumnStretch(1, 1)
        self.layout.setColumnStretch(2, 1)
        self.layout.setColumnStretch(3, 1)
        self.layout.setColumnStretch(4, 1)
        self.label = QLabel("项目名称:")
        self.layout.addWidget(self.label, 0, 0, 1, 1)

        self.line_edit = QLineEdit()
        self.layout.addWidget(self.line_edit, 0, 1, 1, 3)

        self.button = QPushButton("创建项目")
        self.button.clicked.connect(self.create_project)
        self.label1 = QLabel("项目路径")
        self.layout.addWidget(self.label1, 1, 0, 1, 1)
        self.path_line = QLineEdit()
        self.layout.addWidget(self.path_line, 1, 1, 1, 3)
        self.select_btn = QPushButton("选择")
        self.select_btn.clicked.connect(self.select_path)
        self.layout.addWidget(self.select_btn, 1, 4, 1, 1)
        self.layout.addWidget(self.button, 2, 0, 1, 1)
        # self.

        self.setLayout(self.layout)

    def select_path(self):
        options = QFileDialog.Options()
        options |= QFileDialog.ShowDirsOnly
        directory = QFileDialog.getExistingDirectory(self, "选择目录", options=options)
        if directory:
            self.path_line.setText(directory)

    def create_project(self):
        project_name = self.line_edit.text()
        path_name = self.path_line.text()
        # 在这里执行项目创建的逻辑操作
        print("创建项目:", project_name)

        try:
            if not path_name:
                raise FileNotFoundError
            p = os.path.join(path_name, project_name)
            os.makedirs(p)
            with open(os.path.join(p, 'config.yml'), 'w', encoding='utf-8') as f:
                ...
            self.mpath.emit(p)
            self.close()
        except PermissionError as e:
            QMessageBox.information(None, "错误", "没有权限")
        except (FileNotFoundError, FileExistsError) as e:
            print(e)
            QMessageBox.information(None, "错误", "输入不能为空")


if __name__ == "__main__":
    app = QApplication(sys.argv)

    dialog = CreateProjectDialog()
    dialog.show()

    sys.exit(app.exec())
