# Fluxo — yo'riqnoma

Bu fayl har bir yangi sessiyada avtomatik o'qiladi. Maqsadi: loyihani qayta
tushuntirishga vaqt ketmasin.

## Loyiha haqida

Fluxo — neft mahsulotlarini bazada va zavodda boshqarish tizimi.
Buyurtmachi: Petrochem Sphere LLC. Pilot: **Техночем zavodi**.

Tizim tahlilchisi — **Nodirbek Shodiyev**, loyihaning biznes mantiqi egasi.
U dasturchi emas: qarorlarni u qabul qiladi, kodni Claude yozadi.

### Ish uslubi

- **O'zbek tilida, lotin alifbosida** yozish. Kirill harflarini aralashtirmaslik.
- To'liq sharh va uzun tahlil kerak emas — qilingan ishni qisqa izohlash va
  keyingi qadamni aniq aytish kifoya.
- Tushuntirishlar amaliy va misolli bo'lsin, mavhum nazariya emas.
- Yangi tushuncha izohlanganda avval qisqa, daftarga yozsa bo'ladigan ta'rif,
  chuqurroq tafsilot faqat so'ralganda.
- **Biznes qarorini o'zboshimchalik bilan qabul qilmaslik.** Mantiq noaniq
  bo'lsa — so'rash. Oldin taxmin qilib ish ko'rilgani jiddiy xatolarga olib kelgan.

## Arxitektura

```
Brauzer (prototip)  →  FastAPI (uvicorn :8000)  →  PostgreSQL (:5432)
      index.html              api/                    neftbaza sxemasi
```

| Qism | Texnologiya |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2.0 (async), asyncpg |
| Baza | PostgreSQL 16, `neftbaza` sxemasi |
| Migratsiyalar | Alembic (`api/migrations/`) |
| Kirish | JWT (PyJWT) + bcrypt |
| Frontend | Toza JavaScript, ramkasiz — `index.html` (bitta fayl, ~4300 qator) |

### Muhim fayllar

| Fayl | Vazifasi |
|---|---|
| `index.html` | Fluxo prototipi — dizayn, formalar, biznes logika. Bitta o'zi yetarli fayl |
| `assets/js/api-adapter.js` | Prototipni serverga ulaydigan qatlam (pastga qarang) |
| `api/main.py` | Hujjatlar, provodka, jurnal, statik fayllar |
| `api/doc_spec.py` | 8 ta operatsiya ta'rifi va hisob-kitob formulasi |
| `api/lifecycle.py` | Hujjat hayot sikli va shubha qoidalari |
| `api/refs.py` | Spravochniklar: mahsulot, kontragent, rezervuar, neftbaza, ro'yxatlar, me'yorlar |
| `api/users.py` | Foydalanuvchilar, rollar, parollar |
| `api/shifts.py` | Smenalar: ochish/yopish, shaxsiy parol, vaqtincha ochib berish |
| `api/common.py` | Neftbaza doirasi (`depot_scope`), xato matnlari |

### API adapteri — eng muhim g'oya

Prototip ma'lumotlarni brauzerda saqlar edi. `assets/js/api-adapter.js`
o'sha saqlash qatlamini serverga almashtiradi:

- `DB` — oldingidek xotiradagi nusxa, interfeys undan o'qiydi
- `loadDB()` — serverdan o'qiydi
- `saveDoc()`, `persist('refs')` — serverga yozadi
- Prototipning `index.html` fayliga deyarli tegilmaydi

Shuning uchun **yangi funksiya qo'shishda avval adapterga qaralsin** — ko'p
holatda `index.html` ni o'zgartirmasdan ish bitadi.

Prototipdagi hujjat turlari API operatsiyalariga shunday mos keladi:

| Prototip | API |
|---|---|
| prihodAvto / rashodAvto | receipt_auto / shipment_auto |
| prihodVagon / rashodVagon | receipt_wagon / shipment_wagon |
| sUstanovki / vUstanovku | receipt_unit / shipment_unit |
| izlishka / spisaniya | surplus / shortage |

Maydonlar xaritasi adapterdagi `FIELD_MAP` da.

**Diqqat:** adapterdagi hujjat `id` si **matn** (`"15"`), raqam emas. Prototip
jurnali id ni tugmaga matn qilib yozadi va `===` bilan qidiradi — raqam
bo'lsa o'chirish va tahrirlash jimgina hech narsa qilmaydi. Server bilan
ishlashda `serverId` (raqam) ishlatiladi.

## Qabul qilingan biznes qoidalari

Bular foydalanuvchi bilan kelishilgan. O'zgartirishdan oldin so'rash kerak.

**Hujjat hayot sikli**

```
qoralama → provodka qilingan → (smena yopildi) qulflangan
    ↓ shubhali bo'lsa
tasdiq kutadi → administrator qarori
```

- Yuk holati "yo'lda" bo'lsa hujjat qoralama bo'lib qoladi, fakt maydonlari
  yashiriladi. "Yetib kelgan" ga o'tganda fakt talab qilinadi.
- Qoralamani tahrirlash mumkin (`PATCH /documents/{id}`).
- Saqlash va provodka — alohida bosqichlar. Boshqaruv panelidagi
  "Tugallanmagan hujjatlar" kartochkasida operator qoralamani provodka
  qiladi, administrator tasdiq kutayotganini tasdiqlaydi yoki rad etadi
  (rad etilgan hujjat bekor qilinadi). Shubha sabablari audit jurnaliga
  (`sent_for_approval`) yoziladi va jurnalda `approval_reasons` bo'lib keladi.
- Interfeysda "o'chirish" = serverda bekor qilish (`cancelled`). Faqat
  qoralama bekor qilinadi; bekor qilingan hujjat jurnallarda ko'rinmaydi.

**Kamomad va ortiqcha**

- Kamomad/ortiqcha — **to'liq farq** (fakt − nakladnoy), me'yordan qat'i nazar
  ko'rsatiladi.
- Rezervuarga **har doim fakt miqdori** yoziladi. Nakladnoyni yozish qoldiqni
  oshirib yuboradi va o'lchovda yo'qdan kamomad chiqaradi.
- Me'yor farqni yashirmaydi, balki tasniflaydi: ichida bo'lsa tabiiy yo'qotish,
  oshsa — dalolatnoma kerakligi haqida ogohlantirish. Hujjat baribir o'tadi.
- Vagon uchun me'yor doimiy 0.65%. Avtotransportda me'yor spravochnikdan olinadi.

**Rezervuar qoldig'i**

```
qoldiq = oxirgi qo'lda o'lchov (sof og'irlik)
         + o'lchovdan keyingi kirimlar
         − o'lchovdan keyingi chiqimlar
```

- O'lchov `tanks.measured_*` ustunlarida, vaqti `measured_at` da.
- Qoldiq **kg va litrda** bitta funksiyada: `api/balance.py` (`tank_balance`).
  Litr harakatlar jurnalidagi `volume_l` dan yig'iladi, zichlikdan taxmin
  qilinmaydi — o'lchovsiz rezervuar ham panelda to'g'ri foiz bilan ko'rinadi.
- Spravochnik jadvali ham, Boshqaruv paneli ham shu bitta hisobni o'qiydi.
- Sig'im **litrda**. "Rezervuar sig'imi" maydonida `200000` → 200 000 litr,
  `V-250` → 250 000 litr.
- To'lish foizi **hajm bo'yicha** o'lchanadi, og'irlik bo'yicha emas.
- **Sig'im — mutlaq chegara.** Yangi hajm = joriy hajm + kirim hajmi (litr).
  Sig'imdan oshsa provodka 409 bilan rad etiladi, admin tasdig'i ham chetlab
  o'tolmaydi. Tekshiruv rezervuar FOR UPDATE bloklangandan keyin bajariladi
  (parallel kirimlar ham himoyalangan). 98–100% oralig'i — shubhali, admin
  tasdig'i bilan o'tadi.

**Rezervuar va mahsulot**

Hujjat mahsuloti **rezervuardan olinadi** (`main.tank_product_id`). Formada
nomenklatura avtomatik va qulflangan (`index.html`: `nomenclatureOptionsHtml`,
`onDocReservoirChange`). Boshqa product_id yuborilsa — 422. Mahsuloti
biriktirilmagan rezervuarga kirim ham, chiqim ham rad etiladi. Qoralamani
boshqa bazaga ko'chirib bo'lmaydi. Mavjud ma'lumotni tekshirish:
`api/check_tank_products.py` (faqat o'qiydi).

**Operatorning ish bazasi**

Operator hujjatni faqat **o'z ochiq smenasi bazasida** kiritadi
(`main.operator_shift`), API orqali ham. Formada Neftbaza smena bazasi bilan
to'ldiriladi va qulflanadi (`formLockedBase`). Admin bazani o'zi tanlaydi.

**Spravochnikka yozish huquqi (T2)**

Qoidalar bitta joyda — `api/ref_rights.py`:
- admin — hamma bazada, hamma amal (arxivdan tiklash ham);
- operator — faqat ochiq smenasi bazasida (S1, S11): rezervuar, kalibrovka,
  me'yor, bazali nomenklatura. `depot_id` yuborilmasa smena bazasi qo'yiladi,
  boshqa baza → 403. Mavjud yozuvning bazasi ham tekshiriladi;
- umumiy spravochnik (kontragent, ro'yxat qiymatlari, bazasiz nomenklatura) —
  operator yaratadi, tahrirlaydi, arxivlaydi; **tiklash — faqat admin** (S2);
- neftbazalarning o'zi — faqat admin; mehmon — hech narsa.
Interfeysda operator uchun "Neftbaza" maydoni smena bazasi bilan qulflangan.
Umumiy mahsulot interfeysda bazasiz (`base: ''`) ko'rsatiladi va hech qachon
bazaga avtomatik biriktirilmaydi (avval "birinchi bazaga" yozilib ketardi).

**Me'yoriy yo'qotish (T6)**

O'chirish = arxivlash (`loss_norms.is_active`, migratsiya 0008) + audit.
Hisob faqat **faol** me'yorni oladi (`main.active_norm`). Me'yor yo'q bo'lsa
0% olinadi va o'tkazmada ogohlantirish chiqadi (S8). Eski hujjatlar
o'zgarmaydi — foiz hujjat qatorida (`norm_pct`). `GET /refs/loss-norms`
standart faqat faollarini beradi, `include_archived=true` — hammasini.

**Kg / litr / zichlik (T7)**

Bitta hisob: serverda `doc_spec.solve_mass_volume_density`, interfeysda
`rescalAutoCalc` (index.html). Istalgan ikkitasidan uchinchisi; uchalasi
kelsa — 0,1% moslik (S9); manfiy yo'q; zichlik 0 < z < 10; yaxlitlash kg/l —
3 xona, zichlik — 4 xona. Hisoblangan maydon formada "avto" belgili.

**Arxiv (T1)**

Arxivlash = soft delete (`is_active=false`, rezervuarda `status='decommissioned'`),
jismonan o'chirish emas. Modul — `api/archive.py`:
- `GET /archive?kind=` — barcha turlar (depots, products, counterparties,
  tanks, lookups, loss_norms, users), faqat admin;
- `POST /archive/{kind}/{id}/restore` — o'sha id bilan qayta faollashtiradi
  (bog'lanishlar saqlanadi), audit `restored`, faqat admin;
- konflikt (`restore_conflict`, 409): ota neftbaza / mahsulot arxivda,
  faollar orasida nom (kod, STIR) band, foydalanuvchi bazasi arxivda,
  yozuv arxivda emas. PATCH orqali qayta faollashtirishda ham shu tekshiruv;
- ro'yxatlar (`/refs/*`): operator va mehmonga arxiv **hech qachon**
  qaytmaydi; admin uchun standart — qaytadi (adapter arxivdagini nom bo'yicha
  qaytaradi, shunga tayanadi), `include_archived=false` bilan o'chiriladi.
Interfeys: Ma'lumotnomalar → "Arxiv" (faqat admin): tur filtri, qidiruv,
"Tiklash" + tasdiq; konflikt sababi toast'da.

**Tillar — o'zbek va rus (T5)**

Manba matnlar o'zbekcha (lotin). Rus tili — `assets/js/i18n-ru.js` (yagona
joy, index.html dan chiqarilgan): `D` — aniq iboralar, `CR` — katta harfli
sarlavhalar, `P`/`S` — dinamik andozalar, `T` — **shablonlar** (server va
interfeys xabarlari: o'zbekcha `{}` o'rinlari bilan, ruscha `{1}`, `{2}`).
"yorliq: xabar" va "... — va yana N ta xabar" qismlab tarjima qilinadi.
Yangi chizilgan elementlar MutationObserver bilan tarjima qilinadi.
- Yangi interfeys matni yoki server xabari qo'shilsa — `i18n-ru.js` ga ham
  qo'shing. `tests/test_i18n.py` barcha sahifa/forma/oynalarni ikkala tilda
  aylanadi, `api/*.py` dagi xabarlarni va `toast()/askConfirm()/notes.push()`
  matnlarini avtomatik yig'adi: tarjimasizi bo'lsa — yiqiladi.
- O'zbekcha interfeysda kirill harfi va "Provodka" yo'q — "O'tkazma" (test
  tekshiradi). Baza triggeridagi "provodka" `common.db_error_text` da
  almashtiriladi.
- Server xabarlarida ichki kod emas, o'zbekcha nom: holatlar
  (`main.status_text`: qoralama, tasdiq kutmoqda, o'tkazma qilingan ...),
  kontragent va ro'yxat turlari (`archive.py`).
- Tarjima qilinmaydi: ma'lumotlar (rezervuar, mahsulot, kontragent, odam
  nomlari, hujjat raqamlari) va Excel varaq nomlari (S10).

**Rollar**

| Rol | Huquqlar |
|---|---|
| admin | Barcha bazalar, barcha amallar, yopilgan smenadagi hujjatni ham tahrirlaydi |
| operator | O'ziga biriktirilgan bazalarda ishlaydi, smena ochadi |
| guest | Faqat ko'radi; o'z parolidan boshqa hech narsani o'zgartira olmaydi |

Mehmon cheklovi `auth.py` dagi `get_current_user` ichida — bitta joyda,
shuning uchun yangi endpoint qo'shilganda himoya o'z-o'zidan ishlaydi.

**Smena**

- Smena bitta bazaga tegishli. Bitta bazada bir vaqtda bitta ochiq smena.
- Hujjat rezervuar turgan bazaning smenasiga yoziladi.
- **Bitta operatorda bir vaqtda bitta ochiq smena** — bir nechta bazaga
  biriktirilgan bo'lsa ham. Administratorga bu cheklov qo'yilmagan.
- Operator smenani 5 raqamli shaxsiy paroli bilan ochadi, parol serverda
  tekshiriladi. 15 daqiqada 5 ta xato urinishdan keyin kutish kerak.
  Administrator smenani parolsiz ochadi.
- Interfeysda operator faqat o'zi ochgan smenada ishlaydi.
- Administrator yopilgan smenani **belgilangan muddatga** ochib beradi
  (1 daqiqa – 8 soat, interfeysda 30 daq / 1 / 2 / 4 soat). Muddat tugashi
  bilan smena o'z-o'zidan qulflanadi; admin oldinroq ham qulflay oladi.
  Ochib berilgan smenaga unutilgan **yangi hujjat ham** kiritiladi —
  bazadagi `check_shift_open()` triggeri buni ruxsat muddati ichida qabul qiladi.
- Qoidalar `api/shifts.py` boshidagi izohda; `shift_writable()` — "smenaga
  hozir yozish mumkinmi" sharti, bitta joyda.

**Hujjatlar jarayoni (T4)**

- Holatlar: `draft` → `posted`; shubhali bo'lsa `draft` → `pending_approval`
  → admin qarori. Qaror `discrepancy_approvals` jadvalida, yangi holat yo'q.
- Tugallanmagan hujjat (qoralama, tasdiq kutayotgan) — **muallifning shaxsiy
  ishi**: boshqa operator uni ro'yxatda, jurnalda ko'rmaydi; ochsa, o'tkazma,
  tahrir yoki bekor qilsa — 404. Istisno — o'z smenasidagi hujjat (S15):
  ko'radi, tegolmaydi (403). Shart bitta joyda: `main.visible_to()` /
  `is_hidden()`. O'tkazma va bekor qilinganlar baza doirasida hammaga ko'rinadi.
- O'tkazmani **faqat muallif** qiladi (admin ham boshqaning qoralamasini
  o'tkazma qilmaydi — 403). Admin boshqaning qoralamasini favqulodda bekor
  qila oladi (S5) va o'z qoralamasini o'tkazma qiladi.
- Admin tasdiqlasa — darhol o'tkazma (sig'im qayta tekshiriladi). Rad etsa —
  hujjat `draft` bo'lib muallifga qaytadi, sababi `rejection_reason` maydonida
  (oxirgi qaror rad etish bo'lsa). Operator tuzatib qayta o'tkazma qiladi yoki bekor qiladi.
- Kartochka: operator — o'z tugallanmaganlari; admin — barcha tasdiq
  kutayotganlar va o'z qoralamalari. Boshqalarning qoralamalari — jurnalda.
- Audit: `document_posted`, `sent_for_approval`, `discrepancy_approved`,
  `discrepancy_rejected`, `document_cancelled`, `document_updated` —
  har birida `old_status`/`new_status`.

**O'chirish o'rniga arxivlash**

Neftbaza, nomenklatura, kontragent, rezervuar va foydalanuvchi **o'chirilmaydi**,
`is_active=false` (rezervuarda `status`) qilinadi. Ular eski hujjatlarga
bog'langan. Arxivlangan yozuvni qayta qo'shsangiz, nusxa yaratilmaydi — eskisi
qaytariladi.

**Parollar**

- Kirish paroli kamida 8 belgi, shifrlangan, **orqaga o'girilmaydi**
- Smena (shaxsiy) paroli — aniq 5 raqam
- Administrator parolni tiklaydi, lekin ko'ra olmaydi
- Oxirgi faol administratorni arxivlash yoki rolini pasaytirish taqiqlangan

## 09.12.2026 da qabul qilingan qarorlar (9 ta vazifa rejasi)

Reja: `Fluxo texnik audit va reja.docx`. Bosqichlar: 1) T8+T9A ✅,
2) T9B+T3 ✅, 3) T4 ✅, 4) T2+T6+T7 ✅, 5) T1 ✅, 6) T5 ✅.

- S1: ko'p bazali operatorning "o'z bazasi" — ochiq smenasi turgan baza.
- S2: operator o'z bazasidagi va umumiy spravochniklarni (kontragent,
  ro'yxatlar, bazasiz nomenklatura) yaratadi, tahrirlaydi, arxivlaydi.
  Tiklash va neftbazalarning o'zi — faqat admin.
- S3: admin tasdiqlasa — hujjat darhol o'tkazma qilinadi.
- S4: admin rad etsa — hujjat sababi bilan operatorga qoralama bo'lib qaytadi.
- S5: admin oddiy qoralamalarni kartochkada ko'rmaydi; jurnalda ko'radi va
  favqulodda bekor qila oladi.
- S6: 98–100% — shubhali; 100% dan oshsa — mutlaq blok.
- S7: mahsulot biriktirilmagan rezervuarga kirim/chiqim rad etiladi.
- S8: me'yori yo'q mahsulotga avto-kirim o'tadi, ogohlantirish bilan.
- S9: kg / litr / zichlik moslik chegarasi — 0,1%.
- S11: operator spravochnikka **faqat ochiq smenasi bo'lganda** yozadi
  (umumiy spravochnikka ham). Smena yopiq bo'lsa — 409.
- S12: arxivdagi me'yorni qayta kiritish yangi qator yaratmaydi — eskisi yangi
  foiz bilan faollashadi; operatorga ham ruxsat.
- S13: o'lchovda bo'sh rezervuar — 0 kg + 0 l + zichlik mumkin; kg va litrdan
  faqat bittasi 0 bo'lsa — xato; zichlik doim 0 dan katta.
- S14: rezervuarga (va me'yorga) faqat o'z bazasining yoki umumiy (bazasiz)
  mahsulot biriktiriladi — serverda ham (422), admin uchun ham.
- S15: boshqa foydalanuvchi ochgan (ochiq) smenaga hujjat kiritilmaydi — admin
  uchun ham (409, `main.not_foreign_open_shift`). Smenada begona hujjat bo'lsa
  (eski ma'lumot), smena egasi uni ko'radi (kartochka, jurnal), lekin tegolmaydi:
  o'tkazma / tahrir / bekor qilish — muallif yoki admin. Smena yopilmasa xabarda
  to'sib turgan hujjatlar ro'yxati (raqam, muallif, holat).
- S10: server xabarlari frontenddagi yagona lug'at orqali tarjima qilinadi;
  Excel varaq nomlari tarjima qilinmaydi.
- Statuslar: yangi status qo'shilmaydi (approved/rejected — discrepancy_approvals).
- O'zbekcha interfeysda "Provodka" o'rniga **"O'tkazma"**.

## Ishga tushirish

```powershell
cd api
.\start.ps1
```

`start.ps1` birinchi marta `api/.env` yaratadi, migratsiyalarni qo'llaydi,
keyin serverni ko'taradi.

Manzillar:
- **`http://localhost:8000/proto`** — Fluxo prototipi (asosiy interfeys)
- `http://localhost:8000/app/` — sodda forma (API sinash uchun)
- `http://localhost:8000/docs` — Swagger

Sinov hisoblari: `admin1` / `Admin12345`, `operator1` / `Operator12345`.

## Testlar

`tests/` papkasida. Ishga tushirish:

```powershell
cd tests
python run_all.py
```

Server ishlab turgan bo'lishi kerak. Batafsil — `tests/README.md`.

**Har bir o'zgarishdan keyin testlarni yuritish shart.** Ular bugungacha
topilgan xatolarni qaytib kelishidan saqlaydi.

## Hozirgi holat

Bajarilgan:

- Prototip to'liq API bilan ishlaydi (kirish, spravochniklar, hujjatlar, jurnal)
- Hujjat hayot sikli, yuk holati, qoralamani tahrirlash
- kg ↔ litr ↔ zichlik avtohisob
- Rezervuar qoldig'i: o'lchov + harakatlar
- Foydalanuvchilar, rollar, ko'p bazali biriktiruv, parollar
- Smena moduli: bazaga bog'langan, shaxsiy parol serverda, admin ruxsati serverda (0007)
- Tugallanmagan hujjatlar kartochkasi: o'tkazma, admin tasdig'i, jurnaldan o'chirish
- Hujjatlar jarayoni (T4): muallif qoidasi, rad etish qoralamaga qaytaradi, audit
- Spravochnik huquqlari (T2), me'yor arxivi (T6, 0008), kg/litr/zichlik avtohisobi (T7)
- Arxiv bo'limi va tiklash (T1): `GET /archive`, `POST /archive/{kind}/{id}/restore`
- O'zbek va rus tili to'liq (T5): lug'at `assets/js/i18n-ru.js`, `tests/test_i18n.py`

Qolgan ishlar (taxminiy tartibda):

1. **Hisobotlar** — talab qilingan beshtasi:
   rezervuar qoldiqlari; mahsulot qoldiqlari; "поставки и отгрузки";
   "переработка сырья и выход продукции" (Движения РВС asosida); "СВОД переработка"
2. Boshlang'ich qoldiqlar va rezervuar kalibrovkasini serverga ko'chirish
3. Inventarizatsiya, realizatsiya
4. Ishlab chiqarish (blending) — keyingi versiyada
5. 1C bilan almashinuv (XML/CommerceML)
6. Zavodda joylashtirish: Docker, avtomatik ishga tushish, zaxira nusxa

## Eslatmalar

- **Hech qachon foydalanuvchining GitHub repozitoriysiga push qilmaslik** —
  commit va push ni u o'zi bajaradi.
- Migratsiya yozilganda `downgrade()` ham ishlashi kerak, ikki tomonlama
  sinab ko'rilsin.
- Kod izohlari o'zbek tilida, "nima uchun" degan savolga javob bersin.
- Audit jurnali (`audit_log`) faqat qo'shish uchun: undan o'chirib bo'lmaydi.
- Kirish kaliti (token) `sessionStorage` da — har bir brauzer oynasining
  o'zida. `localStorage` ga qaytarilmasin: oynalar bitta kalitni bo'lishib,
  admin oynasi operator nomidan so'rov yuborib qo'yadi.
