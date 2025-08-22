from PySide6.QtWidgets import QListWidget, QListWidgetItem, QHBoxLayout, QLabel, QWidget, QPushButton


class TagListWidget(QListWidget):

    def iteActivated(self):
        for i in range(self.count()):
            if self.item(i).isSelected():
                print("select",self.item(i))





class TagListWidgetItem(QWidget):
    def __init__(self, text,page):
        super().__init__()
        self.setContentsMargins(1,0,0,1)
        # self.setStyleSheet("padding: 0px; margin: 0px;")
        self.button = QPushButton("X")
        self.button.clicked.connect(page.reject)
        self.page = page
        self.button.setStyleSheet(" padding: 0px; margin: 0px;")
        layout = QHBoxLayout()
        layout.setContentsMargins(0,0,0,0)
        # self.label = QLabel(text)
        self.label = QLabel("")#防止覆盖设置为空
        # self.label.setStyleSheet("color: red; background-color: blue;")
        # self.label.setStyleSheet(" padding: 0px; margin: 0px;")
        self.label.setMargin(2)
        layout.addWidget( self.label)
        layout.addWidget(self.button)

        layout.setStretch(0,9)
        layout.setStretch(1,1)
        self.setLayout(layout)

    def concat(self,item:QListWidgetItem,list_widget:QListWidget):

        """
        将原来的 QListWidgetItem的显示内容替换成 当前对象的
        :param item:
        :param list_widget:
        :return:
        """
        item.setSizeHint(self.sizeHint())
        list_widget.addItem(item)
        list_widget.setItemWidget(item, self)
