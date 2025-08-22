from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QFrame


class LineFrame(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)  # 隐藏边框
        self.setAutoFillBackground(False)   # 不自动填充背景色，以免覆盖线条

    def paintEvent(self, event):
        painter = QPainter(self)
        pen = QPen(Qt.black, 2, Qt.SolidLine)  # 设置画笔颜色、宽度和样式
        painter.setPen(pen)

        # 在QFrame中央绘制一条横线（根据实际需要调整坐标）
        rect = self.rect()
        y = rect.center().y() - 1  # 线条中心点的y坐标，减1是为了让线条在视觉上居中
        painter.drawLine(rect.left(), y, rect.right(), y)
