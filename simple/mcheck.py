import sys
from PySide6 import QtWidgets
from PySide6.QtWidgets import QButtonGroup


class MultiSelectCheckBox(QtWidgets.QDialog):
    def __init__(self):
        super(MultiSelectCheckBox, self).__init__()

        self.checkbox_widgets = []
        self.checked_indices = []

        layout = QtWidgets.QVBoxLayout(self)
        self.qulity_type = QButtonGroup(self)
        self.qulity_type.setExclusive(False)
        # Create checkboxes
        for i in range(10):
            checkbox = QtWidgets.QCheckBox(f"Checkbox {i + 1}")
            self.qulity_type.addButton(checkbox,i)
            checkbox.setChecked(True)  # Set one or more checkboxes to checked by default
            layout.addWidget(checkbox)
            self.checkbox_widgets.append(checkbox)

        # Create button box
        button_box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok |
                                                QtWidgets.QDialogButtonBox.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

    def get_checked_indices(self):
        for btn in self.qulity_type.buttons():
            if btn.isChecked():
                self.checked_indices.append(self.qulity_type.id(btn))
        return self.checked_indices


if __name__ == '__main__':
    app = QtWidgets.QApplication(sys.argv)
    dialog = MultiSelectCheckBox()
    dialog.exec_()
    checked_indices = dialog.get_checked_indices()
    print(checked_indices)