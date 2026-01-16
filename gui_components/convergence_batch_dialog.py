from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QFileDialog,
    QProgressBar,
    QMessageBox,
    QHeaderView,
)
from PySide6.QtCore import Qt, QThread, Signal
import os
import traceback
from core.convergence_batch import BatchConvergenceAnalyzer

SUPPORTED_EXT = (".txt", ".nmea", ".gga", ".log")


class ConvergenceWorker(QThread):
    progress = Signal(int, str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, folder: str, output: str):
        super().__init__()
        self.folder = folder
        self.output = output

    def run(self):
        try:
            analyzer = BatchConvergenceAnalyzer()
            analyzer.run_analysis(self.folder, self.output)
            self.finished.emit(self.output)
        except Exception as e:
            tb = traceback.format_exc()
            self.failed.emit(f"处理失败: {e}\n{tb}")


class ConvergenceBatchDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("收敛时间批量统计")
        self.resize(860, 560)
        self.worker: ConvergenceWorker | None = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # 选择目录 & 输出文件
        path_layout = QGridLayout()
        layout.addLayout(path_layout)

        path_layout.addWidget(QLabel("数据目录:"), 0, 0)
        self.folder_edit = QLineEdit(self)
        self.folder_edit.setPlaceholderText("选择包含数据的目录")
        path_layout.addWidget(self.folder_edit, 0, 1)
        btn_sel_folder = QPushButton("浏览...")
        btn_sel_folder.clicked.connect(self.select_folder)
        path_layout.addWidget(btn_sel_folder, 0, 2)

        path_layout.addWidget(QLabel("输出Excel:"), 1, 0)
        self.output_edit = QLineEdit(self)
        self.output_edit.setPlaceholderText("例如: D:/result/重收敛时间.xlsx")
        path_layout.addWidget(self.output_edit, 1, 1)
        btn_sel_output = QPushButton("保存为...")
        btn_sel_output.clicked.connect(self.select_output)
        path_layout.addWidget(btn_sel_output, 1, 2)

        # 文件表
        self.table = QTableWidget(0, 3, self)
        self.table.setHorizontalHeaderLabels(["文件名", "大小(KB)", "路径"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        # 进度 & 操作按钮
        bottom_layout = QHBoxLayout()
        layout.addLayout(bottom_layout)

        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        bottom_layout.addWidget(self.progress, 3)

        self.status_label = QLabel("准备就绪", self)
        bottom_layout.addWidget(self.status_label, 2)

        self.btn_refresh = QPushButton("刷新列表")
        self.btn_refresh.clicked.connect(self.refresh_file_list)
        bottom_layout.addWidget(self.btn_refresh, 0)

        self.btn_run = QPushButton("开始处理")
        self.btn_run.clicked.connect(self.run_task)
        bottom_layout.addWidget(self.btn_run, 0)

    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择数据目录")
        if folder:
            self.folder_edit.setText(folder)
            self.refresh_file_list()

    def select_output(self):
        file_path, _ = QFileDialog.getSaveFileName(
            self, "选择输出Excel", "重收敛时间.xlsx", "Excel文件 (*.xlsx)"
        )
        if file_path:
            if not file_path.lower().endswith(".xlsx"):
                file_path += ".xlsx"
            self.output_edit.setText(file_path)

    def refresh_file_list(self):
        folder = self.folder_edit.text().strip()
        self.table.setRowCount(0)
        if not folder or not os.path.isdir(folder):
            return
        # 遍历当前目录和子目录的第一层文件夹里的文件(仅一层同脚本逻辑)
        root_files = [
            f
            for f in os.listdir(folder)
            if os.path.isfile(os.path.join(folder, f))
               and f.lower().endswith(SUPPORTED_EXT)
        ]
        subfolders = [
            d for d in os.listdir(folder) if os.path.isdir(os.path.join(folder, d))
        ]
        rows = []
        for f in root_files:
            fp = os.path.join(folder, f)
            size_k = os.path.getsize(fp) / 1024.0
            rows.append((f, f"{size_k:.1f}", fp))
        for sub in subfolders:
            sub_path = os.path.join(folder, sub)
            sub_files = [
                f
                for f in os.listdir(sub_path)
                if os.path.isfile(os.path.join(sub_path, f))
                   and f.lower().endswith(SUPPORTED_EXT)
            ]
            for f in sub_files:
                fp = os.path.join(sub_path, f)
                size_k = os.path.getsize(fp) / 1024.0
                rows.append((f"{sub}/{f}", f"{size_k:.1f}", fp))
        self.table.setRowCount(len(rows))
        for i, (name, size, path) in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(name))
            self.table.setItem(i, 1, QTableWidgetItem(size))
            item_path = QTableWidgetItem(path)
            item_path.setToolTip(path)
            self.table.setItem(i, 2, item_path)
        self.status_label.setText(f"发现 {len(rows)} 个文件")

    def run_task(self):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "提示", "任务正在进行中...")
            return
        folder = self.folder_edit.text().strip()
        if not folder or not os.path.isdir(folder):
            QMessageBox.warning(self, "错误", "请选择有效的数据目录")
            return
        output = self.output_edit.text().strip() or "重收敛时间.xlsx"
        out_dir = os.path.dirname(output) or "."
        if not os.path.isdir(out_dir):
            try:
                os.makedirs(out_dir, exist_ok=True)
            except Exception as e:
                QMessageBox.critical(self, "错误", f"无法创建输出目录: {e}")
                return
        self.progress.setValue(0)
        self.status_label.setText("处理中...")
        self.worker = ConvergenceWorker(folder, output)
        self.worker.finished.connect(self.on_finished)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def on_finished(self, output):
        self.progress.setValue(100)
        self.status_label.setText("完成")
        QMessageBox.information(self, "完成", f"分析完成, 已输出: {output}")

    def on_failed(self, msg):
        self.progress.setValue(0)
        self.status_label.setText("失败")
        QMessageBox.critical(self, "失败", msg)
