# BEK FOREX AI — MT5 chart overlay

This Expert Advisor is **read-only**. It draws ENTRY, SL and TP1–TP3 horizontal
levels on the chart; it does not call any trade/order functions.

## Install the overlay

1. Install and open the BEK FOREX AI desktop app at least once.
2. In MT5 choose **File → Open Data Folder**.
3. Open **MQL5 → Experts**.
4. Copy `BEK_FOREX_AI_Overlay.mq5` from the installed app's `MT5 Integration` folder.
5. In MetaEditor open the file and press **F7**. Confirm compilation has no errors.
6. In MT5 Navigator → Expert Advisors, right-click **Refresh**, then drag
   **BEK_FOREX_AI_Overlay** onto the XAUUSD chart.
7. Keep the desktop app running. After each completed analysis, it writes the
   latest signal to MT5's shared `Common\\Files\\BEK_FOREX_AI\\signal.csv`.

The overlay updates once per second. A NO_TRADE result clears old trade levels.
The chart symbol must match the instrument selected in the desktop app (broker
suffixes such as XAUUSD.a are supported).

## Important

- The desktop app must be running and connected to the MT5 terminal.
- The Expert Advisor does not trade, set SL/TP on positions, or manage orders.
- The source must be compiled locally in MetaEditor. A successful Windows
  installer build does not prove MetaEditor compilation or broker demo testing.
