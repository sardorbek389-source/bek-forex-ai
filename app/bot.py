from io import BytesIO

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from app.analysis_engine import analyze_timeframe, combine_timeframes, support_resistance
from app.market_data import TwelveDataClient, MarketDataError
from app.storage import SignalStore


class Scanner:
    # Intraday entry confirmation + higher-timeframe market bias.
    TIMEFRAMES = ["1min", "5min", "15min", "1h", "4h"]

    def __init__(self, market: TwelveDataClient, store: SignalStore, timeframes: list[str], threshold: int):
        self.market, self.store, self.threshold = market, store, threshold
        self.timeframes = self.TIMEFRAMES
        self.last_chart: bytes | None = None

    async def scan(self, symbol: str) -> str:
        results = {}
        frames = {}
        # Sequential requests reduce bursts against Twelve Data's free API limits.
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
        direction = combined["direction"]
        entry = sl = tp1 = tp2 = tp3 = None

        # Only produce trade levels when the higher-timeframe bias and lower-timeframe
        # trigger agree and price is not too far from the planned entry.
        if direction in ("BUY", "SELL") and atr and atr > 0:
            entry = price
            risk = max(1.5 * atr, price * 0.0005)
            if direction == "BUY":
                sl, tp1, tp2, tp3 = entry-risk, entry+1.5*risk, entry+2*risk, entry+3*risk
            else:
                sl, tp1, tp2, tp3 = entry+risk, entry-1.5*risk, entry-2*risk, entry-3*risk
        else:
            direction = "WAIT"

        rows = [
            f"📊 {symbol} | BEK FOREX AI",
            f"QAROR: {'🟢 BUY' if direction == 'BUY' else '🔴 SELL' if direction == 'SELL' else '⏳ HOZIRCHA KUTISH'}",
            f"Bozor bahosi: {combined['confidence']}/100 (yutuq ehtimoli emas)",
            "",
            "🔎 TASDIQLANGAN DALILLAR:",
        ]
        reasons = combined["reasons"]
        if reasons:
            rows.extend(f"• {item}" for item in reasons[:5])
        else:
            rows.append("• Hozircha kamida 4 ta mustaqil tasdiq yig‘ilmadi.")

        rows += [
            "",
            f"Support: {levels['support']:.2f} | Resistance: {levels['resistance']:.2f}",
            f"1m: {results['1min']['direction']} | 5m: {results['5min']['direction']} | 15m: {results['15min']['direction']}",
            f"1h: {results['1h']['direction']} | 4h: {results['4h']['direction']}",
        ]
        if entry is not None:
            rows += [
                "", f"ENTRY: {entry:.2f}", f"STOP LOSS: {sl:.2f}",
                f"TP1: {tp1:.2f}", f"TP2: {tp2:.2f}", f"TP3: {tp3:.2f}",
            ]
        else:
            rows += [
                "", "KIRISH: hozir tavsiya qilinmaydi.",
                f"Keyingi shart: {'support ' + format(levels['support'], '.2f') + ' dan pastga yopilish va qayta test' if results['1h']['direction']=='SELL' else 'resistance ' + format(levels['resistance'], '.2f') + ' dan yuqorida yopilish va qayta test' if results['1h']['direction']=='BUY' else '1m/5m yo‘nalishlari 15m bilan mos kelishi'}."
            ]
        rows += ["", "📉 Grafikda EMA20/50 hamda support/resistance chiziqlari ko‘rsatilgan.",
                 "Tahlil indikativ; foyda kafolati emas. Stop-loss va risk nazoratidan foydalaning."]
        message = "\n".join(rows)
        self.last_chart = self._make_chart(frames["15min"], symbol, levels, entry, sl, tp1, tp2)
        self.store.add(symbol, direction, combined["confidence"], message)
        return message

    @staticmethod
    def _make_chart(df, symbol, levels, entry=None, sl=None, tp1=None, tp2=None):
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
        for value, label in ((entry, "ENTRY"), (sl, "SL"), (tp1, "TP1"), (tp2, "TP2")):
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
