from PySide6 import QtWidgets
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLineEdit, QFileDialog


class MQLineEdit(QLineEdit):
    path = Signal(str)
    def mouseDoubleClickEvent(self, event):
        '''
        打开一个窗口
        :param event:
        :return:
        '''
        file,_=QFileDialog.getOpenFileName(self, "打开文件", "", "All Files (*)")
        self.setText(file)

class FolderQLineEdit(QLineEdit):
    path = Signal(str)
    def mouseDoubleClickEvent(self, event):
        '''
        打开一个窗口
        :param event:
        :return:
        '''
        # options = QFileDialog.Options()
        # options |= QFileDialog.DontUseNativeDialog
        # options |= QFileDialog.ShowDirsOnly
        # options |= QFileDialog.ReadOnly
        #QtWidgets.QFileDialog.Option.ShowDirsOnly
        file=QFileDialog.getExistingDirectory(self, "选择文件夹", "")
        self.setText(file)
        self.path.emit(file)


class SQLineEdit(QLineEdit):
    path = Signal(str)
    def mouseDoubleClickEvent(self, event):
        '''
        打开一个窗口
        :param event:
        :return:
        '''
        file,_=QFileDialog.getSaveFileName(self, "保存文件", "", "All Files (*)")
        self.setText(file)