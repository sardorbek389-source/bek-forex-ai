#property strict
#property version "1.00"
#property description "BEK GOLD AI analysis-only MT5 chart assistant. No trade execution."

input int BarsToScan=250;
input int SwingLookback=12;
input bool DrawFibonacci=true;
input bool DrawFVG=true;
input bool DrawOrderBlock=true;
input bool DrawScenario=true;
input bool AutoAnalyzeOnNewM1Bar=true;
input int ConfirmedBarsRequired=3;
input bool UsePythonEngine=true;
input string PythonAnalysisURL="http://127.0.0.1:8765/api/panel-analysis?symbol=XAUUSD";
input string BridgeToken="CHANGE_ME";
input color BuyColor=clrLimeGreen;
input color SellColor=clrTomato;

string P="BEK_GOLD_AI_";
string BTN="BEK_GOLD_AI_ANALYZE", ST="BEK_GOLD_AI_STATUS", DT="BEK_GOLD_AI_DETAILS";
datetime LastAnalysis=0;
datetime LastM1Bar=0;
datetime LastEvidenceBar=0;
int BuyStreak=0, SellStreak=0;

struct TFData { ENUM_TIMEFRAMES tf; int vote; double rsi,atr,close,high,low; string why; };

void Panel()
{
 ObjectDelete(0,BTN); ObjectDelete(0,ST); ObjectDelete(0,DT);
 ObjectCreate(0,BTN,OBJ_BUTTON,0,0,0);
 ObjectSetInteger(0,BTN,OBJPROP_CORNER,CORNER_LEFT_UPPER);
 ObjectSetInteger(0,BTN,OBJPROP_XDISTANCE,14); ObjectSetInteger(0,BTN,OBJPROP_YDISTANCE,18);
 ObjectSetInteger(0,BTN,OBJPROP_XSIZE,170); ObjectSetInteger(0,BTN,OBJPROP_YSIZE,34);
 ObjectSetString(0,BTN,OBJPROP_TEXT,"TAHLIL QILISH");
 ObjectSetInteger(0,BTN,OBJPROP_COLOR,clrWhite); ObjectSetInteger(0,BTN,OBJPROP_BGCOLOR,clrMidnightBlue);
 ObjectSetInteger(0,BTN,OBJPROP_BORDER_COLOR,clrDeepSkyBlue); ObjectSetInteger(0,BTN,OBJPROP_FONTSIZE,10);
 ObjectSetInteger(0,BTN,OBJPROP_HIDDEN,true);
 ObjectCreate(0,ST,OBJ_LABEL,0,0,0);
 ObjectSetInteger(0,ST,OBJPROP_CORNER,CORNER_LEFT_UPPER); ObjectSetInteger(0,ST,OBJPROP_XDISTANCE,14);
 ObjectSetInteger(0,ST,OBJPROP_YDISTANCE,60); ObjectSetInteger(0,ST,OBJPROP_COLOR,clrWhite);
 ObjectSetInteger(0,ST,OBJPROP_FONTSIZE,10); ObjectSetString(0,ST,OBJPROP_TEXT,"BEK GOLD AI | Tayyor");
 ObjectCreate(0,DT,OBJ_LABEL,0,0,0);
 ObjectSetInteger(0,DT,OBJPROP_CORNER,CORNER_LEFT_UPPER); ObjectSetInteger(0,DT,OBJPROP_XDISTANCE,14);
 ObjectSetInteger(0,DT,OBJPROP_YDISTANCE,82); ObjectSetInteger(0,DT,OBJPROP_COLOR,clrLightSteelBlue);
 ObjectSetInteger(0,DT,OBJPROP_FONTSIZE,9); ObjectSetString(0,DT,OBJPROP_TEXT,"XAUUSD | BUY / SELL / WAIT");
}

double BufferValue(int handle,int shift=1)
{
 if(handle==INVALID_HANDLE) return 0;
 double b[]; ArraySetAsSeries(b,true);
 int n=CopyBuffer(handle,0,shift,1,b); IndicatorRelease(handle);
 return n==1?b[0]:0;
}
double EMA(ENUM_TIMEFRAMES tf,int period){return BufferValue(iMA(_Symbol,tf,period,0,MODE_EMA,PRICE_CLOSE));}
double RSI(ENUM_TIMEFRAMES tf){return BufferValue(iRSI(_Symbol,tf,14,PRICE_CLOSE));}
double ATR(ENUM_TIMEFRAMES tf){return BufferValue(iATR(_Symbol,tf,14));}
string TFName(ENUM_TIMEFRAMES tf)
{
 if(tf==PERIOD_M1)return "M1"; if(tf==PERIOD_M5)return "M5"; if(tf==PERIOD_M15)return "M15";
 if(tf==PERIOD_H1)return "H1"; return "H4";
}
bool AnalyzeTF(ENUM_TIMEFRAMES tf,TFData &d)
{
 MqlRates r[]; ArraySetAsSeries(r,true);
 if(CopyRates(_Symbol,tf,1,BarsToScan,r)<205)return false; // closed candles only
 d.tf=tf; d.close=r[0].close; d.rsi=RSI(tf); d.atr=ATR(tf);
 d.high=r[1].high; d.low=r[1].low;
 for(int i=1;i<MathMin(SwingLookback+1,ArraySize(r));i++){d.high=MathMax(d.high,r[i].high);d.low=MathMin(d.low,r[i].low);}
 double e20=EMA(tf,20),e50=EMA(tf,50),e200=EMA(tf,200); int s=0; d.why="";
 if(e20>e50 && e50>e200){s+=2;d.why+="EMA bullish; ";}
 else if(e20<e50 && e50<e200){s-=2;d.why+="EMA bearish; ";}
 if(d.rsi>52 && d.rsi<70){s++;d.why+="RSI bullish;";}
 else if(d.rsi<48 && d.rsi>30){s--;d.why+="RSI bearish;";}
 if(d.close>e20)s++; else if(d.close<e20)s--;
 double range=r[0].high-r[0].low,body=MathAbs(r[0].close-r[0].open);
 if(range>0 && r[0].close>r[0].open && body/range>.60){s++;d.why+="strong bull candle;";}
 if(range>0 && r[0].close<r[0].open && body/range>.60){s--;d.why+="strong bear candle;";}
 if(d.close>d.high){s+=2;d.why+="range breakout up;";}
 if(d.close<d.low){s-=2;d.why+="range breakout down;";}
 d.vote=s>=3?1:s<=-3?-1:0; return true;
}
void HLine(string key,double price,color c,ENUM_LINE_STYLE style,string label)
{
 string n=P+key;ObjectDelete(0,n);if(!ObjectCreate(0,n,OBJ_HLINE,0,0,price))return;
 ObjectSetInteger(0,n,OBJPROP_COLOR,c);ObjectSetInteger(0,n,OBJPROP_STYLE,style);
 ObjectSetInteger(0,n,OBJPROP_WIDTH,1);ObjectSetString(0,n,OBJPROP_TEXT,label+" "+DoubleToString(price,_Digits));
}
void Zone(string key,datetime a,datetime b,double top,double bottom,color c,string tip)
{
 string n=P+key;ObjectDelete(0,n);if(!ObjectCreate(0,n,OBJ_RECTANGLE,0,a,top,b,bottom))return;
 ObjectSetInteger(0,n,OBJPROP_COLOR,c);ObjectSetInteger(0,n,OBJPROP_STYLE,STYLE_DOT);
 ObjectSetInteger(0,n,OBJPROP_FILL,true);ObjectSetInteger(0,n,OBJPROP_BACK,true);ObjectSetString(0,n,OBJPROP_TOOLTIP,tip);
}
void TextAt(string key,datetime t,double p,string s,color c)
{
 string n=P+key;ObjectDelete(0,n);if(!ObjectCreate(0,n,OBJ_TEXT,0,t,p))return;
 ObjectSetString(0,n,OBJPROP_TEXT,s);ObjectSetInteger(0,n,OBJPROP_COLOR,c);ObjectSetInteger(0,n,OBJPROP_FONTSIZE,9);
}
void DrawExtras(MqlRates &r[],bool bull,bool drawOB=true)
{
 int n=ArraySize(r); if(n<10)return;
 datetime future=TimeCurrent()+PeriodSeconds(_Period)*30;
 if(DrawFVG)
 {
  if(r[0].low>r[2].high)Zone("FVG",r[2].time,future,r[0].low,r[2].high,clrDarkSeaGreen,"Bullish FVG heuristic");
  else if(r[0].high<r[2].low)Zone("FVG",r[2].time,future,r[2].low,r[0].high,clrIndianRed,"Bearish FVG heuristic");
 }
 if(DrawOrderBlock && drawOB)
 {
  for(int i=1;i<MathMin(9,n-1);i++)
  {
   double rg=r[i-1].high-r[i-1].low;if(rg<=0)continue;
   bool up=r[i-1].close>r[i-1].open && r[i-1].close-r[i-1].open>rg*.65;
   bool dn=r[i-1].close<r[i-1].open && r[i-1].open-r[i-1].close>rg*.65;
   if(bull && up && r[i].close<r[i].open){Zone("OB",r[i].time,future,r[i].high,r[i].low,clrSeaGreen,"Bullish OB proxy");break;}
   if(!bull && dn && r[i].close>r[i].open){Zone("OB",r[i].time,future,r[i].high,r[i].low,clrFireBrick,"Bearish OB proxy");break;}
  }
 }
}
void Scenario(bool bull,datetime t,double entry,double target)
{
 if(!DrawScenario)return;string n=P+"SCENARIO";
 ObjectDelete(0,n);datetime end=t+PeriodSeconds(_Period)*8;
 if(ObjectCreate(0,n,OBJ_TREND,0,t,entry,end,target))
 {
  ObjectSetInteger(0,n,OBJPROP_COLOR,bull?BuyColor:SellColor);
  ObjectSetInteger(0,n,OBJPROP_STYLE,STYLE_DASH);ObjectSetInteger(0,n,OBJPROP_WIDTH,2);
  ObjectSetInteger(0,n,OBJPROP_RAY_RIGHT,false);ObjectSetInteger(0,n,OBJPROP_ARROWCODE,1);
  TextAt("SCENARIO_LABEL",end,target,"SCENARIO — kafolat emas",bull?BuyColor:SellColor);
 }
}
bool AnalyzeWithPython()
{
 if(BridgeToken=="" || BridgeToken=="CHANGE_ME")
 {
  ObjectSetString(0,ST,OBJPROP_TEXT,"Bridge token sozlanmagan");
  Comment("BEK GOLD AI: BridgeToken ni MT5 EA Inputs ichida sozlang.");
  return false;
 }
 char payload[], response[];
 ArrayResize(payload,0);
 string response_headers="";
 string headers="Authorization: Bearer "+BridgeToken+"\r\n";
 ResetLastError();
 int code=WebRequest("GET",PythonAnalysisURL,headers,8000,payload,response,response_headers);
 if(code!=200)
 {
  string detail=CharArrayToString(response,0,-1,CP_UTF8);
  string msg=StringFormat("Python tahlil xatosi | HTTP %d | MT5 error %d | %s",code,GetLastError(),detail);
  ObjectsDeleteAll(0,P);
  Panel();
  ObjectSetString(0,ST,OBJPROP_TEXT,"PYTHON BRIDGE: ULANISH / DATA XATOSI");
  ObjectSetString(0,DT,OBJPROP_TEXT,"WebRequest ruxsati, bridge va tokenni tekshiring.");
  Comment(msg);
  Print(msg);
  return false;
 }
 string body=CharArrayToString(response,0,-1,CP_UTF8);
 string rows[]; int rowCount=StringSplit(body,StringGetCharacter("\n",0),rows);
 if(rowCount<2)
 {
  ObjectSetString(0,ST,OBJPROP_TEXT,"Python javobi noto'g'ri");
  Comment(body);
  return false;
 }
 string fields[]; int fieldCount=StringSplit(rows[0],StringGetCharacter("|",0),fields);
 if(fieldCount<7 || fields[0]!="RESULT")
 {
  ObjectSetString(0,ST,OBJPROP_TEXT,"Python javob formati xato");
  Comment(body);
  return false;
 }
 string candidateDirection=fields[1];
 datetime evidenceBar=iTime(_Symbol,PERIOD_M1,1); // count each distinct CLOSED M1 candle once
 if(evidenceBar>0 && evidenceBar!=LastEvidenceBar)
 {
  LastEvidenceBar=evidenceBar;
  if(candidateDirection=="BUY"){BuyStreak++;SellStreak=0;}
  else if(candidateDirection=="SELL"){SellStreak++;BuyStreak=0;}
  else {BuyStreak=0;SellStreak=0;}
 }
 string direction=candidateDirection;
 if(candidateDirection=="BUY" && BuyStreak<ConfirmedBarsRequired) direction="WAIT";
 if(candidateDirection=="SELL" && SellStreak<ConfirmedBarsRequired) direction="WAIT";
 double entry=StringToDouble(fields[2]),sl=StringToDouble(fields[3]);
 double tp1=StringToDouble(fields[4]),tp2=StringToDouble(fields[5]),tp3=StringToDouble(fields[6]);
 ObjectsDeleteAll(0,P);
 Panel();
 MqlRates r[]; ArraySetAsSeries(r,true);
 int n=CopyRates(_Symbol,_Period,1,MathMax(BarsToScan,80),r);
 if(n>=30)
 {
  double hi=r[1].high,lo=r[1].low;
  for(int j=1;j<MathMin(SwingLookback+1,n);j++){hi=MathMax(hi,r[j].high);lo=MathMin(lo,r[j].low);}
  HLine("SUPPORT",lo,clrDodgerBlue,STYLE_DOT,"SUPPORT");
  HLine("RESISTANCE",hi,clrOrange,STYLE_DOT,"RESISTANCE");
  DrawExtras(r,direction=="BUY",direction=="BUY" || direction=="SELL");
  if(DrawFibonacci)
  {
   double top=r[0].high,bottom=r[0].low;
   for(int j=1;j<MathMin(60,n);j++){top=MathMax(top,r[j].high);bottom=MathMin(bottom,r[j].low);}
   double span=top-bottom;
   HLine("FIB382",top-span*.382,clrSlateBlue,STYLE_DASH,"FIB 38.2");
   HLine("FIB500",top-span*.5,clrSlateBlue,STYLE_DASH,"FIB 50");
   HLine("FIB618",top-span*.618,clrSlateBlue,STYLE_DASH,"FIB 61.8");
  }
 }
 if(direction=="BUY" || direction=="SELL")
 {
  color sigColor=direction=="BUY"?BuyColor:SellColor;
  HLine("ENTRY",entry,sigColor,STYLE_SOLID,"ENTRY");
  HLine("SL",sl,clrRed,STYLE_SOLID,"SL");
  HLine("TP1",tp1,clrLime,STYLE_DASH,"TP1");
  HLine("TP2",tp2,clrLimeGreen,STYLE_DASH,"TP2");
  HLine("TP3",tp3,clrGreen,STYLE_DASH,"TP3");
  if(n>=30) Scenario(direction=="BUY",r[0].time,entry,tp2);
  ObjectSetString(0,ST,OBJPROP_TEXT,"BEK GOLD AI | "+direction+" | PYTHON 18 FAMILY");
  ObjectSetString(0,DT,OBJPROP_TEXT,"M1/M5/M15/H1/H4 | Python tasdiqladi");
  ObjectSetInteger(0,ST,OBJPROP_COLOR,sigColor);
 }
 else
 {
  ObjectSetString(0,ST,OBJPROP_TEXT,"BEK GOLD AI | DALIL YIG'ILMOQDA");
  ObjectSetInteger(0,ST,OBJPROP_COLOR,clrGold);
  int streak=MathMax(BuyStreak,SellStreak);
  ObjectSetString(0,DT,OBJPROP_TEXT,StringFormat("Tasdiq %d/%d | Python strategiyalari",streak,ConfirmedBarsRequired));
 }
 string report="";
 for(int i=1;i<rowCount;i++)
 {
  if(direction=="WAIT" && StringFind(rows[i],"ENTRY ",0)==0) continue;
  report+=rows[i]+"\n";
 }
 if(candidateDirection=="BUY" || candidateDirection=="SELL")
 {
  if(direction=="WAIT")
  {
   StringReplace(report,"YAKUNIY HOLAT: "+candidateDirection,"NOMZOD: "+candidateDirection+" | dalil yig'ilmoqda");
   report="DALIL YIG'ILMOQDA | "+candidateDirection+" tasdiq "+IntegerToString(MathMax(BuyStreak,SellStreak))+"/"+IntegerToString(ConfirmedBarsRequired)+"\n"+report;
  }
  else
   report="SIGNAL TASDIQLANDI | "+candidateDirection+"\n"+report;
 }
 Comment(report);
 Print(report);
 LastAnalysis=TimeCurrent();
 ChartRedraw();
 return true;
}



void Analyze()
{
 if(StringFind(_Symbol,"XAU")<0 && StringFind(_Symbol,"GOLD")<0){ObjectSetString(0,ST,OBJPROP_TEXT,"XAUUSD/Gold chartini oching.");return;}
 if(UsePythonEngine){AnalyzeWithPython();return;}
 ObjectSetString(0,ST,OBJPROP_TEXT,"Tahlil qilinmoqda...");ChartRedraw();
 ENUM_TIMEFRAMES p[5]={PERIOD_M1,PERIOD_M5,PERIOD_M15,PERIOD_H1,PERIOD_H4};
 TFData d[5];int buy=0,sell=0,valid=0;string report="";
 for(int i=0;i<5;i++)
 {
  if(!AnalyzeTF(p[i],d[i])){report+=TFName(p[i])+": DATA YETARLI EMAS\n";continue;}
  valid++;if(d[i].vote>0)buy++;if(d[i].vote<0)sell++;
  report+=StringFormat("%s %s RSI %.1f | %s\n",TFName(p[i]),d[i].vote>0?"BUY":d[i].vote<0?"SELL":"WAIT",d[i].rsi,d[i].why);
 }
 if(valid<5){ObjectSetString(0,ST,OBJPROP_TEXT,"WAIT | M1/M5/M15/H1/H4 tarixi yetarli emas");ObjectSetString(0,DT,OBJPROP_TEXT,"MT5 chart history yuklanishini kuting.");Print(report);return;}
 bool bullCandidate=d[3].vote>0 && d[4].vote>0 && buy>=3 && sell==0;
 bool bearCandidate=d[3].vote<0 && d[4].vote<0 && sell>=3 && buy==0;
 datetime evidenceBar=iTime(_Symbol,PERIOD_M1,0);
 if(evidenceBar>0 && evidenceBar!=LastEvidenceBar)
 {
  LastEvidenceBar=evidenceBar;
  if(bullCandidate){BuyStreak++;SellStreak=0;}
  else if(bearCandidate){SellStreak++;BuyStreak=0;}
  else {BuyStreak=0;SellStreak=0;}
 }
 bool bull=bullCandidate && BuyStreak>=ConfirmedBarsRequired;
 bool bear=bearCandidate && SellStreak>=ConfirmedBarsRequired;
 string sig=bull?"BUY":bear?"SELL":"DALIL YIG'ILMOQDA";
 ObjectsDeleteAll(0,P);
 MqlRates r[];ArraySetAsSeries(r,true);int n=CopyRates(_Symbol,_Period,1,MathMax(BarsToScan,40),r);
 if(n<30){Panel();ObjectSetString(0,ST,OBJPROP_TEXT,"WAIT | Chart shamlar yetarli emas");return;}
 double hi=r[1].high,lo=r[1].low;
 for(int j=1;j<MathMin(SwingLookback+1,n);j++){hi=MathMax(hi,r[j].high);lo=MathMin(lo,r[j].low);}
 double entry=r[0].close,atr=ATR(_Period),sl=0,tp1=0,tp2=0,tp3=0;
 Panel();HLine("SUPPORT",lo,clrDodgerBlue,STYLE_DOT,"SUPPORT");HLine("RESISTANCE",hi,clrOrange,STYLE_DOT,"RESISTANCE");
 if(DrawFibonacci)
 {
  double top=r[0].high,bottom=r[0].low;for(int j=1;j<MathMin(60,n);j++){top=MathMax(top,r[j].high);bottom=MathMin(bottom,r[j].low);}
  double span=top-bottom;HLine("FIB382",top-span*.382,clrSlateBlue,STYLE_DASH,"FIB 38.2");
  HLine("FIB500",top-span*.5,clrSlateBlue,STYLE_DASH,"FIB 50");HLine("FIB618",top-span*.618,clrSlateBlue,STYLE_DASH,"FIB 61.8");
 }
 DrawExtras(r,bull);
 color c=bull?BuyColor:bear?SellColor:clrGold;
 if(bull||bear)
 {
  double risk=MathMax(atr*1.5,_Point*100);
  if(bull){sl=MathMin(lo-atr*.25,entry-risk);double rr=entry-sl;tp1=entry+rr;tp2=entry+rr*1.5;tp3=entry+rr*2;}
  else{sl=MathMax(hi+atr*.25,entry+risk);double rr=sl-entry;tp1=entry-rr;tp2=entry-rr*1.5;tp3=entry-rr*2;}
  HLine("ENTRY",entry,c,STYLE_SOLID,"ENTRY");HLine("SL",sl,clrRed,STYLE_SOLID,"SL");
  HLine("TP1",tp1,clrLime,STYLE_DASH,"TP1");HLine("TP2",tp2,clrLimeGreen,STYLE_DASH,"TP2");HLine("TP3",tp3,clrGreen,STYLE_DASH,"TP3");
  Scenario(bull,r[0].time,entry,tp2);
 }
 ObjectSetString(0,ST,OBJPROP_TEXT,"BEK GOLD AI | "+sig+" | 5/5 TF");
 ObjectSetInteger(0,ST,OBJPROP_COLOR,c);
 if(!bull && !bear)
 {
  int streak=MathMax(BuyStreak,SellStreak);
  string candidate=bullCandidate?"BUY dalillari mos":bearCandidate?"SELL dalillari mos":"Yo'nalish hali tasdiqlanmadi";
  ObjectSetString(0,DT,OBJPROP_TEXT,StringFormat("%s | tasdiq %d/%d",candidate,streak,ConfirmedBarsRequired));
  report+=StringFormat("\nHOLAT: DALIL YIG'ILMOQDA | BUY %d SELL %d | tasdiq %d/%d\n",buy,sell,streak,ConfirmedBarsRequired);
  report+="Entry/SL/TP hozircha chizilmadi. Keyingi M1 sham yopilganda qayta tekshiriladi.";
 }
 else
 {
  ObjectSetString(0,DT,OBJPROP_TEXT,StringFormat("%s tasdiqlandi | BUY %d SELL %d",sig,buy,sell));
  report+=StringFormat("\nTASDIQLANGAN SIGNAL: %s | BUY %d SELL %d\nSupport %.2f Resistance %.2f\n",sig,buy,sell,lo,hi);
  report+=StringFormat("Entry %.2f SL %.2f TP1 %.2f TP2 %.2f TP3 %.2f\n",entry,sl,tp1,tp2,tp3);
  report+="Scenario is illustrative only. No orders are sent.";
 }
 Comment(report);
 Print(report);LastAnalysis=TimeCurrent();ChartRedraw();
}
int OnInit(){Panel();LastM1Bar=iTime(_Symbol,PERIOD_M1,0);return INIT_SUCCEEDED;}
void OnDeinit(const int reason){ObjectsDeleteAll(0,P);ObjectDelete(0,BTN);ObjectDelete(0,ST);ObjectDelete(0,DT);Comment(\"\");}
void OnTick()
{
 if(!AutoAnalyzeOnNewM1Bar)return;
 datetime bar=iTime(_Symbol,PERIOD_M1,0);
 if(bar>0 && bar!=LastM1Bar)
 {
  LastM1Bar=bar;
  Analyze();
 }
}
void OnChartEvent(const int id,const long &lp,const double &dp,const string &sp)
{
 if(id==CHARTEVENT_OBJECT_CLICK && sp==BTN){ObjectSetInteger(0,BTN,OBJPROP_STATE,false);Analyze();}
}
