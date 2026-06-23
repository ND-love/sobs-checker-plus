import sys
import os
import json
import ctypes
import re
import html
from pathlib import Path

from PySide6.QtCore import (
    QProcess, Qt, QTimer, QPropertyAnimation, QEasingCurve
)
from PySide6.QtGui import QTextCursor, QColor
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QLineEdit, QMessageBox,
    QProgressBar, QPushButton, QTabWidget, QVBoxLayout, QWidget, QMainWindow
)

from gui.tabs.analysis_tab import AnalysisTab
from gui.tabs.editor_tab import EditorTab
from gui.tabs.log_tab import LogTab
from gui.tabs.json_tab import JsonTab
from gui.hash_worker import HashWorker, HAS_GOST


def set_dark_title_bar(window):
    """Windows 10/11 dark title bar."""
    try:
        if sys.platform != "win32":
            return
        hwnd = int(window.winId())
        value = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SBoM Security Studio")
        self.resize(1300, 900)

        # --- data/state ---
        self.current_json_data = None
        self.raw_log_buffer = ""

        # hashing
        self.hash_worker = None
        self._progress_anim = None

        # process stop helper
        self._kill_timer = QTimer(self)
        self._kill_timer.setSingleShot(True)
        self._kill_timer.timeout.connect(self._kill_process_if_running)

        # project paths
        self.project_root = Path(__file__).resolve().parents[1]
        self.checker_script = self.project_root / "core" / "sbom-checker.py"

        # --- UI ---
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("Header")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(16, 14, 16, 14)
        h_layout.setSpacing(10)

        self.file_path_input = QLineEdit()
        self.file_path_input.setPlaceholderText("Выберите файл SBOM (.json)...")
        self.file_path_input.setReadOnly(True)
        self.file_path_input.setMinimumHeight(36)
        h_layout.addWidget(self.file_path_input, 1)

        self.browse_btn = QPushButton("Обзор")
        self.browse_btn.setMinimumHeight(36)
        self.browse_btn.clicked.connect(self.browse_file)
        h_layout.addWidget(self.browse_btn)

        self.save_btn = QPushButton("Сохранить")
        self.save_btn.setMinimumHeight(36)
        self.save_btn.clicked.connect(self.save_json)
        self.save_btn.setEnabled(False)
        h_layout.addWidget(self.save_btn)

        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setFixedWidth(1)
        sep.setStyleSheet("background-color: #2D2D2D; margin: 0 8px;")
        h_layout.addWidget(sep)

        self.run_btn = QPushButton("Запустить проверку")
        self.run_btn.setProperty("class", "primary")
        self.run_btn.setMinimumHeight(36)
        self.run_btn.setMinimumWidth(180)
        self.run_btn.clicked.connect(self.run_checker)
        h_layout.addWidget(self.run_btn)

        self.stop_btn = QPushButton("Стоп")
        self.stop_btn.setProperty("class", "danger")
        self.stop_btn.setMinimumHeight(36)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop_current_task)
        h_layout.addWidget(self.stop_btn)

        main_layout.addWidget(header)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(2)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        self.progress_bar.setRange(0, 0)
        main_layout.addWidget(self.progress_bar)

        # tabs
        self.tabs = QTabWidget()
        self.editor = EditorTab()
        self.json_editor = JsonTab()
        self.analysis = AnalysisTab()
        self.logs = LogTab()

        # give tabs access to MainWindow (for "-> JSON")
        self.editor.main_window = self
        self.json_editor.main_window = self
        self.analysis.main_window = self

        self.tabs.addTab(self.editor, "Компоненты")
        self.tabs.addTab(self.json_editor, "Исходный код (JSON)")
        self.tabs.addTab(self.analysis, "Анализ")
        self.tabs.addTab(self.logs, "Журнал")
        main_layout.addWidget(self.tabs)

        # hash button from EditorTab
        self.editor.hash_btn.clicked.connect(self.start_hashing)

        # --- checker process ---
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(self.project_root))
        self.process.readyReadStandardOutput.connect(self.handle_stdout)
        self.process.readyReadStandardError.connect(self.handle_stderr)
        self.process.finished.connect(self.process_finished)

    def showEvent(self, event):
        set_dark_title_bar(self)
        super().showEvent(event)

    # ----------------- utils -----------------
    def _append_log_line(self, line: str, color: str):
        # preserve leading spaces/tabs a bit nicer
        safe = html.escape(line)
        safe = safe.replace("\t", "    ")
        # keep leading spaces
        m = re.match(r"^[ ]+", safe)
        if m:
            lead = m.group(0)
            safe = safe.replace(lead, "&nbsp;" * len(lead), 1)
        self.logs.append_html(f"<span style='color:{color}'>{safe}</span>")

    def _set_busy(self, busy: bool, mode: str = ""):
        # mode: "check" | "hash" | ""
        self.stop_btn.setEnabled(busy)
        if mode == "check":
            self.run_btn.setEnabled(not busy)
            self.run_btn.setText("Проверка..." if busy else "Запустить проверку")
        else:
            self.run_btn.setEnabled(True)
            self.run_btn.setText("Запустить проверку")

        # keep save/browse usable, но можно отключать если хочешь
        # self.browse_btn.setEnabled(not busy)
        # self.save_btn.setEnabled(not busy and bool(self.current_json_data))

    # ----------------- file logic -----------------
    def browse_file(self):
        f, _ = QFileDialog.getOpenFileName(self, "Открыть", "", "JSON (*.json)")
        if f:
            self.file_path_input.setText(f)
            self.load_json(f)

    def load_json(self, path: str):
        try:
            with open(path, "r", encoding="utf-8") as f:
                self.current_json_data = json.load(f)

            self.editor.load_data(self.current_json_data)
            self.json_editor.load_data(self.current_json_data)

            self.save_btn.setEnabled(True)
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось открыть файл:\n{e}")

    def save_json(self):
        if not self.current_json_data:
            return

        comps = self.current_json_data.get("components", [])
        for row in range(self.editor.table.rowCount()):
            if row < len(comps):
                original = comps[row].get("properties", [])
                comps[row]["properties"] = self.editor.get_updated_properties(original, row)

        try:
            path = self.file_path_input.text()
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.current_json_data, f, indent=4, ensure_ascii=False)

            self.load_json(path)
            QMessageBox.information(self, "Успех", "Файл успешно сохранен.")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось сохранить:\n{e}")

    # ----------------- hashing -----------------
    def start_hashing(self):
        if not self.current_json_data:
            return

        comps = self.current_json_data.get("components", [])

        self.editor.hash_btn.setEnabled(False)
        self.editor.hash_btn.setText("Скачивание...")
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, len(comps))
        self.progress_bar.setValue(0)

        self.logs.log_output_clear()
        self.logs.append_html("<span style='color:#79B8FF'>--- Запуск скачивания хешей ---</span>")

        self._set_busy(True, mode="hash")

        self.hash_worker = HashWorker(comps)
        # progress = Signal(int,int) -> берем первый аргумент и анимируем
        self.hash_worker.progress.connect(self._on_hash_progress_smooth)
        self.hash_worker.component_finished.connect(self.on_hash_computed)
        self.hash_worker.log_message.connect(self.on_worker_log)
        self.hash_worker.finished.connect(self.on_hashing_finished)
        self.hash_worker.start()

    def _on_hash_progress_smooth(self, value: int, total: int = 0):
        # total может прилетать вторым аргументом (у тебя он есть), но нам он не нужен
        if self._progress_anim is not None:
            try:
                self._progress_anim.stop()
            except Exception:
                pass

        start = self.progress_bar.value()
        end = int(value)

        if end <= start:
            self.progress_bar.setValue(end)
            return

        anim = QPropertyAnimation(self.progress_bar, b"value", self)
        anim.setDuration(140)  # 120-200 — на вкус
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start()

        self._progress_anim = anim

    def on_hash_computed(self, row: int, status: str, payload):
        # если хеш уже был — вообще не трогаем UI и JSON
        if status == "exist":
            return

        # обновляем UI
        self.editor.update_hash_status(row, status, payload)

        # если успех — payload это list[dict] hashes_out
        if status == "done" and isinstance(payload, list):
            comps = self.current_json_data.get("components", [])
            if row < len(comps):
                refs = comps[row].get("externalReferences", []) or []
                for ref in refs:
                    if ref.get("type") == "source-distribution":
                        ref["hashes"] = payload   # <-- сохраняем как список хешей
                        break

    def on_worker_log(self, level: str, msg: str):
        color = "#79B8FF"
        if level == "SUCCESS":
            color = "#7BD88F"
        elif level == "ERROR":
            color = "#FF5D5D"
        elif level == "WARNING":
            color = "#FFC107"
        self._append_log_line(f"[{level}] {msg}", color)

    def on_hashing_finished(self):
        self.progress_bar.setVisible(False)
        self.editor.hash_btn.setEnabled(True)
        self.editor.hash_btn.setText("Скачать хеши")

        self._set_busy(False, mode="hash")

        # обновим JSON вкладку новыми данными (хеши в памяти)
        try:
            self.json_editor.load_data(self.current_json_data)
        except Exception:
            pass

        QMessageBox.information(
            self,
            "Готово",
            "Скачивание завершено.\nХеши добавлены в память.\nНажмите «Сохранить», чтобы записать их в файл."
        )

    # ----------------- checker process -----------------
    def run_checker(self):
        path = self.file_path_input.text()
        if not path:
            return

        self.logs.log_output_clear()
        self.raw_log_buffer = ""

        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)  # infinite
        self._set_busy(True, mode="check")

        python = sys.executable
        script = str(self.checker_script)
        self.process.start(python, ["-u", script, "--check-vcs", "-v", path])

    def handle_stdout(self):
        data = self.process.readAllStandardOutput().data().decode("utf-8", errors="replace")
        self.raw_log_buffer += data

        for line in data.splitlines():
            if not line:
                continue
            low = line.lower()
            color = "#CCCCCC"
            if "traceback" in low or "modulenotfounderror" in low:
                color = "#FF5D5D"
            elif "error" in low or "fatal" in low:
                color = "#FF5D5D"
            elif "warning" in low:
                color = "#FFC107"
            elif "correct" in low or " ok" in low:
                color = "#7BD88F"
            self._append_log_line(line, color)

    def handle_stderr(self):
        data = self.process.readAllStandardError().data().decode("utf-8", errors="replace")
        self.raw_log_buffer += data
        for line in data.splitlines():
            if not line:
                continue
            self._append_log_line(line, "#FF5D5D")

    def process_finished(self, exit_code: int, exit_status):
        self.progress_bar.setVisible(False)
        self._set_busy(False, mode="check")

        self.analysis.update_analysis(self.raw_log_buffer)

        if "error" in self.raw_log_buffer.lower() or "traceback" in self.raw_log_buffer.lower():
            self.tabs.setCurrentIndex(2)
        else:
            QMessageBox.information(self, "Успех", "Ошибок не найдено!")

    # ----------------- stop -----------------
    def stop_current_task(self):
        # 1) stop hashing if running
        if self.hash_worker is not None and self.hash_worker.isRunning():
            try:
                self.hash_worker.stop()
            except Exception:
                pass
            self._append_log_line("[INFO] Остановка хеширования...", "#79B8FF")
            # UI вернётся в on_hashing_finished()

        # 2) stop checker if running
        if self.process.state() != QProcess.NotRunning:
            self._append_log_line("[INFO] Остановка проверки...", "#79B8FF")
            self.process.terminate()
            self._kill_timer.start(2000)  # если не умрёт — kill

    def _kill_process_if_running(self):
        if self.process.state() != QProcess.NotRunning:
            self._append_log_line("[WARNING] Процесс не завершился — kill()", "#FFC107")
            self.process.kill()

    # ----------------- "go to JSON" helpers -----------------
    def show_component_in_json(self, component_index: int):
        """Перейти в JSON вкладку и подсветить components[index]."""
        if not self.current_json_data:
            return

        comps = self.current_json_data.get("components", [])
        if component_index < 0 or component_index >= len(comps):
            return

        # перейти на вкладку JSON
        self.tabs.setCurrentIndex(1)

        # если JsonTab уже умеет highlight_component — используем
        if hasattr(self.json_editor, "highlight_component"):
            try:
                self.json_editor.highlight_component(component_index)
                return
            except Exception:
                pass

        # fallback: выделим примерно по тексту (работает даже без highlight_component в JsonTab)
        try:
            self._fallback_highlight_component(component_index)
        except Exception:
            pass

    def show_error_in_json(self, error_text: str):
        """Попытка понять компонент по тексту ошибки и подсветить его в JSON."""
        if not error_text:
            return

        # 1) индекс по пути
        m = re.search(r"/components/(\d+)", error_text)
        if not m:
            m = re.search(r"components\[(\d+)\]", error_text)
        if m:
            self.show_component_in_json(int(m.group(1)))
            return

        # 2) по URL (частый кейс у тебя: "Компонент: https://...")
        url_m = re.search(r"(https?://[^\s\]]+)", error_text)
        if url_m and self.current_json_data:
            url = url_m.group(1).strip()
            url = url.strip('"\'')

            # убираем мусор на конце (кавычки/скобки/запятые)
            url = url.rstrip(".,);]}>'\"")
            comps = self.current_json_data.get("components", [])
            for i, comp in enumerate(comps):
                refs = comp.get("externalReferences", []) or []
                for ref in refs:
                    if ref.get("type") == "source-distribution" and ref.get("url") == url:
                        self.show_component_in_json(i)
                        return
            # 2.5) по имени (fallback)
            name_m = re.search(r"\bname\b\s*[:=]\s*\"?([A-Za-z0-9_.\-+]+)\"?", error_text)
            if name_m and self.current_json_data:
                name = name_m.group(1)
                comps = self.current_json_data.get("components", [])
                for i, comp in enumerate(comps):
                    if comp.get("name") == name:
                        self.show_component_in_json(i)
                        return

        # 3) fallback: просто открыть JSON вкладку
        self.tabs.setCurrentIndex(1)

    def _fallback_highlight_component(self, index: int):
        """Грубая подсветка components[index] по текущему тексту редактора JSON."""
        editor = getattr(self.json_editor, "editor", None)
        if editor is None:
            return

        text = editor.toPlainText()
        # найдём components массив
        m = re.search(r'"components"\s*:\s*\[', text)
        if not m:
            return

        i = m.end()
        in_str = False
        esc = False
        brace = 0
        start = None
        spans = []

        while i < len(text):
            ch = text[i]

            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                i += 1
                continue
            else:
                if ch == '"':
                    in_str = True
                    i += 1
                    continue

            if ch == "{":
                if brace == 0:
                    start = i
                brace += 1
            elif ch == "}":
                if brace > 0:
                    brace -= 1
                    if brace == 0 and start is not None:
                        spans.append((start, i + 1))
                        start = None
                        if len(spans) > index:
                            break
            elif ch == "]" and brace == 0:
                break

            i += 1

        if index >= len(spans):
            return

        start, end = spans[index]
        cursor = editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        editor.setTextCursor(cursor)
        editor.centerCursor()

        # подсветка фоном
        try:
            sel = editor.ExtraSelection()
            sel.cursor = cursor
            sel.format.setBackground(QColor(0, 122, 204, 60))
            editor.setExtraSelections([sel])
        except Exception:
            pass


if __name__ == "__main__":
    from gui.styles import apply_pro_theme
    app = QApplication(sys.argv)
    apply_pro_theme(app)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
