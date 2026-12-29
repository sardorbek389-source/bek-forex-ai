"""Standalone, read-only BEK FOREX AI desktop client for Windows."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QSettings, QThread, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QMainWindow, QPushButton, QTextEdit, QVBoxLayout, QWidget,
)

APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "BEK FOREX AI"
APP_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = APP_DIR / "signals.sqlite3"


class ScanWorker(QThread):
    completed = Signal(str, bytes, str)
    failed = Signal(str)

    def __init__(self, symbol: str, timeframe: str, token: str):
        super().__init__()
        self.symbol, self.timeframe, self.token = symbol, timeframe, token

    def run(self):
        try:
            from app.config import Settings
            from app.market_data import HybridMarketDataClient, TwelveDataClient
            from app.scanner import Scanner
            from app.storage import SignalStore

            async def execute():
                settings = Settings(
                    default_symbol=self.symbol,
                    database_path=str(DB_PATH),
                    mt5_bridge_url="http://127.0.0.1:8765",
                    mt5_bridge_token=self.token,
                    require_economic_calendar=False,
                    require_ai_review=False,
                )
                market = HybridMarketDataClient(TwelveDataClient(""), settings.mt5_bridge_url, settings.mt5_bridge_token)
                scanner = Scanner(
                    market, SignalStore(str(DB_PATH)), settings.timeframes,
                    settings.min_signal_confidence, reviewer=None, calendar=None, settings=settings
                )
                message = await scanner.scan(self.symbol, self.timeframe)
                return message, scanner.last_chart or b"", json.dumps(scanner.last_analysis, ensure_ascii=False)

            message, chart, analysis_json = asyncio.run(execute())
            self.completed.emit(message, chart, analysis_json)
        except Exception as exc:
            self.failed.emit(str(exc))


class ConnectWorker(QThread):
    connected = Signal(str)
    failed = Signal(str)

    def __init__(self, token: str, bridge_error: str = ""):
        super().__init__()
        self.token = token
        self.bridge_error = bridge_error

    def run(self):
        import time
        import httpx

        headers = {"Authorization": f"Bearer {self.token}"}
        deadline = time.monotonic() + 60
        last_error = "Lokal bridge javob bermadi."
        while time.monotonic() < deadline:
            try:
                response = httpx.post(
                    "http://127.0.0.1:8765/api/connect",
                    headers=headers,
                    timeout=3.0,
                )
                if response.is_success:
                    self.connected.emit("MT5 terminal ulandi.")
                    return
                try:
                    detail = str(response.json().get("detail", response.text))
                except Exception:
                    detail = response.text
                lowered = detail.lower()
                if response.status_code == 503 and not any(
                    phrase in lowered for phrase in ("hisobga kirmagansiz", "demo hisobga login")
                ):
                    last_error = detail
                    time.sleep(1.0)
                    continue
                self.failed.emit(detail)
                return
            except (httpx.ConnectError, httpx.TimeoutException) as exc:
                last_error = str(exc)
                time.sleep(0.4)
            except Exception as exc:
                self.failed.emit(str(exc))
                return

        diagnostic = (" Bridge import/start xatosi: " + self.bridge_error) if self.bridge_error else ""
        self.failed.emit(
            "Lokal MT5 bridge ishga tushmadi: " + last_error + diagnostic
        )


class CandleWatchWorker(QThread):
    """Poll the selected broker timeframe and emit once per newly closed candle."""
    candle_closed = Signal(str)
    status = Signal(str)

    def __init__(self, token: str, symbol: str = "XAU/USD", poll_seconds: int = 5):
        super().__init__()
        self.token = token
        self.symbol = symbol
        self.timeframe = "1m"
        self.poll_seconds = poll_seconds
        self._stop_event = threading.Event()
        self._symbol_lock = threading.Lock()
        self._selection_generation = 0

    def set_symbol(self, symbol: str):
        with self._symbol_lock:
            if symbol != self.symbol:
                self.symbol = symbol
                self._selection_generation += 1

    def set_timeframe(self, timeframe: str):
        with self._symbol_lock:
            if timeframe != self.timeframe:
                self.timeframe = timeframe
                self._selection_generation += 1

    def stop(self):
        self._stop_event.set()

    def run(self):
        import httpx

        last_seen = None
        last_error = None
        seen_generation = -1
        while not self._stop_event.is_set():
            with self._symbol_lock:
                symbol = self.symbol
                timeframe = self.timeframe
                generation = self._selection_generation
            if generation != seen_generation:
                last_seen = None
                seen_generation = generation
            try:
                response = httpx.get(
                    "http://127.0.0.1:8765/api/candles",
                    params={"symbol": symbol, "timeframe": timeframe, "limit": 50},
                    headers={"Authorization": f"Bearer {self.token}"},
                    timeout=4.0,
                )
                response.raise_for_status()
                candles = response.json().get("candles", [])
                if not candles:
                    raise RuntimeError("MT5 tanlangan timeframe uchun yopilgan shamlarni qaytarmadi.")
                stamp = str(candles[-1].get("datetime", ""))
                if stamp and stamp != last_seen:
                    last_seen = stamp
                    self.candle_closed.emit(stamp)
                last_error = None
            except Exception as exc:
                message = str(exc)
                if message != last_error:
                    self.status.emit(f"MT5 {timeframe} kuzatuvi: {message}")
                    last_error = message
            self._stop_event.wait(self.poll_seconds)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("BEK FOREX AI")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)
        self.token = secrets.token_urlsafe(32)
        self.settings = QSettings("BEK", "BEK FOREX AI")
        self.bridge_server = None
        self.bridge_thread = None
        self.worker = None
        self.connect_worker = None
        self.bridge_error = ""
        self.mt5_connected = False
        self._pending_candle_scan = False
        self._build_ui()
        self.watch = CandleWatchWorker(self.token, self.symbol.currentText(), poll_seconds=5)
        self.watch.candle_closed.connect(self.on_new_candle)
        self.watch.status.connect(self.on_watch_status)
        self.symbol.currentTextChanged.connect(self.watch.set_symbol)
        self.timeframe.currentTextChanged.connect(self.watch.set_timeframe)
        self.watch.set_timeframe(self.timeframe.currentText())
        self._start_bridge()

    def _build_ui(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background:#07111f; color:#e7eef7; font-family:Segoe UI; }
            QFrame#panel { background:#101f32; border:1px solid #263b55; border-radius:12px; }
            QLabel#muted { color:#8da6c1; }
            QPushButton { background:#087f8c; color:white; padding:10px 18px; border-radius:8px; font-weight:600; }
            QPushButton:disabled { background:#34465a; color:#a7b4c2; }
            QComboBox, QTextEdit { background:#0b1929; border:1px solid #2b4059; border-radius:8px; padding:8px; color:#e7eef7; }
        """)
        root = QWidget()
        outer = QVBoxLayout(root)
        header = QHBoxLayout()
        brand = QLabel("BEK FOREX AI")
        brand.setStyleSheet("font-size:24px;font-weight:800;color:#55d6e8;")
        self.connection = QLabel("MT5 ulanmagan — boshlash uchun MT5'NI ULASH tugmasini bosing")
        self.connection.setObjectName("muted")
        self.connect_button = QPushButton("MT5'NI ULASH")
        self.connect_button.clicked.connect(self.connect_mt5)
        self.symbol = QComboBox()
        self.symbol.addItems(["XAU/USD"])
        self.timeframe = QComboBox()
        self.timeframe.addItems(["1m", "5m", "10m", "15m", "30m", "1h", "4h", "1d"])
        self.scan_button = QPushButton("TAHLIL QILISH")
        self.scan_button.clicked.connect(self.start_scan)
        header.addWidget(brand)
        header.addStretch()
        header.addWidget(self.connection)
        header.addWidget(self.connect_button)
        header.addWidget(QLabel("Instrument"))
        header.addWidget(self.symbol)
        header.addWidget(QLabel("Entry TF"))
        header.addWidget(self.timeframe)
        header.addWidget(self.scan_button)
        outer.addLayout(header)

        cards = QGridLayout()
        self.trend = self._card(cards, 0, "TREND", "Kutilmoqda")
        self.signal = self._card(cards, 1, "SIGNAL", "NO TRADE")
        self.risk = self._card(cards, 2, "RISK", "Hisoblanmoqda")
        self.confluence = self._card(cards, 3, "CONFLUENCE", "—")
        outer.addLayout(cards)

        body = QHBoxLayout()
        self.chart = QLabel("MT5 ma’lumotlari kelishi kutilmoqda…")
        self.chart.setAlignment(__import__("PySide6").QtCore.Qt.AlignmentFlag.AlignCenter)
        self.chart.setMinimumSize(760, 560)
        self.chart.setStyleSheet("background:#05090f;border:1px solid #263b55;border-radius:10px;")
        body.addWidget(self.chart, 3)
        side = QVBoxLayout()
        title = QLabel("BOZOR TAHLILI")
        title.setStyleSheet("font-size:18px;font-weight:700;")
        side.addWidget(title)
        self.report = QTextEdit()
        self.report.setReadOnly(True)
        self.report.setMinimumWidth(340)
        side.addWidget(self.report)
        body.addLayout(side, 1)
        outer.addLayout(body, 1)
        footer = QLabel("READ-ONLY MODE • BUY/SELL orderlari avtomatik ochilmaydi • Tahlil kafolat emas")
        footer.setObjectName("muted")
        outer.addWidget(footer)
        self.setCentralWidget(root)

    def _card(self, layout, col, title, value):
        frame = QFrame()
        frame.setObjectName("panel")
        box = QVBoxLayout(frame)
        caption = QLabel(title)
        caption.setObjectName("muted")
        value_label = QLabel(value)
        value_label.setStyleSheet("font-size:20px;font-weight:700;")
        box.addWidget(caption)
        box.addWidget(value_label)
        layout.addWidget(frame, 0, col)
        return value_label

    def _start_bridge(self):
        # Start the read-only bridge in-process and bind only to loopback.
        os.environ["MT5_BRIDGE_TOKEN"] = self.token
        os.environ["MT5_BRIDGE_HOST"] = "127.0.0.1"
        os.environ["MT5_BRIDGE_PORT"] = "8765"
        try:
            import uvicorn
            from bridge.mt5_bridge import app as bridge_app
            # PyInstaller/windowed builds may not have uvicorn's default logging formatter available.
            # Disable uvicorn dictConfig; the desktop app reports bridge errors in its UI.
            config = uvicorn.Config(
                bridge_app, host="127.0.0.1", port=8765,
                log_level="critical", log_config=None, access_log=False,
            )
            self.bridge_server = uvicorn.Server(config)
            self.bridge_thread = threading.Thread(target=self.bridge_server.run, daemon=True)
            self.bridge_thread.start()
            self.connection.setText("MT5 bridge tayyor — MT5'NI ULASH tugmasini bosing")
        except Exception as exc:
            self.bridge_error = repr(exc)
            self.connection.setText(f"MT5 bridge xatosi: {exc}")

    def _find_mt5_terminal(self):
        # Reuse the saved path; otherwise prefer the terminal already attached to MT5 Python.
        saved = self.settings.value("mt5_terminal_path", "", type=str)
        if saved and Path(saved).is_file():
            return saved

        candidates = []
        try:
            import MetaTrader5 as mt5
            info = mt5.terminal_info()
            active_dir = str(getattr(info, "path", "") or "")
            if active_dir:
                root = Path(active_dir)
                candidates.extend([str(root / "terminal64.exe"), str(root / "terminal.exe")])
        except Exception:
            pass
        if sys.platform == "win32":
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                for view in (getattr(winreg, "KEY_WOW64_64KEY", 0), getattr(winreg, "KEY_WOW64_32KEY", 0)):
                    try:
                        root = winreg.OpenKey(hive, r"SOFTWARE\MetaQuotes\MetaTrader 5", 0, winreg.KEY_READ | view)
                        try:
                            install_dir, _ = winreg.QueryValueEx(root, "InstallLocation")
                            candidates.append(str(Path(install_dir) / "terminal64.exe"))
                        finally:
                            winreg.CloseKey(root)
                    except OSError:
                        pass
            for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
                if base:
                    candidates.extend([
                        str(Path(base) / "MetaTrader 5" / "terminal64.exe"),
                        str(Path(base) / "MetaTrader 5" / "terminal.exe"),
                    ])
        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                self.settings.setValue("mt5_terminal_path", candidate)
                return candidate

        selected, _ = QFileDialog.getOpenFileName(
            self, "MetaTrader 5 terminalini bir marta tanlang",
            str(Path.home()), "MetaTrader terminal (terminal64.exe terminal.exe)"
        )
        if selected and Path(selected).is_file():
            self.settings.setValue("mt5_terminal_path", selected)
            return selected
        return ""

    @staticmethod
    def _mt5_process_running():
        if sys.platform != "win32":
            return False
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result64 = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq terminal64.exe", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=4, creationflags=flags,
            )
            result32 = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq terminal.exe", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=4, creationflags=flags,
            )
            return "terminal64.exe" in result64.stdout.lower() or "terminal.exe" in result32.stdout.lower()
        except Exception:
            return False

    def connect_mt5(self):
        if self.connect_worker and self.connect_worker.isRunning():
            return
        self.connect_button.setEnabled(False)
        self.connect_button.setText("MT5 OCHILMOQDA…")
        self.connection.setText("MetaTrader 5 terminali aniqlanmoqda…")
        terminal_path = self._find_mt5_terminal()
        if not terminal_path:
            self.connect_button.setEnabled(True)
            self.connect_button.setText("MT5'NI ULASH")
            self.connection.setText("MT5 terminal manzili tanlanmadi")
            self.report.setPlainText(
                "MetaTrader 5 terminali topilmadi. terminal64.exe faylini bir marta tanlang. "
                "Manzil saqlanadi va keyingi safar qayta so'ralmaydi."
            )
            return
        # Pin the local bridge to the exact terminal selected/saved by this app.
        os.environ["MT5_TERMINAL_PATH"] = terminal_path
        if not self._mt5_process_running():
            try:
                subprocess.Popen([terminal_path], close_fds=True)
            except Exception as exc:
                self.connect_button.setEnabled(True)
                self.connect_button.setText("QAYTA ULASH")
                self.connection.setText("MT5 ochilmadi")
                self.report.setPlainText(f"MetaTrader 5 ni avtomatik ochib bo'lmadi: {exc}")
                return
        self.connect_button.setText("ULANMOQDA…")
        self.connection.setText("MT5 ochildi. Terminal ulanishi 60 soniyagacha tekshiriladi…")
        self.connect_worker = ConnectWorker(self.token, self.bridge_error)
        self.connect_worker.connected.connect(self.on_connected)
        self.connect_worker.failed.connect(self.on_connect_failed)
        self.connect_worker.start()

    def on_connected(self, message):
        self.mt5_connected = True
        self.connection.setText("MT5 ulandi • faqat o'qish rejimi")
        self.connect_button.setVisible(False)
        if not self.watch.isRunning():
            self.watch.start()
        QTimer.singleShot(300, self.start_scan)

    def on_connect_failed(self, error):
        self.mt5_connected = False
        self.connect_button.setEnabled(True)
        self.connect_button.setText("QAYTA ULASH")
        self.connection.setText("MT5 ulanmagan")
        self.report.setPlainText(
            "MT5 ga ulanish yakunlanmadi.\n\n" + error
            + "\n\n1. MetaTrader 5 ni oching.\n"
            + "2. Demo hisobga login qiling — kompyuter faqat tahlil qiladi, order ochmaydi.\n"
            + "3. Market Watch ichida XAUUSD narxi yangilanayotganini tekshiring.\n"
            + "4. QAYTA ULASH tugmasini bosing."
        )

    def on_watch_status(self, message):
        self.connection.setText(message)
        if self.mt5_connected and ("HTTP" in message or "Connection" in message or "ulanmagan" in message.lower()):
            self.mt5_connected = False
            self.connect_button.setVisible(True)
            self.connect_button.setEnabled(True)
            self.connect_button.setText("QAYTA ULASH")

    def on_new_candle(self, stamp):
        self.connection.setText(f"MT5 ulandi • yangi yopilgan {self.timeframe.currentText()} sham: {stamp}")
        if self.worker and self.worker.isRunning():
            self._pending_candle_scan = True
            return
        self.start_scan()

    def start_scan(self):
        if not self.mt5_connected:
            self.connect_mt5()
            return
        if self.worker and self.worker.isRunning():
            self._pending_candle_scan = True
            return
        self.scan_button.setEnabled(False)
        self.scan_button.setText("TAHLIL…")
        self.connection.setText("MT5: ma’lumot tekshirilmoqda…")
        self.worker = ScanWorker(self.symbol.currentText(), self.timeframe.currentText(), self.token)
        self.worker.completed.connect(self.on_scan)
        self.worker.failed.connect(self.on_error)
        self.worker.start()

    def on_scan(self, message, image, analysis_json):
        self.scan_button.setEnabled(True)
        self.scan_button.setText("TAHLIL QILISH")
        try:
            analysis = json.loads(analysis_json or "{}")
            patterns = analysis.get("patterns", []) if isinstance(analysis, dict) else []
            pattern_lines = [
                f"- {item.get('name', 'Pattern')}: {item.get('direction', 'NEUTRAL')} "
                f"[{item.get('status', 'candidate')}] {item.get('detail', '')}".strip()
                for item in patterns[:35] if isinstance(item, dict)
            ]
            indicators = analysis.get("indicators", {}) if isinstance(analysis, dict) else {}
            unavailable = analysis.get("data_requirements", {}) if isinstance(analysis, dict) else {}
            extra = ["", "PATTERN LAB — yopilgan shamlar asosida"]
            extra.extend(pattern_lines or ["- Hozir tasdiqlangan pattern topilmadi."])
            if indicators:
                extra.extend(["", "INDIKATORLAR"])
                extra.extend([f"- {key}: {value}" for key, value in indicators.items() if value is not None])
            if unavailable:
                extra.extend(["", "ALOHAIDA DATA TALAB QILADIGAN METODLAR"])
                extra.extend([f"- {key}: {value}" for key, value in unavailable.items()])
            self.report.setPlainText(message + "\n".join(extra))
        except Exception:
            self.report.setPlainText(message)
        try:
            from desktop.mt5_chart_publisher import publish_signal
            publish_signal(self.symbol.currentText(), message)
            from desktop.mt5_chart_publisher import publish_analysis
            publish_analysis(self.symbol.currentText(), analysis_json)
        except Exception as exc:
            self.connection.setText(f"MT5 overlay fayliga yozilmadi: {exc}")
        upper = message.upper()
        self.signal.setText("BUY" if "🟢 BUY" in message or "BUY —" in upper else "SELL" if "🔴 SELL" in message or "SELL —" in upper else "NO TRADE")
        self.signal.setStyleSheet("font-size:20px;font-weight:800;color:#35d49a;" if self.signal.text()=="BUY" else "font-size:20px;font-weight:800;color:#ff6b78;" if self.signal.text()=="SELL" else "font-size:20px;font-weight:800;color:#e7eef7;")
        self.trend.setText("BULLISH" if "BULLISH" in upper else "BEARISH" if "BEARISH" in upper else "MIXED / RANGE")
        risk_line = next((line for line in message.splitlines() if line.startswith("Risk:")), "")
        self.risk.setText(risk_line.replace("Risk:", "").strip() if risk_line else "Risk: signal yo‘q")
        confluence_line = next((line for line in message.splitlines() if "MTF confluence:" in line), "")
        self.confluence.setText(confluence_line.split(":",1)[1].strip() if confluence_line else "—")
        if image:
            pixmap = QPixmap()
            pixmap.loadFromData(image, "PNG")
            self.chart.setPixmap(pixmap.scaled(self.chart.size(), __import__("PySide6").QtCore.Qt.AspectRatioMode.KeepAspectRatio, __import__("PySide6").QtCore.Qt.TransformationMode.SmoothTransformation))
        if self._pending_candle_scan:
            self._pending_candle_scan = False
            QTimer.singleShot(250, self.start_scan)

    def on_error(self, error):
        self.scan_button.setEnabled(True)
        self.scan_button.setText("TAHLIL QILISH")
        self.connection.setText("MT5: ulanmagan yoki ma’lumot yo‘q")
        self.signal.setText("NO TRADE")
        self.risk.setText("—")
        self.confluence.setText("—")
        self.report.setPlainText("Tahlil bajarilmadi. Signal chiqarilmadi.\n\n" + error + "\n\nMT5 terminal ochiq, broker hisobiga ulangan va XAUUSD Market Watch ichida mavjudligini tekshiring.")

        try:
            from desktop.mt5_chart_publisher import publish_signal
            publish_signal(self.symbol.currentText(), "NO TRADE")
        except Exception:
            pass
        if self._pending_candle_scan:
            self._pending_candle_scan = False
            QTimer.singleShot(250, self.start_scan)

    def closeEvent(self, event):
        # Remove the last published trade levels when the desktop app exits.
        try:
            from desktop.mt5_chart_publisher import publish_signal
            publish_signal(self.symbol.currentText(), "NO TRADE")
        except Exception:
            pass
        if self.watch and self.watch.isRunning():
            self.watch.stop()
            self.watch.wait(6000)
        if self.connect_worker and self.connect_worker.isRunning():
            self.connect_worker.wait(3000)
        if self.bridge_server:
            self.bridge_server.should_exit = True
        if self.bridge_thread:
            self.bridge_thread.join(timeout=3)
        event.accept()


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
