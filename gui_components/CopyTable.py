from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QTableView


class CopyTable(QTableView):

    def mouseDoubleClickEvent(self,event):
        index = self.indexAt(event.pos())
        # app = QCoreApplication.instance() if QCoreApplication.instance() else QCoreApplication(sys.argv)
        QGuiApplication.clipboard().setText(index.data())

        event.accept()
        super().mouseDoubleClickEvent(event)