import datetime
import os

from PySide6.QtCore import QItemSelectionModel
from PySide6.QtGui import QTextDocument, QTextLayout, QFont, QStandardItemModel
from PySide6.QtWidgets import QApplication, QTextEdit, QDialog, QVBoxLayout, QWidget, QHBoxLayout, QGridLayout, QLabel, \
    QPushButton, QLineEdit, QTableView, QFileDialog, QMessageBox

from core.version import about


class OnlineReportWidget(QWidget):
    def __init__(self,parent=None):
        super().__init__()
        if parent:
            self.setParent(parent)
            self.setWindowTitle(parent.windowTitle())
        # self.text = QTextEdit()
        # font = QFont()
        # font.setPointSize(14)
        # self.text.setFont(font)
        # self.text.setPlainText(about.info)
        #
        # self.text.setReadOnly(True)
        layout = QGridLayout()
        # layout.addWidget(self.text)
        row=0
        layout.addWidget(QLabel('上线报告'),row,0)
        layout.itemAtPosition(row,0).widget().setFont(QFont("Arial", 18, QFont.Bold))
        row+=1
        # layout.addWidget(QLabel('选择文件夹'),row,0)
        self.select_folder = QLineEdit()
        self.select_folder.setPlaceholderText("输入或者选择一个文件夹路径")
        layout.addWidget(self.select_folder,row,0,1,4)
        self.select_btn = QPushButton('选择文件夹')
        layout.addWidget(self.select_btn,row,4,1,1)
        self.select_btn.clicked.connect(self.select_folder_clicked)
        row+=1
        layout.addWidget(QLabel('开始时间'),row,0)
        _right_time =  datetime.datetime.now()
        self.left_time=QLineEdit()
        self.left_time.setText((_right_time-datetime.timedelta(days=1)).strftime('%Y-%m-%d')+' 00:00:00')
        layout.addWidget(self.left_time,row,1,1,1)
        self.rigth_time=QLineEdit()
        self.rigth_time.setText(_right_time.strftime('%Y-%m-%d')+' 23:59:59')
        layout.addWidget(QLabel('结束时间'), row, 2, 1, 1)
        layout.addWidget(self.rigth_time, row, 3, 1, 1)

        row += 1
        layout.addWidget(QLabel(''), row, 0, 1, 1)  # 空行
        row+=1
        layout.addWidget(QLabel('测试数据:'), row, 0, 1, 1)
        self.test_data_name = QLineEdit()
        self.test_data_name.setPlaceholderText("输入报告中该数据的名称")
        self.test_data_name.setText("UAT")
        layout.addWidget(self.test_data_name,row,1,1,1)
        self.test_data_keywords = QLineEdit()
        self.test_data_keywords.setPlaceholderText("该数据的文件名特征")
        self.test_data_keywords.setText("UAT,8005")
        layout.addWidget(self.test_data_keywords,row,2,1,1)
        row += 1
        layout.addWidget(QLabel('对比数据:'), row, 0, 1, 1)
        self.base_data_name = QLineEdit()
        self.base_data_name.setPlaceholderText("输入报告中该数据的名称")
        self.base_data_name.setText("Prod")
        layout.addWidget(self.base_data_name, row, 1, 1, 1)
        self.base_data_keywords = QLineEdit()
        self.base_data_keywords.setPlaceholderText("该数据的文件名特征")
        self.base_data_keywords.setText("Prod,8005")
        layout.addWidget(self.base_data_keywords, row, 2, 1, 1)

        row+=1
        layout.addWidget(QLabel(''), row, 0, 1, 1) #空行
        row+=1
        layout.addWidget(QLabel('固定率指标:'),row,0,1,1)
        layout.addWidget(QLabel('测试数据-对比数据 ≥'),row,1,1,1)
        self.input1=QLineEdit()
        layout.addWidget(self.input1,row,2,1,1)
        row+=1
        layout.addWidget(QLabel('水平固定解指标:'),row,0,1,1)
        layout.addWidget(QLabel('CEP68%'),row,1,1,1)
        layout.addWidget(QLabel('测试数据-对比数据 ≥'),row,2,1,1)
        self.input2=QLineEdit()
        layout.addWidget(self.input2,row,3,1,1)
        row+=1
        layout.addWidget(QLabel('CEP95%'), row, 1, 1, 1)
        layout.addWidget(QLabel('测试数据-对比数据 ≥'), row, 2, 1, 1)
        self.input3 = QLineEdit()
        layout.addWidget(self.input3, row, 3, 1, 1)
        row+=1
        layout.addWidget(QLabel('高程固定解指标:'), row, 0, 1, 1)
        layout.addWidget(QLabel('CEP68%'), row, 1, 1, 1)
        layout.addWidget(QLabel('测试数据-对比数据 ≥'),row, 2, 1, 1)
        self.input4 = QLineEdit()
        layout.addWidget(self.input4, row, 3, 1, 1)
        row+=1
        layout.addWidget(QLabel('CEP95%'),row, 1, 1, 1)
        layout.addWidget(QLabel('测试数据-对比数据 ≥'), row, 2, 1, 1)
        self.input5= QLineEdit()
        layout.addWidget(self.input5, row, 3, 1, 1)
        row+=1
        self.addbtn = QPushButton('添加')
        layout.addWidget(QLabel("已配置文件↓"),row,1,1,1)
        layout.addWidget(self.addbtn,row,0,1,1)
        self.submit_btn = QPushButton('生成报告')
        layout.addWidget(self.submit_btn, row, 4, 1, 1)
        row+=1
        self.table = QTableView()
        layout.addWidget(self.table,row,0,1,5)
        layout.setRowStretch(row,7)
        select_model = QItemSelectionModel()
        model = QStandardItemModel()
        columns = ['文件路径', '测试数据', '对比数据', '配置',]
        model.setHorizontalHeaderLabels(columns)
        self.table.setModel(model)
        self.table.setSelectionModel(select_model)

        self.table.setSelectionBehavior(QTableView.SelectRows)

        self.table.setSelectionMode(QTableView.ExtendedSelection)
        self.addbtn.clicked.connect(self.addbtn_clicked)


        self.setLayout(layout)
    def select_folder_clicked(self):
        dialog = QFileDialog()
        directory = dialog.getExistingDirectory(self, "选择目录")
        if directory:
            self.select_folder.setText(directory)

    def addbtn_clicked(self):
        path = self.select_folder.text()
        test_data = []
        base_data = []
        if path and os.path.isdir(path):
            for file in os.listdir(path):
                if file.endswith('.txt'):
                    file_path = os.path.join(path, file)
                    if file_path.find(self.test_data_keywords.text()) != -1:
                        test_data = file_path
                    elif file_path.find(self.base_data_keywords.text()) != -1:
                        base_data = file_path
                    else:
                        continue
                    model = self.table.model()
        else:
            QMessageBox.warning(self, '警告', '请选择正确的文件夹')
            return


if __name__ == '__main__':
    app = QApplication([])

    window = OnlineReportWidget()

    window.show()
    app.exec()