from PySide6.QtWidgets import QWidget, QVBoxLayout, QTextEdit, QHBoxLayout, QPushButton, QLabel
from PySide6.QtGui import QTextCursor

class LogTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(15, 15, 15, 15)
        
        # Хедер
        h_layout = QHBoxLayout()
        lbl = QLabel("Консольный вывод")
        lbl.setStyleSheet("font-weight: 700; color: #CFCFCF;")
        h_layout.addWidget(lbl)
        h_layout.addStretch()
        
        self.clear_btn = QPushButton("Очистить")
        self.clear_btn.setProperty("class", "danger")
        self.clear_btn.clicked.connect(self.log_output_clear)
        h_layout.addWidget(self.clear_btn)
        self.layout.addLayout(h_layout)

        # Консоль
        self.log_output = QTextEdit()
        self.log_output.setReadOnly(True)
        
        # --- ИСПРАВЛЕНИЕ: Включаем перенос слов ---
        # Текст будет подстраиваться под ширину окна, горизонтальный скролл исчезнет
        self.log_output.setLineWrapMode(QTextEdit.WidgetWidth)
        
        # Стиль задан в styles.py
        self.layout.addWidget(self.log_output)

    def append_html(self, html):
        self.log_output.append(html)
        # Авто-скролл вниз к новым сообщениям
        self.log_output.moveCursor(QTextCursor.End)

    def log_output_clear(self):
        self.log_output.clear()