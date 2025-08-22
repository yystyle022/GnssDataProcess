from PySide6.QtWidgets import QApplication, QMainWindow, QTreeView, QListView, QWidget, QHBoxLayout, QFileSystemModel, \
    QSplitter, QHeaderView, QTableView
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtCore import Qt, QDir, QSortFilterProxyModel


class FileManager(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(600,700)

        self.tree_view = QTreeView()
        self.list_view = QTableView()
        self.model = QFileSystemModel(self)
        self.model.setRootPath(QDir.rootPath())
        self.model.setFilter(QDir.AllDirs)
        self.detail_model = QFileSystemModel(self)
        print(QDir.drives())
        # self.proxy_model=QSortFilterProxyModel(self)
        # self.proxy_model.setSourceModel(self.model)
        self.tree_view.setModel(self.model)
        qh1=self.tree_view.header()
        #隐藏除名称外的所有列
        for i in range(1,qh1.count()):
            qh1.setSectionHidden(i, True)
        self.tree_view.setHeaderHidden(True)
        # self.tree_view.setRootIndex(self.model.index(QDir.rootPath()))
        self.tree_view.clicked.connect(self.update_list_view)
        # self.tree_view.clicked.connect(self.update_list_view)
        self.list_view.setDragEnabled(True)
        self.list_view.setModel(self.detail_model)
        # self.list_view.setSortingEnabled(True)
        self.list_view.verticalHeader().setVisible(False)
        self.spliter = QSplitter(self)
        layout = QHBoxLayout()
        self.spliter.addWidget(self.tree_view)
        self.spliter.addWidget(self.list_view)
        self.spliter.setStretchFactor(0, 1)
        self.spliter.setStretchFactor(1, 4)
        layout.addWidget(self.spliter)
        # layout.setStretch(0, 1)
        # layout.setStretch(1, 5)
        # layout.setStretchFactor(self.tree_view, 1)
        # layout.setStretchFactor(self.list_view, 2)
        self.setLayout(layout)

    def update_list_view(self, index):
        path = self.model.filePath(index)
        self.detail_model.setRootPath(path)

        self.list_view.setRootIndex(self.detail_model.index(path))
        print(path)

if __name__ == '__main__':
    app = QApplication([])
    window = QMainWindow()
    file_manager = FileManager()
    window.setCentralWidget(file_manager)
    window.show()
    app.exec()