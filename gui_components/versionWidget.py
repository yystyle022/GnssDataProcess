from PySide6.QtGui import QFont
from PySide6.QtWidgets import QDialog, QTextEdit, QVBoxLayout
from core.version import about


class VersionDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('北京六分科技有限公司')
        self.resize(960, 540)
        self.text = QTextEdit()
        font = QFont()
        font.setPointSize(14)
        self.text.setFont(font)
        self.text.setPlainText(about.info)

        self.text.setReadOnly(True)
        layout = QVBoxLayout()
        layout.addWidget(self.text)
        self.setLayout(layout)
