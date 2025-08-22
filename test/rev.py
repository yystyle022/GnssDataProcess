# with open(r'C:\Users\xiesibo\Downloads\202-六分-F9P.txt','rb') as f,open(r'C:\Users\xiesibo\Downloads\202-六分-F9P_1.txt','wb') as wf:
#     d ={}
#     for line in f:
#         head,dt,_ = line.split(b',',2)
#         if dt not in d:
#             d[dt]={head[3:]:line}
#         else:
#             d[dt][head[3:]]=line
#     for k,v in d.items():
#         wf.write(v.get(b'GGA'))
#         wf.write(v.get(b'RMC'))
#
from PySide6.QtGui import QTextDocument, QTextLayout, QFont
from PySide6.QtWidgets import QApplication, QTextEdit, QDialog, QVBoxLayout

from core.version import about


class VersionDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('My first window')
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

if __name__ == '__main__':
    app = QApplication([])

    window = MainWindow()
    window.show()
    app.exec()