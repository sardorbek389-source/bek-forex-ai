import numpy as np
import pandas as pd

from app.advanced_strategies import evaluate_strategy_families, STRATEGY_CATALOG, EXTERNAL_DATA_REQUIRED


def sample_market(direction="up"):
    n = 320
    dates = pd.date_range("2026-12-20", periods=n, freq="1min", tz="UTC")
    drift = np.linspace(2600, 2620 if direction == "up" else 2580, n)
    close = drift + np.sin(np.arange(n) / 5) * 0.12
    open_ = np.r_[close[0], close[:-1]]
    return pd.DataFrame({
        "datetime": dates, "open": open_, "high": np.maximum(open_, close) + .18,
        "low": np.minimum(open_, close) - .18, "close": close, "volume": np.full(n, 100.0)
    })


def test_strategy_engine_evaluates_multiple_independent_families():
    result = evaluate_strategy_families(sample_market())
    assert result["evaluated_families"] >= 15
    assert len(result["votes"]) == result["evaluated_families"]
    assert set(result["votes"].values()) <= {-1, 0, 1}
    assert "fibonacci" in result["votes"]
    assert "harmonic_waves" in result["votes"]
    assert "market_structure" in result["votes"]
    assert result["indicator_snapshot"]["rsi_14"] >= 0
    assert result["indicator_snapshot"]["adx_14"] >= 0
    assert "Higher High" in result["indicator_snapshot"]["market_structure"] or "Lower High" in result["indicator_snapshot"]["market_structure"] or "RANGE" in result["indicator_snapshot"]["market_structure"] or "TRANSITION" in result["indicator_snapshot"]["market_structure"]
    assert result["buy_families"] == sum(v > 0 for v in result["votes"].values())
    assert result["sell_families"] == sum(v < 0 for v in result["votes"].values())
    assert set(result["levels"]["fib_up"]) == {"0.236", "0.382", "0.500", "0.618", "0.786"}
    assert "bullish_order_block" in result["levels"]
    assert "bearish_order_block" in result["levels"]
    assert "bullish_fvg" in result["levels"]
    assert "bearish_fvg" in result["levels"]


def test_external_data_dependent_strategies_are_not_fabricated():
    result = evaluate_strategy_families(sample_market())
    assert "true_orderflow" in result["external_data_required"]
    assert "fundamentals" in result["external_data_required"]
    assert "cross_market" in result["external_data_required"]


def test_strategy_catalog_documents_major_strategy_families():
    expected = {"trend", "momentum", "price_action", "smc_ict", "chart_patterns",
                "harmonic_waves", "wyckoff_vsa", "volatility", "fibonacci",
                "market_profile_proxy", "statistical", "session"}
    assert expected <= set(STRATEGY_CATALOG)
