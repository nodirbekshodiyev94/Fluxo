"""Hujjat turlarining maydon spetsifikatsiyasi va hisob-kitob qoidalari.

Bu modul yagona manba: API ham, interfeys ham shu yerdan oziqlanadi.
Yangi maydon qo'shish uchun faqat shu faylni o'zgartirish yetarli — forma
avtomatik yangilanadi (`GET /documents/form-spec`).

Manba: Fluxo prototipi (assets/js/docs/doc-types.js).
"""
from decimal import Decimal, ROUND_HALF_UP

THREE = Decimal("0.001")
VAGON_NORM_PCT = Decimal("0.65")      # Vagon uchun doimiy me'yor


def F(key, label, type_, **opts):
    """Maydon ta'rifi. `ref` — spravochnik nomi, `options` — qat'iy ro'yxat."""
    return {"key": key, "label": label, "type": type_, **opts}


# Barcha turlarda bir xil boshlanish
HEAD_COMMON = [
    F("doc_date", "Amaliyot sanasi", "date", required=True, default="today"),
]

PLACEMENT = [
    F("tank_id", "Rezervuar", "tank", required=True),
    F("product_id", "Nomenklatura", "product", required=True),
]

NOTE = [F("note", "Izoh", "textarea")]

# Miqdor bloklari
QTY_DOC = [
    F("doc_mass_kg", "Miqdor, kg", "number"),
    F("doc_density", "Zichlik, kg/l", "number", step="0.0001"),
    F("doc_volume_l", "Miqdor, litr", "number", step="0.001"),
]
QTY_FACT = [
    F("fact_mass_kg", "Miqdor, kg", "number"),
    F("fact_density", "Zichlik, kg/l", "number", step="0.0001"),
    F("fact_volume_l", "Miqdor, litr", "number", step="0.001"),
]
QTY_FACT_SIMPLE = [
    F("temperature_c", "Harorat, °C", "number", step="0.1"),
    F("fact_mass_kg", "Miqdor, kg", "number"),
    F("fact_density", "Zichlik, kg/l", "number", step="0.0001"),
    F("fact_volume_l", "Miqdor, litr", "number", step="0.001"),
]
QTY_WAGON_FACT = [
    F("fill_height_mm", "Balandlik, mm", "number"),
    F("temperature_c", "Harorat, °C", "number", step="0.1"),
    F("fact_density", "Zichlik, kg/l", "number", step="0.0001"),
    F("fact_volume_l", "Miqdor, litr", "number", step="0.001"),
    F("fact_mass_kg", "Netto vazn (fakt), kg", "number"),
]

CARGO_STATUS = F("cargo_status", "Yuk holati", "select", default="arrived",
                 options=[{"value": "on_road", "label": "Yo'lda"},
                          {"value": "arrived", "label": "Yetib kelgan"}])

OPERATIONS: dict[str, dict] = {
    # ------------------------------------------------------------------ avto
    "receipt_auto": {
        "label": "Kirim — Avtotransport", "doc_type": "receipt", "operation": "auto",
        "direction": 1, "compare": "doc_fact", "norm": "product",
        "groups": [
            {"title": "Hujjat ma'lumotlari", "fields": HEAD_COMMON + [
                F("ref_number", "TTN raqami", "text"),
                F("ref_date", "TTN sanasi", "date"),
                CARGO_STATUS,
                F("counterparty_id", "Yetkazib beruvchi", "counterparty"),
                F("from_place", "Jo'natish joyi", "lookup", ref="place"),
                F("auto_number", "Avtomobil raqami", "lookup", ref="auto"),
                F("trailer_number", "Pritsep raqami", "lookup", ref="trailer"),
                F("driver", "Haydovchi", "lookup", ref="driver"),
            ]},
            {"title": "Joylashuv va nomenklatura", "fields": PLACEMENT},
            {"title": "Hujjat (nakladnoy) bo'yicha", "variant": "doc", "fields": QTY_DOC},
            {"title": "Fakt bo'yicha (o'lchov natijasi)", "variant": "fact", "fields": QTY_FACT},
            {"title": "Izoh", "fields": NOTE},
        ],
    },
    "shipment_auto": {
        "label": "Chiqim — Avtotransport", "doc_type": "shipment", "operation": "auto",
        "direction": -1, "compare": "doc_only", "norm": None,
        "groups": [
            {"title": "Hujjat ma'lumotlari", "fields": HEAD_COMMON + [
                F("ref_number", "TTN raqami", "text"),
                F("ref_date", "TTN sanasi", "date"),
                F("auto_number", "Avtomobil raqami", "lookup", ref="auto"),
                F("trailer_number", "Pritsep raqami", "lookup", ref="trailer"),
                F("driver", "Haydovchi", "lookup", ref="driver"),
            ]},
            {"title": "Yo'nalish va nomenklatura", "fields": PLACEMENT + [
                F("counterparty_id", "Kontragent", "counterparty"),
                F("destination", "Yo'nalish (manzil)", "lookup", ref="place"),
                F("region", "Viloyat", "lookup", ref="region"),
            ]},
            {"title": "Hujjat (nakladnoy) bo'yicha", "variant": "doc", "fields": QTY_DOC},
            {"title": "Izoh", "fields": NOTE},
        ],
    },
    # ----------------------------------------------------------------- vagon
    "receipt_wagon": {
        "label": "Kirim — Vagon", "doc_type": "receipt", "operation": "wagon",
        "direction": 1, "compare": "doc_fact", "norm": "fixed",
        "groups": [
            {"title": "Hujjat ma'lumotlari", "fields": HEAD_COMMON + [
                F("wagon_number", "Vagon raqami", "text"),
                CARGO_STATUS,
                F("ref_number", "Nakladnoy raqami", "text"),
                F("ref_date", "Nakladnoy sanasi", "date"),
                F("date_departed", "Yo'lga chiqqan sana", "date"),
                F("date_arrived", "Yetib kelgan sana", "date"),
                F("counterparty_id", "Yetkazib beruvchi", "counterparty"),
            ]},
            {"title": "Joylashuv va nomenklatura", "fields": PLACEMENT},
            {"title": "Vagon parametrlari", "fields": [
                F("wagon_type", "Vagon tipi", "text"),
                F("tare_kg", "Tara, kg", "number"),
                F("tonnage", "Tonnaj", "number"),
                F("doc_mass_kg", "Nakladnoy bo'yicha netto, kg", "number", required=True),
            ]},
            {"title": "Fakt bo'yicha (o'lchov)", "variant": "fact", "fields": QTY_WAGON_FACT},
            {"title": "Izoh", "fields": NOTE},
        ],
    },
    "shipment_wagon": {
        "label": "Chiqim — Vagon", "doc_type": "shipment", "operation": "wagon",
        "direction": -1, "compare": "fact_only", "norm": None,
        "groups": [
            {"title": "Hujjat ma'lumotlari", "fields": HEAD_COMMON + [
                F("wagon_number", "Vagon raqami", "text"),
                F("ref_number", "Nakladnoy raqami", "text"),
                F("ref_date", "Nakladnoy sanasi", "date"),
                F("date_departed", "Jo'natilgan sana", "date"),
            ]},
            {"title": "Yo'nalish va nomenklatura", "fields": PLACEMENT + [
                F("counterparty_id", "Qabul qiluvchi (kontragent)", "counterparty"),
                F("destination", "Yo'nalish", "lookup", ref="place"),
            ]},
            {"title": "Vagon parametrlari", "fields": [
                F("wagon_type", "Turi", "text"),
                F("tare_kg", "Tara, kg", "number"),
                F("tonnage", "Tonnaj", "number"),
            ]},
            {"title": "Fakt bo'yicha", "variant": "fact", "fields": QTY_WAGON_FACT},
            {"title": "Izoh", "fields": NOTE},
        ],
    },
    # -------------------------------------------------------------- qurilma
    "receipt_unit": {
        "label": "Kirim — Qurilmadan (zavoddan)", "doc_type": "receipt", "operation": "unit",
        "direction": 1, "compare": "fact_only", "norm": None,
        "groups": [
            {"title": "Hujjat ma'lumotlari", "fields": HEAD_COMMON + [
                F("ref_number", "Order raqami", "text"),
                F("installation_name", "Qurilma nomi", "lookup", ref="installation"),
            ]},
            {"title": "Joylashuv va nomenklatura", "fields": PLACEMENT},
            {"title": "Fakt bo'yicha", "variant": "fact", "fields": QTY_FACT_SIMPLE},
            {"title": "Izoh", "fields": NOTE},
        ],
    },
    "shipment_unit": {
        "label": "Chiqim — Qurilmaga (zavodga)", "doc_type": "shipment", "operation": "unit",
        "direction": -1, "compare": "fact_only", "norm": None,
        "groups": [
            {"title": "Hujjat ma'lumotlari", "fields": HEAD_COMMON + [
                F("ref_number", "Order raqami", "text"),
                F("installation_name", "Qurilma nomi", "lookup", ref="installation"),
            ]},
            {"title": "Joylashuv va nomenklatura", "fields": PLACEMENT},
            {"title": "Fakt bo'yicha", "variant": "fact", "fields": QTY_FACT_SIMPLE},
            {"title": "Izoh", "fields": NOTE},
        ],
    },
    # -------------------------------------------------------- inventarizatsiya
    "surplus": {
        "label": "Kirim — Ortiqcha", "doc_type": "inventory", "operation": "surplus",
        "direction": 1, "compare": "fact_only", "norm": None,
        "groups": [
            {"title": "Hujjat ma'lumotlari", "fields": HEAD_COMMON + [
                F("ref_number", "Hujjat raqami", "text"),
                F("cause_type", "Sabab turi", "select", default="inventory",
                  options=[{"value": "inventory", "label": "Inventarizatsiya"},
                           {"value": "other", "label": "Boshqa"}]),
            ]},
            {"title": "Joylashuv va nomenklatura", "fields": PLACEMENT},
            {"title": "Fakt bo'yicha", "variant": "fact", "fields": QTY_FACT_SIMPLE},
            {"title": "Izoh", "fields": NOTE},
        ],
    },
    "shortage": {
        "label": "Chiqim — Kamomad (spisaniya)", "doc_type": "inventory", "operation": "shortage",
        "direction": -1, "compare": "fact_only", "norm": None,
        "groups": [
            {"title": "Hujjat ma'lumotlari", "fields": HEAD_COMMON + [
                F("ref_number", "Hujjat raqami", "text"),
                F("cause_type", "Sabab turi", "select", default="inventory",
                  options=[{"value": "inventory", "label": "Inventarizatsiya"},
                           {"value": "tech_loss", "label": "Texnologik yo'qotish"},
                           {"value": "quality", "label": "Buzilish / sifatsizlik"}]),
            ]},
            {"title": "Joylashuv va nomenklatura", "fields": PLACEMENT},
            {"title": "Fakt bo'yicha", "variant": "fact", "fields": QTY_FACT_SIMPLE},
            {"title": "Izoh", "fields": NOTE},
        ],
    },
}

# Spetsifikatsiyadan hosil qilingan yordamchi ro'yxatlar
OPERATION_KEYS = tuple(OPERATIONS)
HEADER_FIELDS = (
    "ref_number", "ref_date", "cargo_status", "from_place", "destination", "region",
    "auto_number", "trailer_number", "driver", "wagon_number", "wagon_type",
    "tare_kg", "tonnage", "date_departed", "date_arrived", "installation_name",
    "cause_type", "note", "counterparty_id",
)
LINE_FIELDS = (
    "doc_mass_kg", "doc_density", "doc_volume_l",
    "fact_mass_kg", "fact_density", "fact_volume_l",
    "fill_height_mm", "temperature_c",
)


def allowed_fields(operation: str) -> set[str]:
    """Shu operatsiyada ruxsat etilgan maydonlar (sana va rezervuardan tashqari)."""
    keys = set()
    for group in OPERATIONS[operation]["groups"]:
        keys.update(f["key"] for f in group["fields"])
    return keys


def required_fields(operation: str) -> list[str]:
    out = []
    for group in OPERATIONS[operation]["groups"]:
        out.extend(f["key"] for f in group["fields"] if f.get("required"))
    return out


def q3(value: Decimal | None) -> Decimal | None:
    return None if value is None else Decimal(value).quantize(THREE, ROUND_HALF_UP)


def qnorm(value: Decimal | None) -> Decimal | None:
    """Me'yor foizi ham uch xonali ko'rinishda qaytadi (0.650)."""
    return None if value is None else Decimal(value).quantize(THREE, ROUND_HALF_UP)


def fill_volume_mass(mass, density, volume):
    """Uchtadan biri yetishmasa, qolgan ikkitasidan hisoblaymiz (zichlik kg/l)."""
    if mass is None and volume is not None and density:
        mass = volume * density
    elif volume is None and mass is not None and density:
        volume = mass / density
    elif density is None and mass is not None and volume:
        density = mass / volume
    return q3(mass), (None if density is None else Decimal(density).quantize(
        Decimal("0.0001"), ROUND_HALF_UP)), q3(volume)


#: Zichlik aniqligi — bazadagi ustun bilan bir xil (numeric(9,4))
FOUR = Decimal("0.0001")
#: Qaror S9: kg, litr va zichlik o'zaro mosligidagi ruxsat etilgan farq (0,1%)
TRIPLET_TOLERANCE = Decimal("0.001")


class MeasurementError(ValueError):
    """Kg / litr / zichlik uchligi noto'g'ri — matni foydalanuvchiga ko'rsatiladi."""


def _fmt(value: Decimal) -> str:
    return format(value.normalize(), "f")


def solve_mass_volume_density(mass: Decimal | None, volume: Decimal | None,
                              density: Decimal | None):
    """T7: istalgan ikkitasidan uchinchisini hisoblaydi va uchligini tekshiradi.

    Formulalar (zichlik birligi kg/l):
        litr = kg / zichlik;  kg = litr × zichlik;  zichlik = kg / litr.
    Qoidalar:
      * manfiy qiymat yo'q; zichlik 0 dan katta va 10 dan kichik;
      * bo'sh rezervuar: 0 kg va 0 l birga mumkin, zichlik esa kiritilishi
        shart — undan hisoblab bo'lmaydi (qaror S13);
      * kg va litrdan faqat bittasi 0 bo'lsa — mos emas;
      * uchalasi kiritilsa, kg ≈ litr × zichlik bo'lishi kerak: farq 0,1% dan
        oshsa — xato (qaror S9);
      * yaxlitlash: kg va litr — 3 xona, zichlik — 4 xona.
    Qaytaradi: (kg, litr, zichlik).
    """
    labels = (("Kg", mass), ("Litr", volume), ("Zichlik", density))
    for label, value in labels:
        if value is not None and value < 0:
            raise MeasurementError(f"{label} manfiy bo'lishi mumkin emas")
    if density is not None and not (Decimal("0") < density < Decimal("10")):
        raise MeasurementError("Zichlik 0 dan katta va 10 dan kichik bo'lishi kerak (kg/l)")
    if sum(v is not None for _, v in labels) < 2:
        raise MeasurementError("Kg, litr va zichlikdan kamida ikkitasini kiriting")

    if mass is not None and volume is not None and (mass == 0) != (volume == 0):
        raise MeasurementError(
            "Kg va litrdan biri 0, ikkinchisi emas — ular bir-biriga mos emas. "
            "Bo'sh rezervuar uchun ikkalasini ham 0 kiriting")

    if density is None:
        if volume == 0:
            raise MeasurementError(
                "Bo'sh rezervuarda (0 kg, 0 l) zichlikni hisoblab bo'lmaydi — zichlikni kiriting")
        density = mass / volume
        if not density < Decimal("10"):
            raise MeasurementError(
                f"Hisoblangan zichlik {_fmt(density.quantize(FOUR))} kg/l — bunday bo'lmaydi. "
                f"Kg va litrni tekshiring")
    elif mass is None:
        mass = volume * density
    elif volume is None:
        volume = mass / density
    elif mass != 0:
        expected = volume * density
        diff = abs(mass - expected) / mass
        if diff > TRIPLET_TOLERANCE:
            raise MeasurementError(
                f"Kg, litr va zichlik bir-biriga mos emas: {_fmt(volume)} l × "
                f"{_fmt(density)} = {_fmt(q3(expected))} kg, kiritilgan {_fmt(mass)} kg "
                f"(farq {_fmt((diff * 100).quantize(Decimal('0.01')))}%). "
                f"Ruxsat etilgan farq — {_fmt(TRIPLET_TOLERANCE * 100)}%")
    return q3(mass), q3(volume), Decimal(density).quantize(FOUR, ROUND_HALF_UP)


def calculate(operation: str, data: dict, norm_pct: Decimal) -> dict:
    """Qatorning yakuniy qiymatlarini hisoblaydi.

    Qaytaradi: nakladnoy va fakt miqdorlari, farq, me'yor, chegara,
    me'yordan ortiq kamomad/ortiqcha va qoldiqqa yoziladigan miqdor (accepted_kg).
    """
    spec = OPERATIONS[operation]
    compare = spec["compare"]

    doc_mass, doc_density, doc_volume = fill_volume_mass(
        data.get("doc_mass_kg"), data.get("doc_density"), data.get("doc_volume_l"))
    fact_mass, fact_density, fact_volume = fill_volume_mass(
        data.get("fact_mass_kg"), data.get("fact_density"), data.get("fact_volume_l"))

    result = {
        "doc_mass_kg": doc_mass, "doc_density": doc_density, "doc_volume_l": doc_volume,
        "fact_mass_kg": fact_mass, "fact_density": fact_density, "fact_volume_l": fact_volume,
        "fill_height_mm": data.get("fill_height_mm"),
        "temperature_c": data.get("temperature_c"),
        "norm_pct": None, "tolerance_kg": None, "diff_kg": None,
        "shortage_surplus_kg": None, "accepted_kg": None,
        "accepted_volume_l": None,
    }

    # Yuk hali yo'lda: o'lchov yo'q, nakladnoy miqdori yo'ldagi qoldiq sifatida yoziladi
    if data.get("cargo_status") == "on_road":
        result.update({"fact_mass_kg": None, "fact_density": None, "fact_volume_l": None,
                       "fill_height_mm": None,
                       "diff_kg": q3(Decimal("0")), "norm_pct": qnorm(norm_pct),
                       "tolerance_kg": q3(Decimal("0")),
                       "shortage_surplus_kg": q3(Decimal("0")),
                       "accepted_kg": doc_mass, "accepted_volume_l": doc_volume})
        return result

    if compare == "doc_only":
        result.update({"accepted_kg": doc_mass, "accepted_volume_l": doc_volume})
        return result

    if compare == "fact_only":
        result.update({"accepted_kg": fact_mass, "accepted_volume_l": fact_volume})
        return result

    # doc_fact: nakladnoy bilan faktni solishtiramiz
    if doc_mass is None or fact_mass is None:
        raise ValueError("Nakladnoy va fakt miqdorlari ikkalasi ham kerak")

    diff = q3(fact_mass - doc_mass)
    tolerance = q3(doc_mass * norm_pct / 100)
    within = abs(diff) <= tolerance
    # Me'yordan ortgan qism: chegaradan oshgan farqning ortiqcha qismi.
    # Bu son dalolatnoma kerakmi-yo'qmi degan savolga javob beradi.
    excess = q3(Decimal("0")) if within else q3(diff - (tolerance if diff > 0 else -tolerance))
    result.update({
        "diff_kg": diff, "norm_pct": qnorm(norm_pct), "tolerance_kg": tolerance,
        "shortage_surplus_kg": excess,
        # Rezervuarga HAR DOIM fakt miqdori yoziladi.
        #
        # Avval me'yor ichidagi farqda nakladnoy miqdori qabul qilinardi.
        # Lekin rezervuarga jismonan fakt miqdori quyiladi: nakladnoyni yozish
        # qoldiqni oshirib yuboradi va smena oxiridagi qo'lda o'lchovda
        # yo'qdan paydo bo'lgan kamomad chiqadi.
        #
        # Me'yor farqni YASHIRMAYDI, balki uni tasniflaydi:
        #   me'yor ichida — tabiiy yo'qotish, dalolatnoma kerak emas
        #   me'yordan oshsa — dalolatnoma tuziladi (shortage_surplus_kg)
        "accepted_kg": fact_mass,
        "accepted_volume_l": fact_volume,
    })
    return result
