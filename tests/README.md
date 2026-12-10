# Testlar

Bu testlar tizimni **brauzer orqali**, haqiqiy foydalanuvchi kabi tekshiradi:
sahifani ochadi, tugmani bosadi, forma to'ldiradi va natijani solishtiradi.
Shu bilan birga serverga to'g'ridan-to'g'ri so'rov ham yuboradi.

Har bir test bugungacha topilgan aniq xatolarni qaytib kelmasligi uchun
yozilgan. Masalan `test_calc.py` — kamomad hisobidagi xato, `test_balance.py` —
spravochnik va boshqaruv panelidagi sonlarning mos kelmasligi.

## Birinchi marta sozlash

Playwright kerak — u brauzerni boshqaradi:

```powershell
pip install playwright
python -m playwright install chromium
```

Bu bir martalik ish, taxminan 150 MB yuklab oladi.

## Ishga tushirish

Avval server ishlab turgan bo'lsin (boshqa oynada):

```powershell
cd api
.\start.ps1
```

Keyin yangi oynada:

```powershell
cd tests
python run_all.py
```

Natija shunday ko'rinadi:

```
Server: http://127.0.0.1:8000
Testlar: 25 ta

test_proto.py           o'tdi
test_refs.py            o'tdi
...
----------------------------------------------------
O'tdi: 25 ta, xato: 0 ta (94 soniya)
```

Bitta testni yuritish:

```powershell
python run_all.py balance        # nomida "balance" bor testlar
python test_calc.py              # to'g'ridan-to'g'ri
```

Server boshqa portda bo'lsa:

```powershell
$env:FLUXO_URL = "http://127.0.0.1:8010"
python run_all.py
```

## Qachon yuritish kerak

**Har bir o'zgarishdan keyin, commit qilishdan oldin.** Bir necha daqiqa vaqt
oladi, lekin buzilgan narsani darhol ko'rsatadi.

## Testlar nimani tekshiradi

| Fayl | Mavzu |
|---|---|
| `test_proto.py` | Adapter yuklanadimi, serverga kirish, spravochniklar keladimi |
| `test_refs.py` | Spravochniklarni serverga yozish va qayta o'qish |
| `test_refs_ui.py` | Ma'lumotnomalar sahifasidan tugma bosib qo'shish |
| `test_fixes.py` | Ro'yxat shakllari, STIR, sessiyaning saqlanishi |
| `test_tankproduct.py` | Rezervuarga biriktirilgan mahsulot cheklovi |
| `test_balance.py` | Qoldiq = o'lchov + kirim − chiqim; panel va spravochnik mosligi |
| `test_user4.py` | Bir nechta bazada ishlash |
| `test_calc.py` | Kamomad/ortiqcha hisobi va me'yor ogohlantirishi |
| `test_proto_save.py` | Prototip formasidan hujjat saqlash |
| `test_users.py` | Foydalanuvchilar, rollar, parol qoidalari, mehmon cheklovi |
| `test_users_ui.py` | Login sozlamalari sahifasi |
| `test_shifts.py` | Smena: bazaga bog'lanish, shaxsiy parol, bitta operator — bitta smena, vaqtincha ochish |
| `test_shifts_ui.py` | Smena interfeysda: baza tanlash, ochish/yopish, admin ruxsati |
| `test_unfinished_ui.py` | Tugallanmagan hujjatlar kartochkasi, provodka, admin qarori, jurnaldan o'chirish |
| `test_two_tabs_ui.py` | Bitta brauzerda admin va operator oynalari bir-biriga xalaqit bermaydi |
| `test_refs_save_ui.py` | Spravochnikni saqlash o'zgarmagan me'yorlarni qayta yubormaydi |
| `test_tank_volume.py` | Rezervuar hajmi litrda (o'lchovsiz ham), panelda to'g'ri foiz |
| `test_capacity.py` | Sig'imdan ortiq kirim rad etiladi: admin tasdig'i va parallel kirimlar bilan ham |
| `test_tank_nomenclature.py` | Nomenklatura rezervuardan olinadi; operator faqat smenasi bazasida ishlaydi |
| `test_workflow.py` | T4: boshqaning tugallanmagan hujjati ko'rinmaydi, o'tkazmani faqat muallif qiladi, rad etish qoralamaga qaytaradi, parallel o'tkazma |
| `test_ref_rights.py` | T2: operator spravochnikka faqat ochiq smenasi bazasida yozadi; umumiy spravochnik; tiklash faqat admin; boshqa baza mahsuloti rezervuarga biriktirilmaydi |
| `test_norms.py` | T6: me'yorni tahrirlash, o'chirish = arxivlash, qayta kiritish, me'yorsiz hujjatda ogohlantirish, interfeys tugmalari |
| `test_tank_measure.py` | T7: kg / litr / zichlikdan uchinchisini hisoblash, moslik (0,1%), noto'g'ri qiymatlar, formadagi "avto" maydon |
| `test_archive.py` | T1: admin arxivni ko'radi va tiklaydi (id va bog'lanishlar saqlanadi), konfliktlar (409), operator/mehmon — 403, "Arxiv" bo'limi |
| `test_i18n.py` | T5: barcha sahifa, forma va oynalar ikkala tilda — o'zbekchada kirill va "provodka" yo'q, ruschada tarjimasiz matn yo'q; server xabarlari va toastlar tarjimasi |

## Eslatma

Testlar **haqiqiy bazaga yozadi** — sinov foydalanuvchilari va hujjatlar
qo'shiladi. Ishlab chiqarish bazasida yuritmang.

Ba'zi testlar ketma-ket bog'liq: `run_all.py` ularni to'g'ri tartibda yuritadi.
Alohida yuritganda "rezervuar topilmadi" kabi xato chiqsa, avval `run_all.py`
ni to'liq yuriting.

## Testlar o'z ma'lumotini o'zi yaratadi

`fixtures.py` har bir testga kerakli muhitni tayyorlaydi:

- `TEST-Baza` — sinov bazasi
- `TEST-Mahsulot` — zichligi 0.800
- `TEST-R1` — RVS, sig'imi 1 000 000 litr
- o'sha bazada ochiq smena

Shuning uchun testlar sizning haqiqiy bazalaringizga ("Zirabod", 1019, 1020)
tegmaydi va ularni o'zgartirmaydi. Testdan keyin `TEST-` bilan boshlanadigan
yozuvlar spravochnikda qolib ketadi — ularni xohlagan vaqtda arxivlasangiz
bo'ladi.

`setup()` ga qoldiq va me'yorni uzatish mumkin:

```python
ctx = fixtures.setup(balance_kg=50_000, norm_percent=10)
```
