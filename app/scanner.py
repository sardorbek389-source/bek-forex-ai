from app.analysis_engine import analyze_timeframe, combine_timeframes
from app.market_data import TwelveDataClient
from app.storage import SignalStore

class Scanner:
    def __init__(self, market: TwelveDataClient, store: SignalStore, timeframes: list[str], threshold: int):
        self.market, self.store, self.timeframes, self.threshold = market, store, timeframes, threshold

    async def scan(self, symbol: str) -> str:
        results = {}
        for timeframe in self.timeframes:
            df = await self.market.candles(symbol, timeframe)
            results[timeframe] = analyze_timeframe(df)
        combined = combine_timeframes(results, self.threshold)
        direction = combined["direction"]
        rows = [f"📊 {symbol} | BEK FOREX AI", f"Natija: {direction}",
                f"Kelishuv: {combined['confidence']}% (bu foyda ehtimoli emas)"]
        for tf, data in results.items():
            rows.append(f"\n{tf}: {data['direction']} | narx {data['close']:.5f} | RSI {data['rsi']:.1f} | ADX {data['adx']:.1f}")
            rows.extend(f"• {reason}" for reason in data["reasons"][:5])
        if direction in ("BUY", "SELL"):
            anchor = results[self.timeframes[0]]
            atr, price = anchor["atr"], anchor["close"]
            if atr and atr > 0:
                if direction == "BUY":
                    sl, tp1, tp2, tp3 = price-1.5*atr, price+1.5*atr, price+2.5*atr, price+3.5*atr
                else:
                    sl, tp1, tp2, tp3 = price+1.5*atr, price-1.5*atr, price-2.5*atr, price-3.5*atr
                rows.append(f"\nEntry: {price:.5f}\nSL: {sl:.5f}\nTP1: {tp1:.5f}\nTP2: {tp2:.5f}\nTP3: {tp3:.5f}")
        else:
            rows.append("\nTasdiqlar yetarli emas — savdoga kirmaslik ma'qul.")
        message = "\n".join(rows)
        self.store.add(symbol, direction, combined["confidence"], message)
        return message
