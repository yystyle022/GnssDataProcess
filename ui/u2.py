from PySide6.QtWidgets import QApplication, QMainWindow, QCalendarWidget, QVBoxLayout, QWidget, QTimeEdit
from PySide6.QtCore import QDateTime

app = QApplication([])
window = QMainWindow()
central_widget = QWidget()
layout = QVBoxLayout(central_widget)

calendar = QCalendarWidget()
calendar.setGridVisible(True)
# calendar.setDisplayFormat("yyyy-MM-dd")

time_edit = QTimeEdit()
time_edit.setDisplayFormat("HH:mm:ss")
time_edit.setTime(QDateTime.currentDateTime().time())

layout.addWidget(calendar)
layout.addWidget(time_edit)
window.setCentralWidget(central_widget)

window.show()
app.exec()