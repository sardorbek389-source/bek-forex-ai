# BEK FOREX AI — MT5 ulanishi va grafik overlay

## Qanday ishlaydi

1. MT5 terminali kompyuterda ochiq va broker/demo hisobiga kirilgan bo‘lsin. BEK FOREX AI faqat bozor ma’lumotlarini o‘qiydi; BUY/SELL order ochmaydi.
2. BEK FOREX AI desktop ilovasini oching va **MT5'NI ULASH** tugmasini bosing. Ilova avval saqlangan terminal yo‘lini, keyin MT5 Python integratsiyasida allaqachon ochiq turgan terminalni aniqlaydi. Terminal yopiq bo‘lsa, topilgan terminalni ishga tushiradi. Birinchi marta topilmasa, terminal64.exe manzilini bir marta tanlaysiz; u saqlanadi.
3. Ulanish bridge orqali faqat tanlangan terminalga amalga oshadi. XAUUSD nomi brokerda XAUUSD.a yoki XAUUSDm kabi bo‘lsa, ilova mos nomni topishga urinadi. Topilmasa, Market Watch'dagi aniq nom/mapping kerak bo‘ladi.
4. Ilova M1, M5, M15, M30, H1, H4 va D1 kontekstini hisoblaydi. Entry timeframe tanlovi M1, M5, M10, M15, M30, H1, H4 yoki D1 bo‘lishi mumkin. Yangi yopilgan shamni har 5 soniyada tekshiradi va yangi sham paydo bo‘lganda qayta tahlil qiladi.
5. Tahlil natijalari ilova hisobotida pattern nomi, yo‘nalish, holat va indikator qiymatlari bilan ko‘rsatiladi. ENTRY/SL/TP darajalari va 80 tagacha gorizontal narx belgilari MT5 Common Files orqali overlay'ga uzatiladi.

## Grafik overlay'ni o‘rnatish

1. BEK FOREX AI o‘rnatilgan papkadan **MT5 Integration** papkasini oching.
2. MT5 terminalida **File → Open Data Folder** ni bosing.
3. **MQL5 → Experts** papkasiga BEK_FOREX_AI_Overlay.mq5 faylini nusxalang.
4. MetaEditor'da faylni ochib **F7** bosing; kompilyatsiya muvaffaqiyatli tugashi kerak.
5. MT5'da Navigator → Expert Advisors → Refresh qiling.
6. **BEK_FOREX_AI_Overlay** EA'ni XAUUSD grafikiga qo‘ying.

## Xavfsizlik va cheklovlar

- Bridge faqat 127.0.0.1 loopback manzilida ishlaydi; portni internetga ochmang.
- Overlay faqat grafik obyektlarini chizadi. Hech qachon order ochmaydi, o‘zgartirmaydi yoki yopmaydi.
- Elliott, harmonik, Gann, Wyckoff/VSA va ayrim SMC/ICT natijalari soddalashtirilgan OHLC/tick-volume heuristik kandidatlardir; kafolatlangan pattern yoki signal emas.
- Haqiqiy footprint/CVD, Level-2 order book, futures open interest/COT va cross-market data broker yoki alohida data feed bermasa mavjud bo‘lmaydi. Ilova bunday ma’lumotni o‘ylab topmaydi.
- MT5 brokerga ulanmagan, quote eskirgan yoki yopilgan shamlar yetarli bo‘lmasa, signal bloklanadi.
- MetaEditor kompilyatsiyasi va haqiqiy demo hisobidagi yakuniy ulanish sinovi Windows kompyuterida tekshirilishi shart.