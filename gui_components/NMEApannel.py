from PySide6.QtCore import QDateTime, Signal
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QGroupBox,
    QLineEdit,
    QCheckBox,
    QDateTimeEdit,
    QLabel,
    QPushButton,
    QApplication,
    QDialogButtonBox,
    QSpinBox,
)


class NMEAMDialog(QDialog):
    data = Signal(dict)

    def __init__(self, parent=None):
        super(NMEAMDialog, self).__init__(parent)

        self.setupUi()

    def setupUi(self):
        self.gLayout = QGridLayout(self)
        self.qc1 = QCheckBox("时间区间")
        self.lqe = QSpinBox(self)
        self.lqe.setValue(-1)
        self.lqe.setRange(-1, 100000000)
        # self.lqe.setCalendarPopup(True)
        # self.lqe.setDateTime(QDateTime().currentDateTimeUtc())
        self.rqe = QSpinBox(self)
        self.rqe.setRange(1, 100000000)
        self.rqe.setValue(100000000)
        # self.rqe.setCalendarPopup(True)
        # self.rqe.setDateTime(QDateTime().currentDateTimeUtc())

        self.gLayout.addWidget(self.qc1, 2, 0)
        self.gLayout.addWidget(self.lqe, 2, 1)
        self.gLayout.addWidget(self.rqe, 2, 2)

        self.qc2 = QCheckBox("语句类型")
        self.qc2.setChecked(True)
        self.gLayout.addWidget(self.qc2, 3, 0)
        self.ql = QLineEdit(self)
        self.gLayout.addWidget(self.ql, 3, 1, 1, 2)
        self.ql.setText("GGA,RMC")
        self.feedback_button = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        self.gLayout.addWidget(self.feedback_button, 4, 1, 1, 2)
        self.feedback_button.button(QDialogButtonBox.Ok).setText("确认")
        self.feedback_button.button(QDialogButtonBox.Cancel).setText("取消")
        self.feedback_button.accepted.connect(self.on_accpet)
        self.feedback_button.rejected.connect(self.close)

    def on_accpet(self):
        data = {
            "time": (
                [self.lqe.value(), self.rqe.value()]
                if self.qc1.checkState()
                else [0, 100000000]
            ),
            "type": self.ql.text().split(",") if self.qc2.checkState() else None,
        }
        self.data.emit(data)
        print(data)
        self.accept()  # 关闭对话框


if __name__ == "__main__":
    app = QApplication([])
    o = NMEAMDialog()
    o.show()
    app.exec()
