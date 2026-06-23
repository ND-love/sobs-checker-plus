from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QLabel, QMessageBox, QAbstractItemView, QDialog,
    QFormLayout, QLineEdit, QTextEdit, QMenu, QInputDialog
)


# -------------------------
# Details dialog
# -------------------------
class ComponentDetailsDialog(QDialog):
    def __init__(self, component_data: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Детали компонента")
        self.resize(720, 420)

        # лёгкий inline-style (не конфликтует с общей темой)
        self.setStyleSheet("""
            QDialog { background: #252526; color: #D4D4D4; }
            QLabel { color: #D4D4D4; }
            QLineEdit {
                background: #1E1E1E; border: 1px solid #333;
                padding: 6px; border-radius: 4px; color: #D4D4D4;
            }
            QTextEdit {
                background: #1E1E1E; border: 1px solid #333;
                padding: 8px; border-radius: 4px; color: #D4D4D4;
                font-family: Consolas;
            }
            QPushButton {
                background: #0E639C; border: 1px solid #0E639C;
                padding: 8px 12px; border-radius: 6px; color: white;
            }
            QPushButton:hover { background: #1177BB; border-color: #1177BB; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.setFormAlignment(Qt.AlignTop)

        def add_row(label: str, value: Any):
            le = QLineEdit("" if value is None else str(value))
            le.setReadOnly(True)
            form.addRow(QLabel(label), le)

        add_row("Название:", component_data.get("name", ""))
        add_row("Версия:", component_data.get("version", ""))
        add_row("PURL:", component_data.get("purl", "-"))

        # лицензия (как видим в таблице)
        lic_str = "Unknown"
        lics = component_data.get("licenses", []) or []
        if lics:
            try:
                lic = lics[0].get("license", {}) or {}
                lic_str = lic.get("id") or lic.get("name") or "Unknown"
            except Exception:
                pass
        add_row("Лицензия:", lic_str)

        layout.addLayout(form)

        lbl = QLabel("Хеши и ссылки (source-distribution):")
        lbl.setStyleSheet("font-weight: 600;")
        layout.addWidget(lbl)

        hashes_text = QTextEdit()
        hashes_text.setReadOnly(True)

        report: list[str] = []
        refs = component_data.get("externalReferences", []) or []
        for ref in refs:
            if ref.get("type") == "source-distribution":
                url = ref.get("url", "No URL")
                report.append(f"URL: {url}")
                hashes = ref.get("hashes", None)
                if isinstance(hashes, list) and hashes:
                    for h in hashes:
                        alg = h.get("alg", "?")
                        val = h.get("content", "")
                        report.append(f"  └─ {alg}: {val}")
                else:
                    report.append("  └─ [Нет хеша]")
                report.append("-" * 46)

        if not report:
            report.append("Нет ссылок externalReferences типа source-distribution.")

        hashes_text.setText("\n".join(report))
        layout.addWidget(hashes_text, 1)

        btn_close = QPushButton("Закрыть")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, 0, Qt.AlignRight)


# -------------------------
# Status helpers
# -------------------------
@dataclass
class _GostPresence:
    has_attack: bool
    has_security: bool

    @property
    def ok(self) -> bool:
        return self.has_attack and self.has_security


class EditorTab(QWidget):
    # columns
    COL_STATUS = 0
    COL_NAME = 1
    COL_VERSION = 2
    COL_ATTACK = 3
    COL_SECURITY = 4
    COL_HASH = 5
    COL_LICENSE = 6

    def __init__(self, parent=None):
        super().__init__(parent)

        # будет назначено из MainWindow: self.editor.main_window = self
        self.main_window = None

        self._raw_components: list[dict] = []
        self._presence: list[_GostPresence] = []
        self._dirty_rows: set[int] = set()
        self._is_loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # ---- toolbar ----
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)

        self.autofill_btn = QPushButton("Исправить ГОСТ")
        self.autofill_btn.setCursor(Qt.PointingHandCursor)
        self.autofill_btn.setFixedHeight(34)
        self.autofill_btn.setEnabled(False)
        self.autofill_btn.clicked.connect(self.autofill_gost)
        toolbar.addWidget(self.autofill_btn)

        self.hash_btn = QPushButton("Скачать хеши")
        self.hash_btn.setCursor(Qt.PointingHandCursor)
        self.hash_btn.setFixedHeight(34)
        self.hash_btn.setEnabled(False)
        toolbar.addWidget(self.hash_btn)

        self.add_btn = QPushButton("Добавить")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.setFixedHeight(34)
        self.add_btn.setEnabled(False)
        self.add_btn.clicked.connect(self.add_component)
        toolbar.addWidget(self.add_btn)

        self.del_btn = QPushButton("Удалить")
        self.del_btn.setCursor(Qt.PointingHandCursor)
        self.del_btn.setFixedHeight(34)
        self.del_btn.setEnabled(False)
        self.del_btn.clicked.connect(self.delete_selected_component)
        toolbar.addWidget(self.del_btn)


        toolbar.addStretch()

        self.hint = QLabel("ПКМ по строке → «Показать в JSON». Двойной клик → детали.")
        self.hint.setStyleSheet("color: #808080;")
        toolbar.addWidget(self.hint)

        root.addLayout(toolbar)

        # ---- table ----
        self.table = QTableWidget()
        self.table.setStyleSheet("""
        QTableWidget::item:selected {
            background-color: rgba(255, 214, 102, 55);
            color: #D4D4D4;
        }
        QTableWidget::item:selected:active {
            background-color: rgba(255, 214, 102, 55);
        }
        QTableWidget::item:focus {
            outline: none;
        }
        """)

        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([
            "СТАТУС", "НАЗВАНИЕ", "ВЕРСИЯ", "ATTACK", "SECURITY", "HASH", "LICENSE"
        ])
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(False)

        # выбор строк
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setFocusPolicy(Qt.NoFocus)

        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(self.COL_STATUS, QHeaderView.Fixed)
        header.setSectionResizeMode(self.COL_HASH, QHeaderView.Fixed)
        header.setSectionResizeMode(self.COL_LICENSE, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(self.COL_VERSION, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(self.COL_ATTACK, QHeaderView.Fixed)
        header.setSectionResizeMode(self.COL_SECURITY, QHeaderView.Fixed)
        header.setSectionResizeMode(self.COL_NAME, QHeaderView.Stretch)

        self.table.setColumnWidth(self.COL_STATUS, 100)
        self.table.setColumnWidth(self.COL_HASH, 100)
        self.table.setColumnWidth(self.COL_ATTACK, 70)
        self.table.setColumnWidth(self.COL_SECURITY, 90)

        # signals
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(self.open_details)
        self.table.itemSelectionChanged.connect(self._update_delete_enabled)

        # context menu
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._open_context_menu)

        root.addWidget(self.table, 1)

    # -------------------------
    # Public API used by MainWindow
    # -------------------------
    def load_data(self, data: dict):
        comps = (data or {}).get("components", []) or []
        self._raw_components = comps
        self._presence = []
        self._dirty_rows.clear()

        self._is_loading = True
        self.table.setRowCount(len(comps))

        for row, comp in enumerate(comps):
            name = str(comp.get("name", ""))
            version = str(comp.get("version", ""))

            props = comp.get("properties", []) or []
            attack_val = next((p.get("value") for p in props if p.get("name") == "GOST:attack_surface"), None)
            sec_val = next((p.get("value") for p in props if p.get("name") == "GOST:security_function"), None)

            # наличия свойств (важно для статуса Missing/OK)
            pres = _GostPresence(has_attack=(attack_val is not None), has_security=(sec_val is not None))
            self._presence.append(pres)

            # hash presence
            has_hash = False
            refs = comp.get("externalReferences", []) or []
            for ref in refs:
                if ref.get("type") == "source-distribution":
                    hashes = ref.get("hashes")
                    if isinstance(hashes, list) and len(hashes) > 0:
                        has_hash = True
                        break

            # license
            lic_str = "Unknown"
            lics = comp.get("licenses", []) or []
            if lics:
                try:
                    lic = lics[0].get("license", {}) or {}
                    lic_str = lic.get("id") or lic.get("name") or "Unknown"
                except Exception:
                    pass

            # status cell
            self._set_text_item(row, self.COL_STATUS, "", align=Qt.AlignCenter)

            # main cells
            self._set_text_item(row, self.COL_NAME, name)
            self._set_text_item(row, self.COL_VERSION, version)

            # checkboxes: checked only if value == "yes"
            chk_attack = QTableWidgetItem()
            chk_attack.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk_attack.setCheckState(Qt.Checked if attack_val == "yes" else Qt.Unchecked)
            self.table.setItem(row, self.COL_ATTACK, chk_attack)

            chk_sec = QTableWidgetItem()
            chk_sec.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk_sec.setCheckState(Qt.Checked if sec_val == "yes" else Qt.Unchecked)
            self.table.setItem(row, self.COL_SECURITY, chk_sec)

            # hash cell
            self._set_text_item(row, self.COL_HASH, "Added" if has_hash else "Missing", align=Qt.AlignCenter)
            self._paint_hash_cell(row, "done" if has_hash else "missing")

            # license cell
            self._set_text_item(row, self.COL_LICENSE, lic_str, align=Qt.AlignCenter)
            self._paint_license_cell(row, lic_str)

            # status refresh
            self._refresh_status(row)

        self._is_loading = False

        # buttons availability
        has_any = len(comps) > 0
        missing_count = sum(1 for p in self._presence if not p.ok)
        self.autofill_btn.setEnabled(missing_count > 0)
        self.autofill_btn.setText(f"Исправить ГОСТ ({missing_count})" if missing_count else "Исправить ГОСТ")
        self.hash_btn.setEnabled(has_any)
        self.add_btn.setEnabled(has_any)
        self.del_btn.setEnabled(False)


    def get_updated_properties(self, original_props: list[dict], row: int) -> list[dict]:
        """
        MainWindow вызывает это при сохранении.
        Мы гарантируем, что GOST:* будут присутствовать всегда (yes/no).
        """
        # текущие состояния чекбоксов
        is_att = self.table.item(row, self.COL_ATTACK).checkState() == Qt.Checked
        is_sec = self.table.item(row, self.COL_SECURITY).checkState() == Qt.Checked

        # удаляем старые GOST:* и оставляем прочие
        kept = []
        for p in (original_props or []):
            n = p.get("name")
            if n in ("GOST:attack_surface", "GOST:security_function"):
                continue
            kept.append(p)

        kept.append({"name": "GOST:attack_surface", "value": "yes" if is_att else "no"})
        kept.append({"name": "GOST:security_function", "value": "yes" if is_sec else "no"})
        return kept

    def update_hash_status(self, row: int, status: str, hash_val: str = ""):
        if row < 0 or row >= self.table.rowCount():
            return

        item = self.table.item(row, self.COL_HASH)
        if not item:
            return

        s = (status or "").strip().lower()

        if s in ("done", "added", "ok", "success"):
            item.setText("Added")
            tooltip = ""
            if isinstance(hash_val, list):
                tooltip = "\n".join(f"{h.get('alg','?')}: {h.get('content','')}" for h in hash_val)
            else:
                tooltip = str(hash_val) if hash_val else ""
            item.setToolTip(tooltip)
            self._paint_hash_cell(row, "done")
            return

        if s in ("exist", "exists", "already"):
            # хеш уже был — не считаем это ошибкой
            item.setText("Added")
            item.setToolTip("Хеш уже был в файле — не изменяли.")
            self._paint_hash_cell(row, "done")
            return

        if s in ("no_url", "no url", "no-url"):
            item.setText("No URL")
            item.setToolTip("Нет source-distribution URL")
            self._paint_hash_cell(row, "no_url")
            return

        if s in ("error", "fail", "failed"):
            item.setText("Error")
            item.setToolTip("Ошибка скачивания/хеширования")
            self._paint_hash_cell(row, "error")
            return

        # fallback
        item.setText(status)
        item.setToolTip(status)
        self._paint_hash_cell(row, "missing")



    # -------------------------
    # UI actions
    # -------------------------
    def open_details(self, row: int, col: int = 0):
        if row < 0 or row >= len(self._raw_components):
            return
        dlg = ComponentDetailsDialog(self._raw_components[row], parent=self)
        dlg.exec()

    def autofill_gost(self):
        """
        Визуально: помечаем строки как Edited.
        Логика фикса: считаем, что properties будут добавлены при сохранении (value будет 'no' если чекбокс не включен).
        """
        if self.table.rowCount() == 0:
            return

        fixed = 0
        for row in range(self.table.rowCount()):
            pres = self._presence[row]
            if pres.ok:
                continue

            # помечаем как "теперь будет OK по наличию свойств" (при сохранении)
            self._presence[row] = _GostPresence(True, True)
            self._dirty_rows.add(row)
            self._refresh_status(row)
            fixed += 1

        QMessageBox.information(self, "Готово", f"Помечено строк: {fixed}\nНажми «Сохранить», чтобы записать изменения в файл.")

    def _update_delete_enabled(self):
        self.del_btn.setEnabled(len(self.table.selectionModel().selectedRows()) > 0)

    def add_component(self):
        if not self.main_window or not self.main_window.current_json_data:
            return

        name, ok = QInputDialog.getText(self, "Добавить компонент", "Название (name):")
        if not ok or not name.strip():
            return

        version, ok = QInputDialog.getText(self, "Добавить компонент", "Версия (version):")
        if not ok:
            return

        ctype, ok = QInputDialog.getItem(
            self, "Добавить компонент", "Тип (type):",
            ["library", "application", "framework", "container", "operating-system"], 0, False
        )
        if not ok:
            return

        url, ok = QInputDialog.getText(self, "Добавить компонент", "Source URL (optional):")
        if not ok:
            return

        new_comp = {
            "type": ctype,
            "name": name.strip(),
            "version": version.strip(),
            "properties": [
                {"name": "GOST:attack_surface", "value": "no"},
                {"name": "GOST:security_function", "value": "no"},
            ]
        }

        if url.strip():
            new_comp["externalReferences"] = [{
                "type": "source-distribution",
                "url": url.strip()
            }]

        data = self.main_window.current_json_data
        data.setdefault("components", []).append(new_comp)

        # обновить все вкладки
        self.main_window.current_json_data = data
        self.load_data(data)
        try:
            self.main_window.json_editor.load_data(data)
        except Exception:
            pass

    def delete_selected_component(self):
        if not self.main_window or not self.main_window.current_json_data:
            return

        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()

        # --- красиво показываем что удаляем ---
        name_item = self.table.item(row, self.COL_NAME)
        ver_item = self.table.item(row, self.COL_VERSION)

        name = name_item.text() if name_item else f"#{row}"
        version = ver_item.text() if ver_item else ""

        # purl (если есть в raw_components)
        purl = ""
        if 0 <= row < len(self._raw_components):
            purl = self._raw_components[row].get("purl", "") or ""

        pretty = name
        if version:
            pretty += f"  ({version})"
        details = []
        if purl:
            details.append(f"PURL: {purl}")
        details.append(f"Индекс: {row}")

        msg = f"Удалить компонент:\n\n{pretty}\n"
        if details:
            msg += "\n" + "\n".join(details)
        msg += "\n\nЭто действие можно отменить только без сохранения."

        resp = QMessageBox.question(
            self,
            "Удалить компонент",
            msg,
            QMessageBox.Yes | QMessageBox.No
        )

        if resp != QMessageBox.Yes:
            return

        comps = self.main_window.current_json_data.get("components", [])
        if 0 <= row < len(comps):
            comps.pop(row)

        data = self.main_window.current_json_data
        data["components"] = comps

        self.main_window.current_json_data = data
        self.load_data(data)
        try:
            self.main_window.json_editor.load_data(data)
        except Exception:
            pass


    # -------------------------
    # Context menu
    # -------------------------
    def _open_context_menu(self, pos):
        row = self.table.rowAt(pos.y())
        if row < 0:
            return

        menu = QMenu(self)

        act_json = menu.addAction("🧾 Показать в JSON")
        act_json.setEnabled(self.main_window is not None)
        act_json.triggered.connect(lambda: self.main_window and self.main_window.show_component_in_json(row))

        menu.addSeparator()

        act_details = menu.addAction("🔍 Посмотреть детали и хеш")
        act_details.triggered.connect(lambda: self.open_details(row, 0))

        menu.exec(self.table.viewport().mapToGlobal(pos))

    # -------------------------
    # Internal helpers
    # -------------------------
    def _set_text_item(self, row: int, col: int, text: str, align=Qt.AlignLeft):
        item = QTableWidgetItem(text)
        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        item.setTextAlignment(align)
        self.table.setItem(row, col, item)

    def _paint_hash_cell(self, row: int, status: str):
        item = self.table.item(row, self.COL_HASH)
        if not item:
            return
        if status == "done":
            item.setForeground(QBrush(QColor("#7BD88F")))
        elif status == "error":
            item.setForeground(QBrush(QColor("#FF5D5D")))
        elif status == "no_url":
            item.setForeground(QBrush(QColor("#FFC107")))
        elif status == "missing":
            item.setForeground(QBrush(QColor("#FF5D5D")))
        else:
            item.setForeground(QBrush(QColor("#D4D4D4")))

    def _paint_license_cell(self, row: int, lic_str: str):
        item = self.table.item(row, self.COL_LICENSE)
        if not item:
            return
        if lic_str and lic_str != "Unknown":
            item.setForeground(QBrush(QColor("#7BD88F")))
        else:
            item.setForeground(QBrush(QColor("#FFC107")))

    def _on_item_changed(self, item: QTableWidgetItem):
        if self._is_loading:
            return

        if item.column() in (self.COL_ATTACK, self.COL_SECURITY):
            row = item.row()
            if row < 0:
                return

            # если пользователь тронул чекбокс — это "Edited"
            self._dirty_rows.add(row)

            # после изменения чекбокса свойства точно будут существовать (при сохранении)
            pres = self._presence[row]
            if item.column() == self.COL_ATTACK:
                pres = _GostPresence(True, pres.has_security)
            else:
                pres = _GostPresence(pres.has_attack, True)
            self._presence[row] = pres

            self._refresh_status(row)

    def _refresh_status(self, row: int):
        if row < 0 or row >= self.table.rowCount():
            return

        pres = self._presence[row] if row < len(self._presence) else _GostPresence(False, False)
        dirty = row in self._dirty_rows

        item = self.table.item(row, self.COL_STATUS)
        if not item:
            return

        if dirty:
            item.setText("● Edited")
            item.setForeground(QBrush(QColor("#79B8FF")))
        elif pres.ok:
            item.setText("● OK")
            item.setForeground(QBrush(QColor("#7BD88F")))
        else:
            item.setText("● Missing")
            item.setForeground(QBrush(QColor("#FF5D5D")))
