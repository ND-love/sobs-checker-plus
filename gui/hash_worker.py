import hashlib
import requests
from PySide6.QtCore import QThread, Signal

# --- ЛОГИКА ВЫБОРА КРИПТО-БИБЛИОТЕКИ ---
HAS_GOST = False
GOST_LIB = None

try:
    from gostcrypto import gosthash
    HAS_GOST = True
    GOST_LIB = "gostcrypto"
except ImportError:
    try:
        from pygost import gost34112012256
        HAS_GOST = True
        GOST_LIB = "pygost"
    except ImportError:
        HAS_GOST = False


class HashWorker(QThread):
    # ✅ прогресс одним числом — идеально ложится на QProgressBar.setValue(int)
    progress = Signal(int)
    # payload = object (обычно list[dict] hashes)
    component_finished = Signal(int, str, object)  # row, status, payload
    log_message = Signal(str, str)  # level, message
    finished = Signal()

    def __init__(self, components: list[dict]):
        super().__init__()
        self.components = components
        self._is_running = True

    def stop(self):
        self._is_running = False

    def _resolve_sourceforge(self, url: str) -> str:
        # SourceForge: если дали страницу проекта, превращаем в direct download
        if "sourceforge.net/projects/" in url and "/download" not in url:
            if not url.endswith("/"):
                url += "/"
            url += "files/latest/download"
            self.log_message.emit("INFO", f"SourceForge detected -> {url}")
        return url

    def _init_gost_hasher(self):
        if not HAS_GOST:
            return None
        if GOST_LIB == "gostcrypto":
            # Стрибог-256 (ГОСТ Р 34.11-2012)
            return gosthash.new("streebog256")
        # pygost
        return gost34112012256.GOST34112012256()

    def _finalize_gost(self, hasher) -> str:
        if hasher is None:
            return ""
        # gostcrypto: чаще hexdigest()
        if hasattr(hasher, "hexdigest"):
            return hasher.hexdigest()
        # pygost: digest() -> bytes
        if hasattr(hasher, "digest"):
            return hasher.digest().hex()
        # fallback
        return ""

    def run(self):
        total = len(self.components)

        if HAS_GOST:
            self.log_message.emit("INFO", f"Используется ГОСТ библиотека: {GOST_LIB}")
        else:
            self.log_message.emit("WARNING", "Библиотеки ГОСТ не найдены. Будет считаться только SHA-256.")

        session = requests.Session()

        for i, comp in enumerate(self.components):
            if not self._is_running:
                break

            self.progress.emit(i + 1)

            # 1) URL source-distribution
            refs = comp.get("externalReferences", [])
            url = None
            has_existing_hash = False

            for ref in refs:
                if ref.get("type") == "source-distribution":
                    url = ref.get("url")
                    hashes = ref.get("hashes") or []
                    if hashes:
                        has_existing_hash = True
                    break

            if has_existing_hash:
                self.component_finished.emit(i, "exist", None)
                continue

            if not url:
                self.component_finished.emit(i, "no_url", None)
                continue

            url = self._resolve_sourceforge(url)

            # 2) Скачивание и хеширование (SHA-256 всегда, ГОСТ если есть)
            try:
                self.log_message.emit("INFO", f"Загрузка: {url}")

                sha_hasher = hashlib.sha256()
                gost_hasher = self._init_gost_hasher()

                with session.get(url, stream=True, timeout=25, verify=False, allow_redirects=True) as r:
                    r.raise_for_status()

                    ctype = (r.headers.get("Content-Type") or "").lower()
                    if "text/html" in ctype:
                        self.log_message.emit("ERROR", "Сервер вернул HTML (страницу), а не файл.")
                        self.component_finished.emit(i, "error", None)
                        continue

                    size = 0
                    for chunk in r.iter_content(chunk_size=1024 * 128):
                        if not self._is_running:
                            break
                        if not chunk:
                            continue
                        sha_hasher.update(chunk)
                        if gost_hasher is not None:
                            gost_hasher.update(chunk)
                        size += len(chunk)

                    if not self._is_running:
                        break

                sha = sha_hasher.hexdigest()
                hashes_out = [{"alg": "SHA-256", "content": sha}]

                if gost_hasher is not None:
                    gost = self._finalize_gost(gost_hasher)
                    if gost:
                        hashes_out.append({"alg": "GOST-3411-2012-256", "content": gost})

                self.log_message.emit("SUCCESS", f"Скачано {size/1024:.1f} KB. Хешей: {len(hashes_out)}")
                self.component_finished.emit(i, "done", hashes_out)

            except Exception as e:
                self.log_message.emit("ERROR", f"Сбой: {str(e)}")
                self.component_finished.emit(i, "error", None)

        self.finished.emit()
