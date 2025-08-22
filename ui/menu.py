# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'menu.ui'
##
## Created by: Qt User Interface Compiler version 6.5.2
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QAction, QBrush, QColor, QConicalGradient,
    QCursor, QFont, QFontDatabase, QGradient,
    QIcon, QImage, QKeySequence, QLinearGradient,
    QPainter, QPalette, QPixmap, QRadialGradient,
    QTransform)
from PySide6.QtWidgets import (QApplication, QMainWindow, QMenu, QMenuBar,
    QSizePolicy, QStatusBar, QWidget)

class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName(u"MainWindow")
        MainWindow.resize(800, 600)
        self.actionm1 = QAction(MainWindow)
        self.actionm1.setObjectName(u"actionm1")
        self.actionm2 = QAction(MainWindow)
        self.actionm2.setObjectName(u"actionm2")
        self.actionm4 = QAction(MainWindow)
        self.actionm4.setObjectName(u"actionm4")
        self.centralwidget = QWidget(MainWindow)
        self.centralwidget.setObjectName(u"centralwidget")
        MainWindow.setCentralWidget(self.centralwidget)
        self.menubar = QMenuBar(MainWindow)
        self.menubar.setObjectName(u"menubar")
        self.menubar.setGeometry(QRect(0, 0, 800, 21))
        self.menuxxx = QMenu(self.menubar)
        self.menuxxx.setObjectName(u"menuxxx")
        self.menum3 = QMenu(self.menuxxx)
        self.menum3.setObjectName(u"menum3")
        MainWindow.setMenuBar(self.menubar)
        self.statusbar = QStatusBar(MainWindow)
        self.statusbar.setObjectName(u"statusbar")
        MainWindow.setStatusBar(self.statusbar)

        self.menubar.addAction(self.menuxxx.menuAction())
        self.menuxxx.addSeparator()
        self.menuxxx.addAction(self.actionm1)
        self.menuxxx.addAction(self.actionm2)
        self.menuxxx.addAction(self.menum3.menuAction())
        self.menum3.addAction(self.actionm4)

        self.retranslateUi(MainWindow)

        QMetaObject.connectSlotsByName(MainWindow)
    # setupUi

    def retranslateUi(self, MainWindow):
        MainWindow.setWindowTitle(QCoreApplication.translate("MainWindow", u"MainWindow", None))
        self.actionm1.setText(QCoreApplication.translate("MainWindow", u"m1", None))
        self.actionm2.setText(QCoreApplication.translate("MainWindow", u"m2", None))
        self.actionm4.setText(QCoreApplication.translate("MainWindow", u"m4", None))
        self.menuxxx.setTitle(QCoreApplication.translate("MainWindow", u"xxx", None))
        self.menum3.setTitle(QCoreApplication.translate("MainWindow", u"m3", None))
    # retranslateUi

