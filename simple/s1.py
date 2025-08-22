# from PySide6.QtCore import Qt
# from PySide6.QtGui import QPainter
# from PySide6.QtSvg import QSvgRenderer
# from PySide6.QtWidgets import QFrame, QApplication
#
#
# class ResizableFrame(QFrame):
#     def __init__(self, parent=None):
#         super().__init__(parent)
#         self.setMouseTracking(True)
#         self.svgRenderer = QSvgRenderer(r'C:\Users\xiesibo\PycharmProjects\ComprehensiveTesting\resource\icon\add-device.svg')
#         painter = QPainter(self)
#         self.svgRenderer.render(painter)
#     def paintEvent(self, event):
#         painter = QPainter(self)
#         self.svgRenderer.render(painter)
#
#
# if __name__ == '__main__':
#     app = QApplication([])
#     frame = ResizableFrame()
#     frame.show()
#     app.exec()


from PySide6.QtCore import Qt, QUrl
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

# app = QApplication([])
#
# view = QWebEngineView()
# settings = view.settings()
# settings.setAttribute(QWebEngineSettings.WebAttribute.DeveloperExtrasEnabled, True)  # 启用Web开发者选项
# view.load("https://www.example.com")  # 加载网页
# view.show()
#
# app.exec()

from PySide6.QtWidgets import QDialog, QVBoxLayout
from PySide6.QtWebEngineWidgets import QWebEngineView


class MyDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Web View Dialog")

        # 创建QWebEngineView对象
        web_view = QWebEngineView()

        # 创建布局并将QWebEngineView添加到布局中
        layout = QVBoxLayout()
        layout.addWidget(web_view)

        # 设置对话框的布局
        self.setLayout(layout)

        # 设置Web页面
        web_view.setUrl(QUrl.fromLocalFile(r'C:\Users\xiesibo\PycharmProjects\ComprehensiveTesting\report\templates\loading.html'))


# 创建对话框实例并显示
app = QApplication([])
dialog = MyDialog()
dialog.show()
app.exec()