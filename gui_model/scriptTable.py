import sys
from PySide6.QtWidgets import QApplication, QMainWindow, QTableView, QVBoxLayout, QWidget
from PySide6.QtCore import QAbstractTableModel, Qt

class MyTableModel(QAbstractTableModel):
    def __init__(self, data=None,headers=None):
        super().__init__()
        self._data = data or []
        self.headers = headers or ['文件路径', '文件大小', '当前时间', '转换用时', '转换后路径']
    def rowCount(self, *args):
        return len(self._data)

    def columnCount(self, *args):

        return len(self.headers)

    def data(self, index, role):
        if role == Qt.DisplayRole:
            row = index.row()
            col = index.column()
            return str(self._data[row][col])

        return None

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole:
            if orientation == Qt.Horizontal:

                return self.headers[section]

            if orientation == Qt.Vertical:
                return str(section + 1)

        return None
