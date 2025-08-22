from PySide6.QtWidgets import QApplication, QListWidget, QListWidgetItem, QWidget, QPushButton, QVBoxLayout, QLabel, \
    QHBoxLayout


class CustomWidget(QWidget):
    def __init__(self, text):
        super().__init__()
        self.setContentsMargins(1,0,0,1)
        # self.setStyleSheet("padding: 0px; margin: 0px;")
        self.button = QPushButton("X")
        self.button.setStyleSheet(" padding: 0px; margin: 0px;")
        layout = QHBoxLayout()
        layout.setContentsMargins(0,0,0,0)
        self.label = QLabel(text)
        # self.label.setStyleSheet("color: red; background-color: blue;")
        # self.label.setStyleSheet(" padding: 0px; margin: 0px;")
        self.label.setMargin(2)
        layout.addWidget( self.label)
        layout.addWidget(self.button)

        layout.setStretch(0,9)
        layout.setStretch(1,1)
        self.setLayout(layout)

app = QApplication([])
list_widget = QListWidget()

# 创建自定义小部件并将其设置为QListWidgetItem的小部件
item1 = QListWidgetItem()
widget1 = CustomWidget("Button 1")
item1.setSizeHint(widget1.sizeHint())
list_widget.addItem(item1)
list_widget.setItemWidget(item1, widget1)

item2 = QListWidgetItem()
widget2 = CustomWidget("Button 2")
list_widget.addItem(item2)
list_widget.setItemWidget(item2, widget2)

list_widget.show()
app.exec_()

