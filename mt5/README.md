# BEK FOREX AI — MT5 ulanishi va grafik overlay

## Qanday ishlaydi

1. Birinchi marta MT5 terminalini oching va demo hisobga kiring. BEK FOREX AI faqat bozor narxlari va shamlarini o'qiydi; kompyuterdan BUY/SELL order ochmaydi. Demo hisob narx ma'lumotlari uchun yetarli.
2. MT5'da login ma'lumotlarini saqlashni yoqing. BEK FOREX AI MT5'ning lokal Python integratsiyasi orqali shu terminaldan ma'lumot oladi; alohida API kalit yoki Twelve Data obunasi kerak emas.
3. BEK FOREX AI desktop ilovasini ishga tushiring. Birinchi ochilganda **MT5'NI ULASH** tugmasini bosing. Ulanish uzilsa **QAYTA ULASH** tugmasi paydo bo'ladi. Ilova MT5 terminaliga lokal, faqat o'qish huquqidagi bridge orqali ulanadi.
4. Ilova tanlangan timeframe (1m, 5m yoki 15m) bo'yicha yangi yopilgan shamni har 5 soniyada tekshiradi. Yangi sham aniqlanganda tahlilni avtomatik boshlaydi. Istalgan vaqtda **TAHLIL QILISH** tugmasini qo'lda ham bosish mumkin.
5. Tahlil natijasi ENTRY, SL va TP1–TP3 darajalarini o'z ichiga olsa, u MT5 umumiy Common Files papkasiga yoziladi.

## Grafik overlay'ni o'rnatish

1. BEK FOREX AI o'rnatilgan papkadan **MT5 Integration** papkasini oching.
2. MT5 terminalida **File → Open Data Folder** ni bosing.
3. **MQL5 → Experts** papkasini oching va `BEK_FOREX_AI_Overlay.mq5` faylini shu yerga nusxalang.
4. MetaEditor'da faylni ochib **F7** bosing. Kompilyatsiya xatosiz tugashi kerak.
5. MT5'da Navigator → Expert Advisors → Refresh qiling.
6. **BEK_FOREX_AI_Overlay** EA'ni kerakli XAUUSD grafikiga tashlang.
7. BEK FOREX AI ilovasi ishlayotganida chiziqlar avtomatik yangilanadi. Ilova yopilganda eski darajalar tozalanadi.

## Xavfsizlik va cheklovlar

- Bridge faqat `127.0.0.1` loopback manzilida ishlaydi; portni internetga ochmang.
- Overlay faqat ENTRY/SL/TP chiziqlarini chizadi. Hech qachon order ochmaydi, o'zgartirmaydi yoki yopmaydi.
- MT5 brokerga ulanmagan, quote eskirgan yoki yopilgan shamlar yetarli bo'lmasa, signal bloklanadi.
- Ilova tanlangan timeframe'ning yangi yopilgan shamida avtomatik tahlil qiladi; tahlil davom etayotganida kelgan keyingi shamlar oxirgi tahlil tugagach qayta tekshiriladi.
- Windows startup opsiyasi yoqilgan bo'lsa, BEK FOREX AI Windows login paytida ishga tushadi. MT5 Python integratsiyasi terminalni ishga tushirishga urinadi; broker sessiyasi saqlanmagan bo'lsa, MT5 ichida qayta login qilish kerak.
- MetaEditor kompilyatsiyasi va broker demo hisobidagi yakuniy tekshiruv foydalanuvchining Windows kompyuterida bajarilishi shart.
