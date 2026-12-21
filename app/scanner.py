from app.analysis_engine import analyze_timeframe, combine_timeframes
from app.market_data import TwelveDataClient, MarketDataError
from app.storage import SignalStore

class Scanner:
    def __init__(self, market: TwelveDataClient, store: SignalStore, timeframes: list[str], threshold: int):
        self.market, self.store, self.timeframes, self.threshold = market, store, timeframes, threshold

    async def scan(self, symbol: str) -> str:
        results = {}
        for timeframe in self.timeframes:
            df = await self.market.candles(symbol, timeframe)
            if len(df) < 210:
                raise MarketDataError(f"{timeframe}: EMA200 uchun shamlar yetarli emas ({len(df)}).")
            results[timeframe] = analyze_timeframe(df)

        combined = combine_timeframes(results, self.threshold)
        direction = combined["direction"]
        anchor = results[self.timeframes[0]]
        price, atr = anchor["close"], anchor["atr"]
        rows = [
            f"📊 {symbol} | BEK FOREX AI",
            f"Signal: {direction}",
            f"Konfluensiya: {combined['confidence']}/100 (yutuq ehtimoli emas)",
        ]
        for tf, data in results.items():
            rows.append(f"\n{tf}: {data['direction']} | narx {data['close']:.2f} | RSI {data['rsi']:.1f} | ADX {data['adx']:.1f}")
            rows.extend(f"• {reason}" for reason in data["reasons"][:4])

        if direction in ("BUY", "SELL"):
            if not atr or atr <= 0:
                direction = "NO TRADE"
                rows.append("\nNO TRADE: ATR aniqlanmadi.")
            else:
                # Volatility-adjusted levels; no trade execution is performed.
                risk = 1.5 * atr
                if direction == "BUY":
                    sl, tp1, tp2, tp3 = price-risk, price+1.5*risk, price+2.0*risk, price+3.0*risk
                else:
                    sl, tp1, tp2, tp3 = price+risk, price-1.5*risk, price-2.0*risk, price-3.0*risk
                rows.extend([
                    "\n━━━━━━━━━━━━━━━━",
                    f"{'🟢 BUY' if direction == 'BUY' else '🔴 SELL'}",
                    f"ENTRY: {price:.2f}",
                    f"STOP LOSS: {sl:.2f}",
                    f"TAKE PROFIT 1: {tp1:.2f}  | RR 1:1.5",
                    f"TAKE PROFIT 2: {tp2:.2f}  | RR 1:2",
                    f"TAKE PROFIT 3: {tp3:.2f}  | RR 1:3",
                    f"ATR(14): {atr:.2f}",
                ])
        else:
            rows.append("\n⛔ NO TRADE — timeframe tasdiqlari to'liq emas yoki signal kuchsiz. Kutamiz.")
        rows.append("\n⚠️ Bu avtomatik texnik tahlil, kafolat emas. Entry indikativ; broker narxi/spread farq qilishi mumkin. Har bir savdoda riskni cheklang.")
        message = "\n".join(rows)
        self.store.add(symbol, direction, combined["confidence"], message)
        return message
