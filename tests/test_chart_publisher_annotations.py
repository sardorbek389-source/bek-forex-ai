import json

from desktop import mt5_chart_publisher as publisher


def test_publish_analysis_writes_bounded_safe_annotations(tmp_path, monkeypatch):
    monkeypatch.setattr(publisher, "common_files_dir", lambda: tmp_path)
    payload = {
        "objects": [
            {"key": "FIB_0.618", "label": "Fib 61.8%", "price": 2612.5,
             "direction": "NEUTRAL", "kind": "fibonacci"},
            {"key": "SUPPORT", "label": "Support|zone", "price": 2600.0,
             "direction": "BUY", "kind": "level"},
            {"key": "BAD", "label": "Bad", "price": -1, "direction": "BUY"},
        ]
    }
    target = publisher.publish_analysis("XAU/USD", json.dumps(payload))
    rows = target.read_text(encoding="ascii").splitlines()
    assert len(rows) == 2
    assert rows[0].startswith("FIB_0_618|2612.50000000|Fib 61.8%|NEUTRAL|FIBONACCI")
    assert "Support/zone" in rows[1]


def test_publish_analysis_handles_invalid_json_and_empty_objects(tmp_path, monkeypatch):
    monkeypatch.setattr(publisher, "common_files_dir", lambda: tmp_path)
    target = publisher.publish_analysis("XAU/USD", "not-json")
    assert target.read_text(encoding="ascii") == ""
