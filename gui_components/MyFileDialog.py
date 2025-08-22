from PySide6.QtWidgets import QApplication, QMainWindow, QTreeView, QPushButton, QVBoxLayout, QWidget, QFileSystemModel, \
    QDialog
from PySide6.QtCore import QDir, QItemSelectionModel, Signal, QSize


class MyQTreeView(QTreeView):
    def itemDoubleClicked(self,item, column):
        print(item,column)
        super().itemDoubleClicked(item, column)
    def setExpanded(self,index, expand):
        print(index,expand)
        print(self.model().data(index))
        super().setExpanded(index, expand)

    def collapse(self, index):
        super().collapse(index)
        print(index)
        print(self.model().data(index))

    def expand(self,index):
        super().expanded(index)
        print(index)
        print(self.model().data(index))


class FileBrowserWindow(QDialog):
    '''
    文件或者文件夹的选择功能
        允许同时选择多个文件和多个文件夹
    '''
    path=Signal(list)
    def __init__(self):
        super().__init__()

        self.setWindowTitle("处理对象选择")



        # 创建文件浏览器
        # self.tree_view = QTreeView(self)
        self.tree_view = MyQTreeView(self)
        # self.tree_view.setRootIsDecorated(False)
        self.tree_view.setAlternatingRowColors(True)

        # 创建选择文件和文件夹的按钮
        # self.select_file_button = QPushButton("Select File")
        self.select_folder_button = QPushButton("选择")

        # 创建布局
        layout = QVBoxLayout()
        layout.addWidget(self.tree_view)
        # layout.addWidget(self.select_file_button)
        layout.addWidget(self.select_folder_button)

        # 创建主窗口部件
        # main_widget = QWidget()
        self.setLayout(layout)
        # self.setCentralWidget(main_widget)
        # 创建文件系统模型
        self.model = QFileSystemModel()
        self.model.setRootPath('')
        self.model.setFilter(QDir.Files | QDir.NoDotAndDotDot  | QDir.AllDirs )
        # 设置文件浏览器的模型和根目录
        self.tree_view.setModel(self.model)
        self.tree_view.setRootIndex(self.model.index('/'))
        self.tree_view.setSelectionMode(QTreeView.ExtendedSelection)


        # 连接按钮的点击事件
        # self.select_file_button.clicked.connect(self.select_file)
        self.select_folder_button.clicked.connect(self.select_folder)
        self.resize(QSize(540, 600))
    def select_file(self):
        # 获取选择的文件路径
        selected_file = self.model.filePath(self.tree_view.currentIndex())
        print("Selected File:", selected_file)
    def resize1(self, size):
        super().resize(size)
        header = self.tree_view.header()
        width = self.tree_view.width()
        count = self.model.columnCount()
        print(width)
        for column in range(count):
            header.resizeSection(column, width / count)

    def resizeEvent(self, event):
        print("resize",event)
        # 重写大小改变事件
        super().resizeEvent(event)
        # self.resize(event.sizeHint())
        # self.tree_view.resize(self.sizeHint())
        # self.tree_view.header().resize(self.sizeHint())
        header = self.tree_view.header()
        width = header.width()
        width = self.tree_view.width()
        count = self.model.columnCount()
        print(count,width / count,width)
        print(width)
        for column in range(count):
            header.resizeSection(column, width / count)
    def select_folder(self):
        # 获取选择的文件夹路径
        indexes = self.tree_view.selectedIndexes()
        print("Selected Folder:", indexes)
        selected_folder = [self.model.filePath(index) for index in indexes if index.column() == 0 ]

        print("选择的路径:", selected_folder)
        self.path.emit(selected_folder)
        self.accept()



if __name__ == "__main__":
    app = QApplication([])
    window = FileBrowserWindow()
    window.show()
    app.exec()