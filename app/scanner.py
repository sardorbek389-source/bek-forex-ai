from io import BytesIO

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from app.analysis_engine import analyze_timeframe, combine_timeframes, support_resistance
from app.market_data import TwelveDataClient, MarketDataError
from app.storage import SignalStore


class Scanner:
    TIMEFRAMES = ["1min", "5min", "15min", "1h", "4h"]

    def __init__(self, market: TwelveDataClient, store: SignalStore, timeframes: list[str], threshold: int):
        self.market, self.store, self.threshold = market, store, threshold
        self.timeframes = self.TIMEFRAMES
        self.last_chart: bytes | None = None

    @staticmethod
    def _fmt(value: float, symbol: str) -> str:
        decimals = 3 if "JPY" in symbol else 2 if symbol in ("XAU/USD", "XAG/USD") else 5
        return f"{value:.{decimals}f}"

    async def scan(self, symbol: str) -> str:
        results, frames = {}, {}
        for timeframe in self.timeframes:
            df = await self.market.candles(symbol, timeframe, outputsize=220)
            if len(df) < 205:
                raise MarketDataError(f"{timeframe}: tahlil uchun shamlar yetarli emas ({len(df)}).")
            frames[timeframe] = df
            results[timeframe] = analyze_timeframe(df)

        combined = combine_timeframes(results, self.threshold)
        price = results["1min"]["close"]
        atr = results["5min"]["atr"]
        levels = support_resistance(frames["15min"])
        buffer = max(0.15 * atr, price * 0.00005) if atr and atr > 0 else price * 0.0001
        buy_trigger = levels["resistance"] + buffer
        sell_trigger = levels["support"] - buffer

        direction = combined["direction"]
        if direction == "BUY" and not (
            results["15min"]["direction"] == "BUY"
            and results["15min"]["close"] > buy_trigger and price > buy_trigger
        ):
            direction = "WAIT"
        elif direction == "SELL" and not (
            results["15min"]["direction"] == "SELL"
            and results["15min"]["close"] < sell_trigger and price < sell_trigger
        ):
            direction = "WAIT"
        elif direction not in ("BUY", "SELL"):
            direction = "WAIT"

        entry = sl = tp1 = tp2 = tp3 = None
        if direction in ("BUY", "SELL") and atr and atr > 0:
            entry = price
            risk = max(1.5 * atr, price * 0.0005)
            if direction == "BUY":
                sl, tp1, tp2, tp3 = entry-risk, entry+1.5*risk, entry+2*risk, entry+3*risk
            else:
                sl, tp1, tp2, tp3 = entry+risk, entry-1.5*risk, entry-2*risk, entry-3*risk

        fmt = lambda x: self._fmt(float(x), symbol)
        rows = [
            f"📊 BOZOR: {symbol} | BEK FOREX AI",
            f"HOZIRGI NARX: {fmt(price)}",
            f"QAROR: {'🟢 BUY — xarid signali' if direction == 'BUY' else '🔴 SELL — sotuv signali' if direction == 'SELL' else '🟡 WAIT — kutish'}",
            f"Tahlil mosligi: {combined['confidence']}/100 (bu yutuq ehtimoli emas)",
            "",
            "ASOSIY SABABLAR:",
        ]
        reasons = combined["reasons"][:5]
        rows.extend(f"• {item}" for item in reasons)
        if direction == "WAIT":
            rows.append("• Kirish filtri: 15m breakout va timeframe tasdig‘i to‘liq emas.")
        if not reasons:
            rows.append("• Yetarli mustaqil tasdiq topilmadi.")

        rows += [
            "",
            f"{symbol} SUPPORT: {fmt(levels['support'])}",
            f"{symbol} RESISTANCE: {fmt(levels['resistance'])}",
            f"Timeframe: 1m {results['1min']['direction']} | 5m {results['5min']['direction']} | 15m {results['15min']['direction']} | 1h {results['1h']['direction']} | 4h {results['4h']['direction']}",
        ]
        if direction == "WAIT":
            rows += [
                "",
                f"⏳ {symbol} uchun hozir KUTING. Hozircha BUY ham, SELL ham ochmang.",
                f"BUY sharti: 15m sham {fmt(buy_trigger)} dan yuqorida yopilsin va qayta testda shu darajani ushlab qolsin.",
                f"SELL sharti: 15m sham {fmt(sell_trigger)} dan pastda yopilsin va qayta testda shu darajadan yuqoriga qaytmasin.",
                "Breakout va qayta test tasdiqlanmaguncha ENTRY berilmaydi.",
            ]
        else:
            rows += [
                "", f"ENTRY ({symbol}): {fmt(entry)}",
                f"STOP LOSS: {fmt(sl)}", f"TAKE PROFIT 1: {fmt(tp1)}",
                f"TAKE PROFIT 2: {fmt(tp2)}", f"TAKE PROFIT 3: {fmt(tp3)}",
                "Signal faqat ko‘rsatilgan instrument uchun; boshqa juftlik narxlariga tegishli emas.",
            ]

        rows += [
            "",
            f"Grafik: {symbol} 15m | EMA20/50, support/resistance va BUY/SELL trigger darajalari.",
            "Eslatma: bozor noaniq bo‘lsa WAIT — bu ataylab. Hech bir texnik signal 100% kafolat bermaydi; riskni cheklang.",
        ]
        message = "\n".join(rows)
        self.last_chart = self._make_chart(
            frames["15min"], symbol, levels, entry, sl, tp1, tp2, buy_trigger, sell_trigger
        )
        self.store.add(symbol, direction, combined["confidence"], message)
        return message

    @staticmethod
    def _make_chart(df, symbol, levels, entry=None, sl=None, tp1=None, tp2=None,
                    buy_trigger=None, sell_trigger=None):
        view = df.tail(80).copy()
        close = view.close
        ema20 = close.ewm(span=20, adjust=False).mean()
        ema50 = close.ewm(span=50, adjust=False).mean()
        fig, ax = plt.subplots(figsize=(11, 5))
        ax.plot(range(len(view)), close, label="Close", linewidth=1.5)
        ax.plot(range(len(view)), ema20, label="EMA20", linewidth=1)
        ax.plot(range(len(view)), ema50, label="EMA50", linewidth=1)
        ax.axhline(levels["support"], linestyle="--", label="Support")
        ax.axhline(levels["resistance"], linestyle="--", label="Resistance")
        for value, label in ((buy_trigger, "BUY trigger"), (sell_trigger, "SELL trigger"),
                             (entry, "ENTRY"), (sl, "SL"), (tp1, "TP1"), (tp2, "TP2")):
            if value is not None:
                ax.axhline(value, linestyle=":", label=label)
        ax.set_title(f"{symbol} | 15m technical map")
        ax.set_xlabel("Recent candles")
        ax.set_ylabel("Price")
        ax.grid(True, alpha=.2)
        ax.legend(loc="best", fontsize=8)
        fig.tight_layout()
        output = BytesIO()
        fig.savefig(output, format="png", dpi=140)
        plt.close(fig)
        return output.getvalue()
