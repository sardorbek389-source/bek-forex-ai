"""Publish the latest desktop signal to MT5's shared Common Files folder.

The MT5 overlay is read-only: it draws chart objects and never sends orders.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

_SIGNAL_RE = re.compile(
    r"^\s*[🟢🔴]?\s*(BUY|SELL)\s+—.*?:\s*([0-9]+(?:\.[0-9]+)?)",
    re.MULTILINE,
)
_VALUE_RE = {
    name: re.compile(rf"^{name}:\s*([0-9]+(?:\.[0-9]+)?)", re.MULTILINE)
    for name in ("SL", "TP1", "TP2", "TP3")
}


def common_files_dir() -> Path:
    appdata = Path(os.environ.get("APPDATA", Path.home()))
    return appdata / "MetaQuotes" / "Terminal" / "Common" / "Files"


def publish_signal(symbol: str, message: str) -> Path:
    """Atomically publish parsed ENTRY/SL/TP levels, or a clear NO_TRADE state."""
    match = _SIGNAL_RE.search(message or "")
    direction = match.group(1) if match else "NO_TRADE"
    entry = float(match.group(2)) if match else 0.0

    values = []
    for name in ("SL", "TP1", "TP2", "TP3"):
        found = _VALUE_RE[name].search(message or "") if match else None
        values.append(float(found.group(1)) if found else 0.0)

    broker_symbol = (symbol or "").replace("/", "").replace(" ", "").upper()
    fields = ["1", broker_symbol, direction, f"{entry:.8f}"]
    fields.extend(f"{value:.8f}" for value in values)
    fields.append(str(time.time_ns()))
    payload = "|".join(fields) + "\n"

    target_dir = common_files_dir() / "BEK_FOREX_AI"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "signal.csv"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(payload, encoding="ascii", newline="\n")
    os.replace(temporary, target)
    return target



def publish_analysis(symbol: str, analysis_json: str) -> Path:
    """Publish bounded, validated price annotations for the read-only MT5 overlay."""
    import json
    try:
        analysis = json.loads(analysis_json or "{}")
    except (TypeError, ValueError):
        analysis = {}
    objects = analysis.get("objects", []) if isinstance(analysis, dict) else []
    broker_symbol = (symbol or "").replace("/", "").replace(" ", "").upper()
    rows = []
    for item in objects[:80]:
        try:
            key = re.sub(r"[^A-Za-z0-9_]", "_", str(item["key"]))[:32]
            label = str(item["label"]).replace("|", "/").replace("\\n", " ")[:64]
            price = float(item["price"])
            direction = str(item.get("direction", "NEUTRAL")).upper()
            kind = str(item.get("kind", "level")).upper()
            if not key or not (price > 0) or direction not in {"BUY", "SELL", "NEUTRAL"}:
                continue
            rows.append("|".join((key, f"{price:.8f}", label, direction, kind)))
        except (KeyError, TypeError, ValueError):
            continue
    target_dir = common_files_dir() / "BEK_FOREX_AI"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "analysis.csv"
    temporary = target.with_suffix(".tmp")
    temporary.write_text("\\n".join(rows) + ("\\n" if rows else ""), encoding="ascii", errors="replace", newline="\\n")
    os.replace(temporary, target)
    return target
