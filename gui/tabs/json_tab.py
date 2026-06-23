from __future__ import annotations

import json
import re
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QTextCursor, QTextCharFormat, QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QPlainTextEdit, QHBoxLayout,
    QPushButton, QLabel, QMessageBox, QTextEdit
)


class JsonTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.main_window = None  # будет назначено из MainWindow
        self.current_data: dict | None = None

        self._loading = False
        self._dirty = False

        # диапазоны объектов components[i] в тексте
        self._component_spans: list[tuple[int, int]] = []

        # выделения (component highlight / error highlight)
        self._component_sel = None
        self._error_sel = None

        # debounce для валидации на лету
        self._validate_timer = QTimer(self)
        self._validate_timer.setSingleShot(True)
        self._validate_timer.setInterval(250)
        self._validate_timer.timeout.connect(self._validate_live)

        # ---------------- UI ----------------
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(15, 10, 15, 8)
        toolbar.setSpacing(10)

        self.apply_btn = QPushButton("Применить изменения")
        self.apply_btn.setProperty("class", "primary")
        self.apply_btn.setToolTip("Применить текст в память программы (обновит таблицу компонентов)")
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.apply_text)
        toolbar.addWidget(self.apply_btn)

        self.format_btn = QPushButton("Форматировать")
        self.format_btn.setToolTip("Красиво отформатировать JSON")
        self.format_btn.clicked.connect(self.format_json)
        toolbar.addWidget(self.format_btn)

        toolbar.addStretch()

        self.status_lbl = QLabel("Ожидание данных…")
        self.status_lbl.setStyleSheet("color: #808080;")
        self.status_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        toolbar.addWidget(self.status_lbl)

        self.layout.addLayout(toolbar)

        self.editor = QPlainTextEdit()
        font = QFont("Consolas", 10)
        font.setStyleHint(QFont.Monospace)
        self.editor.setFont(font)
        self.editor.setTabStopDistance(4 * self.editor.fontMetrics().horizontalAdvance(" "))

        # локальный стиль (в духе VS Code)
        self.editor.setStyleSheet("""
            QPlainTextEdit {
                background-color: #1E1E1E;
                color: #D4D4D4;
                border: none;
                padding: 10px;
                selection-background-color: rgba(0, 122, 204, 90);
            }
        """)
        self.layout.addWidget(self.editor, 1)

        self.editor.textChanged.connect(self._on_text_changed)

    # ---------------- Public API ----------------
    def load_data(self, data: dict):
        """Загружает dict в редактор."""
        self._loading = True
        try:
            self.current_data = data
            text = json.dumps(data, indent=4, ensure_ascii=False)
            self.editor.setPlainText(text)
            self._dirty = False
            self.apply_btn.setEnabled(False)

            # пересобираем ranges для подсветки компонентов
            self._component_spans = self._build_component_spans(text)

            self._clear_error_highlight()
            self._set_status_ok("Загружено")
        finally:
            self._loading = False

    def format_json(self):
        """Форматирует текст. Если JSON невалидный — покажет ошибку в статусе + подсветка."""
        raw = self.editor.toPlainText()
        try:
            data = json.loads(raw)
            self._loading = True
            try:
                formatted = json.dumps(data, indent=4, ensure_ascii=False)
                self.editor.setPlainText(formatted)
                self._dirty = True
                self.apply_btn.setEnabled(True)
                self._component_spans = self._build_component_spans(formatted)
                self._clear_error_highlight()
                self._set_status_ok("Отформатировано (не применено)")
            finally:
                self._loading = False
        except json.JSONDecodeError as e:
            self._show_json_error(e)

    def format_and_apply(self):
        raw = self.editor.toPlainText()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            self._show_json_error(e)
            return

        formatted = json.dumps(data, indent=4, ensure_ascii=False)

        self._loading = True
        try:
            self.editor.setPlainText(formatted)
        finally:
            self._loading = False

        # после setPlainText считаем, что изменения есть, и сразу применяем
        self._dirty = True
        self.apply_btn.setEnabled(True)
        self._component_spans = self._build_component_spans(formatted)
        self._clear_error_highlight()

        self.apply_text()


    def apply_text(self):
        """Парсит текст и обновляет данные в MainWindow + перестраивает таблицу компонентов."""
        raw = self.editor.toPlainText()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            self._show_json_error(e)
            return
        except Exception as e:
            self._set_status_err(f"Ошибка: {e}")
            return

        # применяем
        self.current_data = data
        self._dirty = False
        self.apply_btn.setEnabled(False)

        self._clear_error_highlight()
        self._component_spans = self._build_component_spans(self.editor.toPlainText())
        self._set_status_ok("Применено")

        # синхронизация с главным окном/таблицей
        if self.main_window:
            self.main_window.current_json_data = data
            try:
                self.main_window.editor.load_data(data)
            except Exception:
                # если таблица не смогла перестроиться — не валим всё
                pass

    def highlight_component(self, component_index: int, subpath: str | None = None):
        """Подсветить components[component_index] и проскроллить к нему."""
        text = self.editor.toPlainText()

        # если spans пустые — пересоберём
        if not self._component_spans:
            self._component_spans = self._build_component_spans(text)

        if component_index < 0 or component_index >= len(self._component_spans):
            return

        start, end = self._component_spans[component_index]
        self._highlight_range(start, end, QColor(255, 214, 102, 70))  # бледно-желтая
        self._set_status_ok(f"Подсветка компонента: components[{component_index}]")

    # ---------------- Internals ----------------
    def _on_text_changed(self):
        if self._loading:
            return

        self._dirty = True
        self.apply_btn.setEnabled(True)

        # при ручном редактировании — сбрасываем старые spans (пересоберём после debounce)
        self._component_spans = []

        # убираем старую подсветку компонента (чтобы не путала)
        self._clear_component_highlight()

        # запускаем debounce-валидацию
        self._validate_timer.start()

        self.status_lbl.setText("Изменено (не применено)")
        self.status_lbl.setStyleSheet("color: #FFC107;")  # yellow

    def _validate_live(self):
        """Лёгкая валидация на лету: просто JSON parse."""
        raw = self.editor.toPlainText()
        if not raw.strip():
            self._set_status_neutral("Пусто")
            self._clear_error_highlight()
            return

        try:
            json.loads(raw)
            # не пересобираем spans на каждый тик — только если очень нужно.
            self._clear_error_highlight()
            self._set_status_ok("JSON валиден (не применено)" if self._dirty else "JSON валиден")
        except json.JSONDecodeError as e:
            self._show_json_error(e)

    def _show_json_error(self, e: json.JSONDecodeError):
        # позиция ошибки: e.lineno, e.colno
        self._set_status_err(f"JSON ошибка: строка {e.lineno}, столбец {e.colno}: {e.msg}")
        self._highlight_json_error_position(e.lineno, e.colno)

    def _highlight_json_error_position(self, lineno: int, colno: int):
        """Подсветить точку синтаксической ошибки JSON."""
        doc = self.editor.document()
        block = doc.findBlockByNumber(max(0, lineno - 1))
        if not block.isValid():
            return

        pos = block.position() + max(0, colno - 1)
        start = max(block.position(), pos - 1)
        end = min(block.position() + block.length(), pos + 1)

        self._highlight_range(start, end, QColor("#6B1B1B"))  # dark red

    def _highlight_range(self, start: int, end: int, color: QColor):
        """Выделение курсором + extraSelections (мягкая подсветка)."""
        # курсор (видимое выделение)
        cursor = self.editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()

        # extra selection (фон)
        sel = QTextEdit.ExtraSelection()
        fmt = QTextCharFormat()
        fmt.setBackground(color)
        sel.format = fmt

        c = QTextCursor(self.editor.document())
        c.setPosition(start)
        c.setPosition(end, QTextCursor.KeepAnchor)
        sel.cursor = c

        # если это "красное" — считаем ошибкой, иначе подсветкой компонента
        if color.name().lower() == QColor("#6B1B1B").name().lower():
            self._error_sel = sel
        else:
            self._component_sel = sel

        self._apply_selections()

    def _apply_selections(self):
        sels = []
        if self._component_sel is not None:
            sels.append(self._component_sel)
        if self._error_sel is not None:
            sels.append(self._error_sel)
        self.editor.setExtraSelections(sels)

    def _clear_error_highlight(self):
        self._error_sel = None
        self._apply_selections()

    def _clear_component_highlight(self):
        self._component_sel = None
        self._apply_selections()

    def _set_status_ok(self, text: str):
        self.status_lbl.setText(text)
        self.status_lbl.setStyleSheet("color: #7BD88F;")  # green

    def _set_status_err(self, text: str):
        self.status_lbl.setText(text)
        self.status_lbl.setStyleSheet("color: #FF5D5D;")  # red

    def _set_status_neutral(self, text: str):
        self.status_lbl.setText(text)
        self.status_lbl.setStyleSheet("color: #808080;")

    # --------- components spans builder ---------
    def _build_component_spans(self, text: str) -> list[tuple[int, int]]:
        """
        Возвращает список (start, end) позиций в тексте JSON для каждого объекта components[i].
        Работает даже если JSON не идеально отформатирован (сканирование по скобкам).
        """
        key_pos = text.find('"components"')
        if key_pos < 0:
            return []

        arr_start = text.find('[', key_pos)
        if arr_start < 0:
            return []

        # найдём конец массива components по matching ]
        in_str = False
        esc = False
        depth = 0
        arr_end = -1

        for i in range(arr_start, len(text)):
            ch = text[i]
            if esc:
                esc = False
                continue
            if ch == '\\':
                if in_str:
                    esc = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if in_str:
                continue

            if ch == '[':
                depth += 1
            elif ch == ']':
                depth -= 1
                if depth == 0:
                    arr_end = i
                    break

        if arr_end < 0:
            return []

        # внутри массива — ищем объекты { ... } на верхнем уровне массива
        spans: list[tuple[int, int]] = []
        in_str = False
        esc = False
        brace = 0
        obj_start = None

        for i in range(arr_start, arr_end + 1):
            ch = text[i]
            if esc:
                esc = False
                continue
            if ch == '\\':
                if in_str:
                    esc = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if in_str:
                continue

            if ch == '{':
                if brace == 0:
                    obj_start = i
                brace += 1
            elif ch == '}':
                brace -= 1
                if brace == 0 and obj_start is not None:
                    spans.append((obj_start, i + 1))
                    obj_start = None

        return spans
