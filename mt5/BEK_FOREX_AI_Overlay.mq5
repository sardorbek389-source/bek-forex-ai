//+------------------------------------------------------------------+
//| BEK FOREX AI - read-only MT5 chart overlay                       |
//| Reads local Common\\Files data; never places or modifies orders. |
//+------------------------------------------------------------------+
#property strict
#property version   "1.00"
#property description "Read-only ENTRY/SL/TP overlay for BEK FOREX AI desktop"

input string InpSignalFile = "BEK_FOREX_AI\\signal.csv";
input string InpAnalysisFile = "BEK_FOREX_AI\\analysis.csv";
input int    InpLabelBarsAhead = 8;

string PREFIX = "BEKFAI_";
string lastStamp = "";

void ClearOverlay()
{
   ObjectsDeleteAll(0, PREFIX);
}

bool ReadSignal(string &symbol, string &direction,
                double &entry, double &sl,
                double &tp1, double &tp2, double &tp3, string &stamp)
{
   int handle = FileOpen(InpSignalFile,
                         FILE_READ|FILE_CSV|FILE_COMMON|FILE_ANSI, '|');
   if(handle == INVALID_HANDLE)
      return false;

   string version = FileReadString(handle);
   symbol          = FileReadString(handle);
   direction       = FileReadString(handle);
   entry           = StringToDouble(FileReadString(handle));
   sl              = StringToDouble(FileReadString(handle));
   tp1             = StringToDouble(FileReadString(handle));
   tp2             = StringToDouble(FileReadString(handle));
   tp3             = StringToDouble(FileReadString(handle));
   stamp           = FileReadString(handle);
   FileClose(handle);

   return (version == "1" && symbol != "" && direction != "");
}

void DrawLevel(const string key, const string caption,
               const double price, const color lineColor,
               const ENUM_LINE_STYLE style)
{
   if(price <= 0.0)
      return;

   string lineName = PREFIX + key;
   if(ObjectCreate(0, lineName, OBJ_HLINE, 0, 0, price))
   {
      ObjectSetInteger(0, lineName, OBJPROP_COLOR, lineColor);
      ObjectSetInteger(0, lineName, OBJPROP_STYLE, style);
      ObjectSetInteger(0, lineName, OBJPROP_WIDTH, 2);
      ObjectSetInteger(0, lineName, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, lineName, OBJPROP_HIDDEN, true);
   }

   datetime labelTime = TimeCurrent() + (datetime)(PeriodSeconds(_Period) * InpLabelBarsAhead);
   string textName = PREFIX + key + "_LABEL";
   if(ObjectCreate(0, textName, OBJ_TEXT, 0, labelTime, price))
   {
      ObjectSetString(0, textName, OBJPROP_TEXT, caption + "  " +
                      DoubleToString(price, (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS)));
      ObjectSetInteger(0, textName, OBJPROP_COLOR, lineColor);
      ObjectSetInteger(0, textName, OBJPROP_FONTSIZE, 9);
      ObjectSetInteger(0, textName, OBJPROP_ANCHOR, ANCHOR_LEFT);
      ObjectSetInteger(0, textName, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, textName, OBJPROP_HIDDEN, true);
   }
}

void DrawAnnotations()
{
   int handle = FileOpen(InpAnalysisFile, FILE_READ|FILE_CSV|FILE_COMMON|FILE_ANSI, '|');
   if(handle == INVALID_HANDLE) return;
   int count = 0;
   while(!FileIsEnding(handle) && count < 80)
   {
      string key = FileReadString(handle);
      if(FileIsEnding(handle)) break;
      string priceText = FileReadString(handle);
      string caption = FileReadString(handle);
      string direction = FileReadString(handle);
      string kind = FileReadString(handle);
      double price = StringToDouble(priceText);
      if(price <= 0.0 || key == "") continue;
      color lineColor = clrSilver;
      if(direction == "BUY") lineColor = clrLimeGreen;
      else if(direction == "SELL") lineColor = clrTomato;
      else if(kind == "FIBONACCI") lineColor = clrGold;
      string objectName = PREFIX + "AN_" + key;
      if(ObjectCreate(0, objectName, OBJ_HLINE, 0, 0, price))
      {
         ObjectSetInteger(0, objectName, OBJPROP_COLOR, lineColor);
         ObjectSetInteger(0, objectName, OBJPROP_STYLE, STYLE_DOT);
         ObjectSetInteger(0, objectName, OBJPROP_WIDTH, 1);
         ObjectSetInteger(0, objectName, OBJPROP_SELECTABLE, false);
         ObjectSetInteger(0, objectName, OBJPROP_HIDDEN, true);
      }
      datetime labelTime = TimeCurrent() + (datetime)(PeriodSeconds(_Period) * InpLabelBarsAhead);
      string labelName = objectName + "_LABEL";
      if(ObjectCreate(0, labelName, OBJ_TEXT, 0, labelTime, price))
      {
         ObjectSetString(0, labelName, OBJPROP_TEXT, caption);
         ObjectSetInteger(0, labelName, OBJPROP_COLOR, lineColor);
         ObjectSetInteger(0, labelName, OBJPROP_FONTSIZE, 8);
         ObjectSetInteger(0, labelName, OBJPROP_ANCHOR, ANCHOR_LEFT);
         ObjectSetInteger(0, labelName, OBJPROP_SELECTABLE, false);
         ObjectSetInteger(0, labelName, OBJPROP_HIDDEN, true);
      }
      count++;
   }
   FileClose(handle);
}

void RefreshOverlay()
{
   string symbol, direction, stamp;
   double entry=0, sl=0, tp1=0, tp2=0, tp3=0;
   if(!ReadSignal(symbol, direction, entry, sl, tp1, tp2, tp3, stamp))
   {
      ClearOverlay();
      lastStamp = "";
      ChartRedraw(0);
      return;
   }

   if(stamp == lastStamp)
      return;
   lastStamp = stamp;

   // Accept broker suffixes such as XAUUSD.a while preventing cross-symbol overlays.
   ClearOverlay();
   if(StringFind(_Symbol, symbol) != 0)
   {
      ChartRedraw(0);
      return;
   }

   if(direction != "BUY" && direction != "SELL")
   {
      DrawAnnotations();
      ChartRedraw(0);
      return;
   }

   DrawLevel("ENTRY", "ENTRY", entry, clrGold, STYLE_SOLID);
   DrawLevel("SL", "STOP LOSS", sl, clrTomato, STYLE_DASH);
   DrawLevel("TP1", "TAKE PROFIT 1", tp1, clrLimeGreen, STYLE_DOT);
   DrawLevel("TP2", "TAKE PROFIT 2", tp2, clrLimeGreen, STYLE_DOT);
   DrawLevel("TP3", "TAKE PROFIT 3", tp3, clrLimeGreen, STYLE_DOT);
   DrawAnnotations();
   ChartRedraw(0);
}

int OnInit()
{
   // Reserve chart space to the right so labels do not cover live candles.
   ChartSetInteger(0, CHART_SHIFT, true);
   ChartSetDouble(0, CHART_SHIFT_SIZE, 20.0);
   EventSetTimer(1);
   RefreshOverlay();
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   ClearOverlay();
   ChartRedraw(0);
}

void OnTimer()
{
   RefreshOverlay();
}

void OnTick()
{
   // Timer-based file polling keeps the overlay responsive on quiet markets too.
}
