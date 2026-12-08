"""Hujjat hayot sikli: holatlar, shubha qoidalari va ogohlantirishlar.

Qabul qilingan tartib:

    draft  ──(provodka)──>  posted  ──(smena yopildi)──>  qulflangan
      │                       ▲
      └──(shubhali)──> pending_approval ──(admin tasdig'i)──┘

  * draft            — hujjat yaratildi, qoldiqqa ta'sir qilmaydi, tahrirlanadi.
                       Yuk holati "yo'lda" bo'lsa hujjat shu holatda qoladi.
  * posted           — provodka qilindi, Movement Ledger'ga yozildi.
  * pending_approval — tizim operatsiyani shubhali deb topdi, administrator
                       qaror qilmaguncha qoldiqqa tushmaydi.
  * cancelled        — bekor qilindi.

"Qulflangan" alohida holat emas: hujjat o'z smenasi yopilganda qulflanadi,
shuning uchun u smena holatidan kelib chiqadi. Bu prototipdagi tartib bilan
bir xil va operatorning javobgarligi smena orqali yuritiladi.

Me'yordan oshgan kamomad yoki ortiqcha hujjatni TO'XTATMAYDI — u faqat
ogohlantirish beradi (dalolatnoma tuzish kerakligi haqida). Tasdiqlash
bosqichi faqat quyidagi shubhali hollarda ishlaydi.
"""
from datetime import date, timedelta
from decimal import Decimal

# --- Holatlar -------------------------------------------------------------
DRAFT = "draft"
PENDING_APPROVAL = "pending_approval"
POSTED = "posted"
CANCELLED = "cancelled"

#: Tahrirlash mumkin bo'lgan holatlar (smena ochiq bo'lsa)
EDITABLE_STATUSES = (DRAFT, PENDING_APPROVAL)

# --- Shubha chegaralari ---------------------------------------------------
# Bu qiymatlar biznes qoidasi, shuning uchun bir joyda saqlanadi: o'zgartirish
# kerak bo'lsa faqat shu yerga tegiladi.

#: Nakladnoy va fakt zichligi orasidagi ruxsat etilgan eng katta farq, kg/l.
#: Bundan ortig'i odatda o'lchov xatosi yoki mahsulot almashuvidan darak beradi.
DENSITY_GAP_LIMIT = Decimal("0.030")

#: Farq me'yor chegarasidan necha barobar oshsa shubhali hisoblanadi.
#: Me'yor ichidagi tabiiy yo'qotish bilan qo'pol xatoni ajratish uchun.
NORM_MULTIPLIER = Decimal("5")

#: Nakladnoydan farqning ruxsat etilgan eng katta ulushi, %.
GROSS_DIFF_PCT = Decimal("10")

#: Hujjat sanasi bugundan necha kun orqada bo'lsa shubhali hisoblanadi.
BACKDATE_DAYS = 3

#: Rezervuar sig'imining ruxsat etilgan to'lish darajasi, %.
#: Kirimdan keyin bundan oshsa — to'lib ketish xavfi.
CAPACITY_LIMIT_PCT = Decimal("98")


def _pct(part: Decimal, whole: Decimal) -> Decimal:
    """part ning whole dagi ulushi, foizda. whole nol bo'lsa — nol."""
    if not whole:
        return Decimal("0")
    return (abs(part) / whole * 100).quantize(Decimal("0.01"))


def over_norm_warning(line) -> str | None:
    """Me'yordan oshgan kamomad/ortiqcha uchun ogohlantirish matni.

    Hujjatni to'xtatmaydi — operator dalolatnoma tuzishi kerakligini bildiradi.
    """
    excess = line.shortage_surplus_kg
    if not excess:
        return None
    kind = "Ortiqcha" if excess > 0 else "Kamomad"
    return (f"{kind} me'yordan oshdi: {abs(excess)} kg "
            f"(chegara {line.tolerance_kg} kg, me'yor {line.norm_pct}%). "
            f"Dalolatnoma tuzilishi kerak")


def suspicion_reasons(doc, line, tank, balance_kg: Decimal,
                      today: date | None = None,
                      balance_l: Decimal | None = None) -> list[str]:
    """Operatsiya shubhalimi — sabablar ro'yxati (bo'sh bo'lsa shubha yo'q).

    Shubhali hujjat qoldiqqa tushmaydi: administrator qaror qilishi kerak.
    Me'yordan oshgan oddiy kamomad/ortiqcha bu ro'yxatga KIRMAYDI.
    """
    today = today or date.today()
    reasons: list[str] = []

    doc_mass = line.doc_mass_kg
    fact_mass = line.fact_mass_kg
    diff = line.diff_kg

    # 1. Zichlik keskin farq qilmoqda — o'lchov xatosi yoki mahsulot almashuvi
    if line.doc_density is not None and line.fact_density is not None:
        gap = abs(line.fact_density - line.doc_density)
        if gap > DENSITY_GAP_LIMIT:
            reasons.append(
                f"Zichlik farqi {gap} kg/l — ruxsat etilgan {DENSITY_GAP_LIMIT} kg/l dan ortiq "
                f"(nakladnoy {line.doc_density}, fakt {line.fact_density})")

    # 2. Farq me'yor chegarasidan bir necha barobar oshdi — qo'pol xato
    if diff is not None and line.tolerance_kg:
        limit = line.tolerance_kg * NORM_MULTIPLIER
        if abs(diff) > limit:
            reasons.append(
                f"Farq {abs(diff)} kg — me'yor chegarasidan {NORM_MULTIPLIER} barobar "
                f"ko'p ({limit} kg dan ortiq)")

    # 3. Me'yor belgilanmagan, lekin farq nakladnoyning katta ulushini tashkil qiladi
    if diff is not None and doc_mass and not line.tolerance_kg:
        share = _pct(diff, doc_mass)
        if share > GROSS_DIFF_PCT:
            reasons.append(
                f"Farq nakladnoyning {share}% ini tashkil qiladi — "
                f"ruxsat etilgan {GROSS_DIFF_PCT}% dan ortiq")

    # 4. Orqaga sanalgan hujjat
    if doc.doc_date and doc.doc_date < today - timedelta(days=BACKDATE_DAYS):
        reasons.append(
            f"Hujjat sanasi {doc.doc_date} — bugundan {BACKDATE_DAYS} kundan ko'proq orqada")

    # 5. Kirimdan keyin rezervuar xavfli darajada to'ladi (98–100%).
    #    100% dan oshishi bu yerga yetib kelmaydi: u shubha emas, xato va
    #    provodkada darhol rad etiladi (balance.capacity_error).
    #    Hisob litrda: joriy hajm + kirim hajmi. Joriy hajm noma'lum bo'lsa,
    #    eski usul — kg ni kirim zichligiga bo'lish.
    if line.direction > 0 and tank is not None and tank.capacity_l:
        add_l = line.calc_volume_l
        density = line.fact_density or line.doc_density
        current_l = balance_l
        if current_l is None and density:
            current_l = balance_kg / density
        if add_l is not None and current_l is not None:
            fill = _pct(current_l + add_l, tank.capacity_l)
            if fill > CAPACITY_LIMIT_PCT:
                reasons.append(
                    f"{tank.code} rezervuari kirimdan keyin {fill}% ga to'ladi — "
                    f"ruxsat etilgan {CAPACITY_LIMIT_PCT}% dan ortiq")

    # 6. Fakt nolga teng, nakladnoyda esa miqdor bor
    if doc_mass and fact_mass is not None and fact_mass == 0:
        reasons.append("Fakt miqdori nol, nakladnoyda esa miqdor ko'rsatilgan")

    return reasons
