# BEK FOREX AI — expanded market analysis

The desktop branch adds a deterministic OHLC pattern laboratory for closed candles and sends bounded price annotations to the read-only MT5 overlay.

## Implemented in this increment
- Confirmed/forming M/W double top/bottom candidates with neckline state.
- Triple top/bottom candidates and head-and-shoulders / inverse head-and-shoulders candidates.
- Candle detections: doji, engulfing, hammer/rejection, shooting-star/rejection, inside/outside bar.
- Swing structure, Fibonacci retracement/extension levels, previous-day levels, daily pivots, rolling range levels and regression-channel levels.
- Annotation file publishing to MT5 Common Files; the EA draws green BUY, red SELL, gold Fibonacci and neutral grey lines with labels.
- Analysis is descriptive and read-only; it never places orders.

## Important limits
A pattern name in the catalog is not evidence that its detector is implemented. Harmonic families, Elliott/Gann, Wyckoff sub-phases, advanced wave counts, full volume profile, and several rare formations remain research/catalog scope until they have dedicated detectors and fixture-based tests.

True footprint/delta/CVD, Level-2 order book, futures open interest/COT, cross-market DXY/yields and news/fundamental analysis require external data feeds. They are explicitly marked as unavailable rather than synthesized from spot OHLC candles.

Machine-learning methods must not vote until a timestamp-clean training dataset, walk-forward validation, leakage controls and out-of-sample tests exist.

## Validation still required
- GitHub Actions automated tests and Windows packaging.
- MetaEditor compilation of `mt5/BEK_FOREX_AI_Overlay.mq5`.
- Live MT5 smoke test using a connected demo feed, including a NO TRADE state and a populated annotation file.
- Visual check for label overlap and object count on M1/M5 charts.
