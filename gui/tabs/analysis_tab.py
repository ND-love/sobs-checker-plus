from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QScrollArea, QFrame, QPushButton
)
from PySide6.QtCore import Qt, Signal
import re


class StatBox(QFrame):
    """Плашка со статистикой (слева цветная полоска)."""
    def __init__(self, label: str, value: str, color: str = "#007ACC"):
        super().__init__()
        self.setStyleSheet(f"""
            QFrame {{
                background-color: #252526;
                border: 1px solid #3E3E42;
                border-left: 4px solid {color};
                border-radius: 4px;
            }}
            QLabel {{ border: none; }}
        """)
        l = QVBoxLayout(self)
        l.setContentsMargins(12, 10, 12, 10)
        l.setSpacing(4)

        val_lbl = QLabel(str(value))
        val_lbl.setStyleSheet(f"font-size: 18pt; font-weight: bold; color: {color};")
        l.addWidget(val_lbl)

        txt_lbl = QLabel(label)
        txt_lbl.setStyleSheet("color: #AAA; font-size: 9pt;")
        l.addWidget(txt_lbl)


class ClickableCard(QFrame):
    """Карточка, по которой можно кликнуть (всё тело кликабельное)."""
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class AnalysisTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        # ✅ будет назначено из MainWindow:
        # self.analysis.main_window = self
        self.main_window = None

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(20, 20, 20, 20)
        self.layout.setSpacing(10)

        # --- Сводка (Dashboard) ---
        self.stats_layout = QHBoxLayout()
        self.stats_layout.setSpacing(10)
        self.layout.addLayout(self.stats_layout)

        # --- Заголовок списка ---
        header = QLabel("Детализированный отчет")
        header.setStyleSheet("font-size: 11pt; font-weight: bold; margin-top: 12px; margin-bottom: 6px;")
        self.layout.addWidget(header)

        # --- Область скролла ---
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        self.cards_container = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setAlignment(Qt.AlignTop)
        self.cards_layout.setSpacing(10)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)

        scroll.setWidget(self.cards_container)
        self.layout.addWidget(scroll)

        self.set_empty_state()

    def set_empty_state(self):
        self._clear_layout(self.stats_layout)
        self._clear_layout(self.cards_layout)

        self.stats_layout.addWidget(StatBox("Статус", "Ожидание", "#555"))
        self.stats_layout.addStretch()

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

    # ---------------------------
    # Public API
    # ---------------------------
    def update_analysis(self, raw_log: str):
        """Обновляет дашборд и карточки ошибок по сырому выводу sbom-checker."""
        self._clear_layout(self.cards_layout)
        self._clear_layout(self.stats_layout)

        raw_log = raw_log or ""
        issues = []

        # --- CRASH детект ---
        if ("Traceback (most recent call last)" in raw_log) or ("ModuleNotFoundError" in raw_log):
            issues.append({
                "type": "CRASH",
                "title": "Критическая ошибка запуска",
                "desc": "Скрипт аварийно завершил работу. Проверь вкладку «Журнал» (обычно не хватает библиотек).",
                "raw": raw_log
            })

        # --- Парсинг стандартных ошибок ---
        # sbom-checker часто печатает блоки, разделённые линией
        blocks = raw_log.split("-" * 50)
        if len(blocks) < 2:
            blocks = [raw_log]

        for block in blocks:
            text = block.strip()
            if not text:
                continue

            # 1) Отсутствуют hashes
            if "ERROR: 'hashes'" in text:
                url = re.search(r"'url':\s*'([^']+)'", text)
                u = url.group(1) if url else "N/A"
                issues.append({
                    "type": "CRITICAL",
                    "title": "Отсутствует хеш-сумма",
                    "desc": f"Компонент: {u}. Требуется вычислить хеш (ГОСТ/или SHA).",
                    "raw": text
                })
                continue

            # 2) Отсутствуют licenses (если такое бывает)
            if "ERROR: 'licenses'" in text:
                issues.append({
                    "type": "CRITICAL",
                    "title": "Отсутствует лицензия",
                    "desc": "В компоненте отсутствует поле licenses (требования ФСТЭК/ГОСТ).",
                    "raw": text
                })
                continue

            # 3) ГОСТ-поля не заполнены (схема/валидатор)
            if "does not contain items matching" in text and "GOST" in text:
                issues.append({
                    "type": "FORMAT",
                    "title": "Незаполненные поля ГОСТ",
                    "desc": "Отсутствуют флаги attack_surface или security_function.",
                    "raw": text
                })
                continue

            # 4) Git/сеть
            if ("fatal:" in text) or ("repository" in text) or ("could not resolve host" in text.lower()):
                issues.append({
                    "type": "NETWORK",
                    "title": "Ошибка Git/Сети",
                    "desc": text.splitlines()[0][:180],
                    "raw": text
                })
                continue

        # --- Статистика ---
        err_count = len([x for x in issues if x["type"] in ("CRITICAL", "FORMAT", "CRASH")])
        warn_count = len([x for x in issues if x["type"] == "NETWORK"])

        if err_count == 0 and warn_count == 0:
            if not raw_log.strip():
                self.stats_layout.addWidget(StatBox("Результат", "НЕТ ДАННЫХ", "#FFC107"))
            else:
                self.stats_layout.addWidget(StatBox("Результат", "УСПЕХ", "#4CAF50"))
        else:
            self.stats_layout.addWidget(StatBox("Ошибки", str(err_count), "#F44336"))
            if warn_count > 0:
                self.stats_layout.addWidget(StatBox("Предупреждения", str(warn_count), "#FFC107"))

        self.stats_layout.addStretch()

        # --- Карточки ---
        if not issues:
            # если нет issues — покажем одну "пустую" карточку
            self.cards_layout.addWidget(self._make_info_card(
                title="Ошибок не найдено",
                desc="Если ожидались ошибки — проверь вкладку «Журнал» или параметры запуска."
            ))
            return

        for issue in issues:
            self.cards_layout.addWidget(self._make_issue_card(issue))

    # ---------------------------
    # Internal: open in JSON
    # ---------------------------
    def _open_issue_in_json(self, issue: dict):
        """
        Вызывается по кнопке/клику карточки.
        Передаёт raw-текст в MainWindow.show_error_in_json(raw).
        """
        if not self.main_window:
            return

        raw = issue.get("raw") or f"{issue.get('title','')}\n{issue.get('desc','')}"
        fn = getattr(self.main_window, "show_error_in_json", None)
        if callable(fn):
            fn(raw)
            return

        # fallback: просто открыть вкладку JSON, если метода нет
        try:
            self.main_window.tabs.setCurrentIndex(1)
        except Exception:
            pass

    # ---------------------------
    # Card builders
    # ---------------------------
    def _make_info_card(self, title: str, desc: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet("""
            QFrame {
                background-color: #252526;
                border: 1px solid #333;
                border-left: 4px solid #4CAF50;
            }
        """)
        l = QVBoxLayout(card)
        l.setContentsMargins(14, 12, 14, 12)
        l.setSpacing(8)

        t = QLabel(title)
        t.setStyleSheet("font-weight: bold; font-size: 11pt; color: white;")
        l.addWidget(t)

        d = QLabel(desc)
        d.setWordWrap(True)
        d.setStyleSheet("color: #BBB;")
        l.addWidget(d)

        return card

    def _make_issue_card(self, issue: dict) -> ClickableCard:
        card = ClickableCard()

        is_error = issue["type"] in ("CRITICAL", "FORMAT", "CRASH")
        color = "#F44336" if is_error else "#FFC107"

        card.setStyleSheet(f"""
            QFrame {{
                background-color: #252526;
                border: 1px solid #333;
                border-left: 4px solid {color};
            }}
        """)

        l = QVBoxLayout(card)
        l.setContentsMargins(14, 12, 14, 12)
        l.setSpacing(8)

        # Верхняя строка: тип + кнопка
        row1 = QHBoxLayout()
        row1.setSpacing(10)

        type_lbl = QLabel(issue["type"])
        type_lbl.setStyleSheet(f"color: {color}; font-weight: bold; font-size: 8pt;")
        row1.addWidget(type_lbl)
        row1.addStretch()

        btn_json = QPushButton("В JSON")
        btn_json.setCursor(Qt.PointingHandCursor)
        btn_json.setFixedHeight(28)
        btn_json.setEnabled(self.main_window is not None)
        btn_json.clicked.connect(lambda _, iss=issue: self._open_issue_in_json(iss))
        row1.addWidget(btn_json)

        l.addLayout(row1)

        title = QLabel(issue.get("title", "Ошибка"))
        title.setStyleSheet("font-weight: bold; font-size: 11pt; color: white;")
        l.addWidget(title)

        desc = QLabel(issue.get("desc", ""))
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #BBB;")
        l.addWidget(desc)

        # Доп. строка: подсказка, что карточка кликабельна
        hint = QLabel("Нажми «В JSON» или кликни по карточке, чтобы перейти к месту в файле.")
        hint.setStyleSheet("color: #777; font-size: 8pt;")
        l.addWidget(hint)

        # клик по карточке = то же что кнопка
        card.clicked.connect(lambda: self._open_issue_in_json(issue))

        return card
