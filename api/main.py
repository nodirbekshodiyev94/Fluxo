"""NeftBaza Pro API — PostgreSQL bilan ishlaydigan endpointlar."""
from datetime import date
from pathlib import Path
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, create_model
from pydantic.fields import FieldInfo
from sqlalchemy import case, func, or_, select, text, true
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser, get_current_user, require_admin, router as auth_router
from common import db_error_text, depot_scope, status_text
from doc_spec import (
    OPERATIONS as OP_SPEC, OPERATION_KEYS, VAGON_NORM_PCT, allowed_fields,
    calculate, required_fields,
)
from lifecycle import (
    CANCELLED, DRAFT, EDITABLE_STATUSES, PENDING_APPROVAL, POSTED,
    over_norm_warning, suspicion_reasons,
)
from database import get_session
from models import (
    AuditLog, Counterparty, Depot, DiscrepancyApproval, Document, DocumentLine, LossNorm,
    Measurement, MovementLedger, Product, Role, Shift, Tank, User,
)
from archive import router as archive_router
from refs import router as refs_router
from shifts import router as shifts_router, shift_writable
from balance import capacity_error, tank_balance
from users import router as users_router

app = FastAPI(title="NeftBaza Pro API")
app.include_router(auth_router)
app.include_router(shifts_router)
app.include_router(refs_router)
app.include_router(archive_router)
app.include_router(users_router)

# ---------------------------------------------------------------------------
# Operator oynasi (statik fayllar)
# Interfeys API bilan bir manzildan beriladi, shuning uchun CORS sozlash shart emas.
# ---------------------------------------------------------------------------
API_DIR = Path(__file__).resolve().parent
REPO_DIR = API_DIR.parent

app.mount("/app", StaticFiles(directory=API_DIR / "web", html=True), name="app")
app.mount("/assets", StaticFiles(directory=REPO_DIR / "assets"), name="assets")


@app.get("/proto", include_in_schema=False)
async def prototype():
    """Fluxo prototipi — API bilan bir manzildan beriladi.

    Shu tufayli assets/js/api-adapter.js so'rovlari o'sha domenga tushadi
    va CORS sozlash shart emas.

    Manzil ataylab yakuniy chiziqsiz: index.html dagi yo'llar nisbiy
    ("assets/js/..."), shuning uchun /proto dan ular /assets/... ga
    hal bo'ladi. /proto/ bo'lsa /proto/assets/... bo'lib ketardi.
    """
    return FileResponse(REPO_DIR / "index.html")


@app.get("/proto/", include_in_schema=False)
async def prototype_slash():
    """Yakuniy chiziqli manzilni chiziqsiziga yo'naltiradi (yuqoriga qarang)."""
    return RedirectResponse("/proto")


@app.get("/", include_in_schema=False)
async def root():
    """Bosh sahifa Fluxo prototipiga yo'naltiradi."""
    return RedirectResponse("/proto")

# TTN massasi va hisoblangan massa orasidagi ruxsat etilgan farq, %.
# Bundan katta farqli hujjat administrator tasdig'isiz provodka qilinmaydi.
# Haqiqiy qiymat talablar hujjatidan (tabiiy yo'qotish normalari) olinishi kerak.
DISCREPANCY_LIMIT_PCT = Decimal("0.5")


class TankOut(BaseModel):
    id: int
    code: str
    product_id: int | None
    product: str | None
    capacity_l: Decimal
    balance_kg: Decimal
    status: str


class VolumeOut(BaseModel):
    tank_id: int
    level_mm: int
    volume_l: Decimal


class PostedLineOut(BaseModel):
    tank: str
    mass_kg: Decimal
    balance_after_kg: Decimal


class PostingOut(BaseModel):
    document_id: int
    number: str
    status: str
    lines: list[PostedLineOut]
    warnings: list[str] = []


async def current_balance(session: AsyncSession, tank_id: int) -> Decimal:
    """Rezervuarning joriy qoldig'i, kg.

    Hisob ikki manbadan yig'iladi:

        qoldiq = oxirgi qo'lda o'lchov (sof og'irlik)
                 + o'lchovdan keyingi kirimlar
                 - o'lchovdan keyingi chiqimlar

    Operator smena oxirida rezervuarni o'lchab, natijani Ma'lumotnomalarga
    kiritadi — shundan keyin hisob yangi o'lchovdan boshlanadi. Shu sababli
    Ma'lumotnomalardagi va Boshqaruv panelidagi son doim bir xil bo'ladi.

    O'lchov kiritilmagan bo'lsa, eski tartib ishlaydi: ledger'dagi oxirgi
    yozuvning qoldig'i olinadi.
    """
    tank = await session.scalar(select(Tank).where(Tank.id == tank_id))
    if tank is None:
        return Decimal("0")
    return (await tank_balance(session, tank)).kg


@app.get("/health")
async def health(session: AsyncSession = Depends(get_session)):
    """Bazaga ulanish ishlayaptimi — tekshirish."""
    row = (await session.execute(
        text("SELECT current_database() AS db, current_user AS usr, version() AS ver")
    )).one()
    return {"status": "ok", "database": row.db, "user": row.usr, "postgres": row.ver.split(",")[0]}


@app.get("/tanks", response_model=list[TankOut])
async def list_tanks(session: AsyncSession = Depends(get_session),
                     user: CurrentUser = Depends(get_current_user)):
    """Rezervuarlar ro'yxati va har birining joriy qoldig'i (ledger'dagi oxirgi yozuv)."""
    latest_balance = (
        select(MovementLedger.balance_after_kg)
        .where(MovementLedger.tank_id == Tank.id)
        .order_by(MovementLedger.id.desc())
        .limit(1)
        .correlate(Tank)
        .scalar_subquery()
    )
    stmt = (
        select(
            Tank.id,
            Tank.code,
            Tank.product_id,
            Product.name.label("product"),
            Tank.capacity_l,
            func.coalesce(latest_balance, 0).label("balance_kg"),
            Tank.status,
        )
        .outerjoin(Product, Product.id == Tank.product_id)
        .order_by(Tank.code)
    )
    rows = (await session.execute(stmt)).mappings().all()
    return [TankOut(**r) for r in rows]


@app.get("/tanks/{tank_id}/volume", response_model=VolumeOut)
async def tank_volume(
    tank_id: int,
    level_mm: int = Query(ge=0, description="O'lchangan sath, mm"),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
):
    """Kalibrovka jadvali bo'yicha sathdan hajmni hisoblash (bazadagi calc_volume_l funksiyasi)."""
    volume = await session.scalar(select(func.neftbaza.calc_volume_l(tank_id, level_mm)))
    if volume is None:
        raise HTTPException(
            status_code=422,
            detail="Sath kalibrovka jadvali chegarasidan tashqarida yoki rezervuar uchun jadval yo'q",
        )
    return VolumeOut(tank_id=tank_id, level_mm=level_mm, volume_l=volume)


async def load_lines(session: AsyncSession, doc: Document) -> list[DocumentLine]:
    """Hujjat qatorlarini o'qish va provodkaga yaroqliligini tekshirish."""
    lines = (await session.scalars(
        select(DocumentLine)
        .where(DocumentLine.document_id == doc.id)
        .order_by(DocumentLine.id)
    )).all()
    if not lines:
        raise HTTPException(422, f"{doc.number} hujjatida qatorlar yo'q")
    if any(l.calc_mass_kg is None or l.calc_volume_l is None for l in lines):
        raise HTTPException(422, "Hujjatning ba'zi qatorlarida hisoblangan hajm yoki massa yo'q")
    return list(lines)


def max_deviation(lines: list[DocumentLine]) -> Decimal | None:
    """Qatorlar orasidagi eng katta tafovut (TTN bilan hisoblangan massa farqi), %.

    Ishorasi saqlanadi: +5.79 — hisoblangan massa TTN'dagidan ko'p, -0.10 — kam.
    TTN massasi yo'q qatorlar hisobga olinmaydi.
    """
    deviations = [
        (l.calc_mass_kg - l.doc_mass_kg) / l.doc_mass_kg * 100
        for l in lines
        if l.doc_mass_kg
    ]
    if not deviations:
        return None
    worst = max(deviations, key=abs)
    return worst.quantize(Decimal("0.001"), ROUND_HALF_UP)


async def write_ledger(session: AsyncSession, doc: Document,
                       lines: list[DocumentLine]) -> list[PostedLineOut]:
    """Qatorlarni Movement Ledger'ga yozish va hujjatni 'posted' holatiga o'tkazish.

    Tranzaksiya ichida chaqiriladi: bu yerdagi har qanday xato hammasini bekor qiladi.
    """
    # Rezervuarlarni id tartibida bloklaymiz (tartib bir xil bo'lsa, deadlock bo'lmaydi)
    tank_ids = sorted({l.tank_id for l in lines})
    tanks = {
        t.id: t
        for t in (await session.scalars(
            select(Tank).where(Tank.id.in_(tank_ids)).order_by(Tank.id).with_for_update()
        )).all()
    }

    posted = []
    for line in lines:
        tank = tanks[line.tank_id]
        current = await tank_balance(session, tank)
        balance = current.kg
        # Sig'im — fizik chegara: admin tasdig'i ham uni chetlab o'tolmaydi.
        # Tekshiruv rezervuar bloklangandan keyin bajariladi, shuning uchun
        # bir vaqtda kelgan ikki kirim birgalikda sig'imdan oshib keta olmaydi.
        if line.direction > 0:
            error = capacity_error(tank, current, line.calc_volume_l,
                                   line.fact_density or line.doc_density)
            if error:
                raise HTTPException(409, error)
        mass_change = line.direction * line.calc_mass_kg
        new_balance = balance + mass_change
        if new_balance < 0:
            raise HTTPException(
                409, f"{tanks[line.tank_id].code} rezervuarida {balance} kg bor, "
                     f"{line.calc_mass_kg} kg chiqim qilib bo'lmaydi"
            )
        session.add(MovementLedger(
            document_line_id=line.id,
            tank_id=line.tank_id,
            product_id=line.product_id,
            shift_id=doc.shift_id,
            volume_l=line.direction * line.calc_volume_l,
            mass_kg=mass_change,
            balance_after_kg=new_balance,
        ))
        await session.flush()   # keyingi qator yangi qoldiqni ko'rishi uchun
        posted.append(PostedLineOut(
            tank=tanks[line.tank_id].code,
            mass_kg=mass_change,
            balance_after_kg=new_balance,
        ))

    doc.status = "posted"
    return posted


@app.post("/documents/{document_id}/post", response_model=PostingOut,
          responses={202: {"description": "Tafovut chegaradan oshdi — administrator tasdig'i kutilmoqda"}})
async def post_document(document_id: int, session: AsyncSession = Depends(get_session),
                        user: CurrentUser = Depends(get_current_user)):
    """Qoralama hujjatni provodka qilish: har bir qator Movement Ledger'ga yoziladi.

    Agar TTN va hisoblangan massa orasidagi farq chegaradan oshsa, provodka qilinmaydi:
    hujjat 'pending_approval' holatiga o'tadi va 202 javobi qaytadi.
    """
    needs_approval = False
    reasons: list[str] = []
    warnings: list[str] = []
    try:
        async with session.begin():
            # Hujjatni bloklaymiz: ikki kishi bir vaqtda provodka qila olmasin
            doc = await session.scalar(
                select(Document).where(Document.id == document_id).with_for_update()
            )
            if doc is None:
                raise HTTPException(404, f"{document_id} raqamli hujjat topilmadi")
            # Operator faqat o'z bazalaridagi hujjatni provodka qiladi
            scope = depot_scope(user)
            if scope is not None and doc.depot_id not in scope:
                raise HTTPException(403, "Bu hujjat boshqa neftbazaga tegishli")
            # O'tkazma — hujjat muallifining vazifasi (T4). Administrator
            # boshqaning qoralamasini o'tkazma qilmaydi: u faqat shubhali
            # hujjat bo'yicha qaror qiladi yoki favqulodda bekor qiladi (S5).
            if doc.created_by != user.id:
                if await is_hidden(session, user, doc):
                    raise HTTPException(404, f"{document_id} raqamli hujjat topilmadi")
                raise HTTPException(403, "Hujjatni faqat uning muallifi o'tkazma qila oladi")
            if doc.status == PENDING_APPROVAL:
                raise HTTPException(
                    409, f"{doc.number} hujjati administrator tasdig'ini kutmoqda — "
                         f"qarorni administrator qabul qiladi"
                )
            if doc.status != DRAFT:
                raise HTTPException(
                    409, f"{doc.number} hujjati \"{status_text(doc.status)}\" holatida. "
                         f"Faqat qoralama hujjatni o'tkazma qilish mumkin"
                )
            # Yuk hali yo'lda — fakt o'lchovlari yo'q, hujjat qoralama bo'lib qoladi
            if doc.cargo_status == "on_road":
                raise HTTPException(
                    409, f"{doc.number} hujjatida yuk holati \"yo'lda\". "
                         f"Mahsulot yetib kelgach, fakt ko'rsatkichlarini kiritib, "
                         f"keyin o'tkazma qiling"
                )

            lines = await load_lines(session, doc)

            # Rezervuarlarni darhol bloklaymiz (write_ledger dagi tartibda):
            # sig'im va shubha tekshiruvi qulf ostidagi qoldiq bilan ishlaydi.
            tanks = {t.id: t for t in (await session.scalars(
                select(Tank).where(Tank.id.in_(sorted({l.tank_id for l in lines})))
                .order_by(Tank.id).with_for_update())).all()}

            # Sig'imdan oshadigan kirim — shubha emas, xato: administratorga
            # yuborilmaydi, darhol rad etiladi. Bir hujjatda bir rezervuarga
            # bir nechta qator bo'lsa, ularning hajmi qo'shib tekshiriladi.
            added_l: dict[int, Decimal] = {}
            for line in lines:
                if line.direction > 0 and line.calc_volume_l:
                    added_l[line.tank_id] = added_l.get(line.tank_id, Decimal("0")) + line.calc_volume_l
                    error = capacity_error(tanks[line.tank_id],
                                           await tank_balance(session, tanks[line.tank_id]),
                                           added_l[line.tank_id],
                                           line.fact_density or line.doc_density)
                    if error:
                        raise HTTPException(409, error)

            for line in lines:
                tank = tanks[line.tank_id]
                current = await tank_balance(session, tank)
                reasons.extend(suspicion_reasons(doc, line, tank, current.kg,
                                                 balance_l=current.litres))
                note = over_norm_warning(line)
                if note:
                    warnings.append(note)
                note = await missing_norm_warning(session, doc, line)
                if note:
                    warnings.append(note)

            if reasons:
                # Shubhali operatsiya: provodka qilmaymiz, administrator qaror qiladi.
                # Holat o'zgarishi saqlanadi.
                doc.status = PENDING_APPROVAL
                needs_approval = True
                # Sabablar saqlanadi: administrator qaror qilishda nima uchun
                # hujjat to'xtatilganini ko'rishi kerak (jurnalda approval_reasons).
                session.add(AuditLog(
                    user_id=user.id, entity="documents", entity_id=doc.id,
                    action=SENT_FOR_APPROVAL,
                    reason="; ".join(reasons)[:500],
                    changes={"old_status": DRAFT, "new_status": PENDING_APPROVAL,
                             "reasons": reasons, "warnings": warnings},
                ))
            else:
                posted = await write_ledger(session, doc, lines)
                # Har bir muhim holat o'zgarishi audit jurnalida (T4)
                session.add(AuditLog(
                    user_id=user.id, entity="documents", entity_id=doc.id,
                    action="document_posted",
                    changes={"old_status": DRAFT, "new_status": doc.status,
                             "warnings": warnings},
                ))
    except DBAPIError as error:
        # Baza qoidasi ishladi (masalan, yopilgan smena triggeri) — xabarni foydalanuvchiga qaytaramiz
        raise HTTPException(409, db_error_text(error))

    if needs_approval:
        # 202 = "so'rov qabul qilindi, lekin ish hali yakunlanmadi"
        return JSONResponse(status_code=202, content={
            "document_id": doc.id,
            "number": doc.number,
            "status": PENDING_APPROVAL,
            "reasons": reasons,
            "warnings": warnings,
            "message": "Tizim operatsiyani shubhali deb topdi. "
                       "O'tkazma uchun administrator tasdig'i kerak",
        })

    return PostingOut(document_id=doc.id, number=doc.number, status=doc.status,
                      lines=posted, warnings=warnings)


# ---------------------------------------------------------------------------
# Hujjat yaratish (zamerlar asosida)
# ---------------------------------------------------------------------------
# Hujjat raqami avtomatik hosil qilinadi: operatsiya prefiksi + sana + tartib raqam
NUMBER_PREFIX = {
    "receipt_auto": "KR-AV", "shipment_auto": "CH-AV",
    "receipt_wagon": "KR-VG", "shipment_wagon": "CH-VG",
    "receipt_unit": "KR-QR", "shipment_unit": "CH-QR",
    "surplus": "ORT", "shortage": "KAM",
}
OperationKey = Literal[OPERATION_KEYS]      # type: ignore[valid-type]


class DocumentIn(BaseModel):
    """Hujjat ma'lumotlari.

    Maydonlar to'plami operatsiyaga bog'liq: ruxsat etilganlari
    GET /documents/form-spec da ko'rsatilgan. Mos kelmaydigan maydon
    yuborilsa, so'rov rad etiladi.
    """
    model_config = {"extra": "forbid"}

    operation: OperationKey
    tank_id: int
    product_id: int | None = Field(default=None, description="Bo'sh bo'lsa — rezervuar mahsuloti")
    doc_date: date | None = None
    number: str | None = Field(default=None, max_length=50,
                               description="Bo'sh bo'lsa — avtomatik hosil qilinadi")
    shift_id: int | None = Field(
        default=None,
        description="Bo'sh bo'lsa — bazaning ochiq smenasi. Administrator ochib bergan "
                    "yopiq smenaga unutilgan hujjatni kiritish uchun ko'rsatiladi")

    # Sarlavha maydonlari (operatsiyaga qarab ishlatiladi)
    ref_number: str | None = Field(default=None, max_length=50)
    ref_date: date | None = None
    cargo_status: Literal["on_road", "arrived"] | None = None
    counterparty_id: int | None = None
    from_place: str | None = Field(default=None, max_length=200)
    destination: str | None = Field(default=None, max_length=200)
    region: str | None = Field(default=None, max_length=100)
    auto_number: str | None = Field(default=None, max_length=50)
    trailer_number: str | None = Field(default=None, max_length=50)
    driver: str | None = Field(default=None, max_length=150)
    wagon_number: str | None = Field(default=None, max_length=50)
    wagon_type: str | None = Field(default=None, max_length=50)
    tare_kg: Decimal | None = Field(default=None, ge=0)
    tonnage: Decimal | None = Field(default=None, ge=0)
    date_departed: date | None = None
    date_arrived: date | None = None
    installation_name: str | None = Field(default=None, max_length=150)
    cause_type: str | None = Field(default=None, max_length=50)
    note: str | None = Field(default=None, max_length=1000)

    # Miqdorlar
    doc_mass_kg: Decimal | None = Field(default=None, ge=0)
    doc_density: Decimal | None = Field(default=None, gt=0, lt=10, description="kg/l")
    doc_volume_l: Decimal | None = Field(default=None, ge=0)
    fact_mass_kg: Decimal | None = Field(default=None, ge=0)
    fact_density: Decimal | None = Field(default=None, gt=0, lt=10, description="kg/l")
    fact_volume_l: Decimal | None = Field(default=None, ge=0)
    fill_height_mm: int | None = Field(default=None, ge=0)
    temperature_c: Decimal | None = Field(default=None, ge=-60, le=100)

    model_config = {
        "extra": "forbid",
        "json_schema_extra": {
            "examples": [{
                "operation": "receipt_auto",
                "tank_id": 1,
                "ref_number": "TTN-55001",
                "cargo_status": "arrived",
                "auto_number": "01 A 123 BC",
                "driver": "Aziz Karimov",
                "doc_mass_kg": 20000,
                "doc_density": 0.745,
                "fact_mass_kg": 19950,
                "fact_density": 0.745,
            }]
        },
    }


class LineOut(BaseModel):
    line_id: int
    tank: str
    volume_l: Decimal
    mass_kg: Decimal
    doc_mass_kg: Decimal
    deviation_pct: Decimal
    fact_mass_kg: Decimal | None = None
    diff_kg: Decimal | None = None
    norm_pct: Decimal | None = None
    tolerance_kg: Decimal | None = None
    shortage_surplus_kg: Decimal | None = None
    accepted_kg: Decimal | None = None


class DocumentOut(BaseModel):
    document_id: int
    number: str
    doc_type: str
    operation: str
    status: str
    shift_id: int
    lines: list[LineOut]


THREE_PLACES = Decimal("0.001")


#: Hujjat smenasining holati interfeys uchun:
#:   open     — smena ochiq
#:   unlocked — smena yopilgan, lekin administrator vaqtincha ochib bergan
#:   closed   — smena yopilgan, hujjat qulflangan
SHIFT_STATE = case(
    (Shift.status == "open", "open"),
    (shift_writable(), "unlocked"),
    else_="closed",
)


async def operator_shift(session: AsyncSession, user: CurrentUser, tank: Tank) -> Shift:
    """Operator hujjatni faqat O'Z ochiq smenasi bazasida kiritadi (T3, qaror S1).

    Operator bir nechta bazaga biriktirilishi mumkin, lekin bir vaqtda faqat
    bittasida smenada bo'ladi — uning ish bazasi shu. Avval server istalgan
    biriktirilgan bazaning ochiq smenasini (boshqa operatorniki bo'lsa ham)
    qabul qilardi; endi API orqali boshqa baza rezervuarini yuborish ham rad
    etiladi. Admin ochib bergan yopiq smenaga yozish alohida yo'l (shift_id).
    """
    own = await session.scalar(
        select(Shift).where(Shift.opened_by == user.id, Shift.status == "open"))
    if own is None:
        raise HTTPException(409, "Sizda ochiq smena yo'q. Avval smenani oching")
    if own.depot_id != tank.depot_id:
        names = dict((await session.execute(
            select(Depot.id, Depot.name).where(Depot.id.in_([own.depot_id, tank.depot_id]))
        )).all())
        raise HTTPException(
            403, f"Siz \"{names.get(own.depot_id)}\" bazasida smenadasiz, "
                 f"{tank.code} rezervuari esa \"{names.get(tank.depot_id)}\" bazasida. "
                 f"Hujjat faqat smenangiz bazasida kiritiladi")
    return own


async def tank_product_id(session: AsyncSession, tank: Tank, requested: int | None) -> int:
    """Hujjat mahsuloti — rezervuarga biriktirilgan mahsulot (T9B).

    Bir rezervuarda bitta mahsulot turadi: aralashtirish qoldiqni buzadi.
    Shuning uchun mahsulot hujjatdan emas, rezervuardan olinadi. Mahsuloti
    biriktirilmagan rezervuarga kirim ham, chiqim ham qilinmaydi (qaror S7) —
    avval spravochnikda biriktiriladi. API orqali boshqa product_id yuborilsa,
    so'rov rad etiladi.
    """
    if tank.product_id is None:
        raise HTTPException(
            422, f"{tank.code} rezervuariga mahsulot biriktirilmagan. "
                 f"Avval Ma'lumotnomalar - Rezervuarlar bo'limida mahsulot biriktiring")
    if requested is not None and requested != tank.product_id:
        tank_product = await session.scalar(
            select(Product.name).where(Product.id == tank.product_id))
        raise HTTPException(
            422, f"{tank.code} rezervuarida \"{tank_product}\" bor. "
                 f"Bu rezervuarga boshqa mahsulot kiritib bo'lmaydi")
    return tank.product_id


async def not_foreign_open_shift(session: AsyncSession, user: CurrentUser, shift: Shift) -> None:
    """Qaror S15: boshqa foydalanuvchi ochgan (hali ochiq) smenaga hujjat yozilmaydi.

    Aks holda hujjat smena egasining kartochkasida "begona" bo'lib qolar,
    u smenani yopa olmas edi. Administrator uchun ham: operator smenasi
    ochiq turganida kerakli hujjatni operatorning o'zi kiritadi. Yopiq
    smenaga (ochib berilgan, unutilgan hujjat uchun) bu qoida tegmaydi.
    """
    if shift.status != "open" or shift.opened_by == user.id:
        return
    opener = await session.scalar(select(User.full_name).where(User.id == shift.opened_by))
    raise HTTPException(
        409, f"{shift.id}-smenani {opener or 'boshqa foydalanuvchi'} ochgan. Boshqa "
             f"foydalanuvchining ochiq smenasiga hujjat kiritib bo'lmaydi — hujjatni smena "
             f"egasi kiritadi yoki smena yopilgach o'z smenangizni oching")


async def writable_shift(session: AsyncSession, shift_id: int, tank: Tank) -> Shift:
    """Hujjat ko'rsatilgan smenaga yozilishi mumkinligini tekshiradi.

    Bu yo'l administrator ochib bergan yopiq smenaga unutilgan hujjatni
    kiritish uchun. Smena rezervuar turgan bazaga tegishli bo'lishi va
    hozir yozishga ochiq bo'lishi kerak.
    """
    row = (await session.execute(
        select(Shift, shift_writable().label("writable")).where(Shift.id == shift_id)
    )).first()
    if row is None:
        raise HTTPException(404, f"{shift_id}-smena topilmadi")
    shift = row.Shift
    if shift.depot_id != tank.depot_id:
        raise HTTPException(
            422, f"{shift.id}-smena boshqa bazaga tegishli, {tank.code} rezervuari esa "
                 f"o'z bazasining smenasiga yoziladi")
    if not row.writable:
        raise HTTPException(
            409, f"{shift.id}-smena yopilgan va ruxsat muddati tugagan. "
                 f"Administrator smenani qayta ochib berishi kerak")
    return shift


async def next_document_number(session: AsyncSession, operation: str,
                              depot_id: int, doc_date: date) -> str:
    """Kunlik tartib raqam bilan hujjat raqamini hosil qiladi: KR-AV-261202-001."""
    prefix = f"{NUMBER_PREFIX[operation]}-{doc_date:%y%m%d}"
    used = await session.scalar(
        select(func.count()).select_from(Document)
        .where(Document.depot_id == depot_id, Document.number.like(f"{prefix}-%"))
    ) or 0
    return f"{prefix}-{used + 1:03d}"


async def norm_percent(session: AsyncSession, operation: str,
                       depot_id: int, product_id: int) -> Decimal:
    """Qo'llaniladigan me'yor foizi: vagonda doimiy, avtotransportda mahsulot bo'yicha."""
    rule = OP_SPEC[operation]["norm"]
    if rule == "fixed":
        return VAGON_NORM_PCT
    if rule == "product":
        percent = await active_norm(session, depot_id, product_id)
        return percent if percent is not None else Decimal("0")
    return Decimal("0")


async def active_norm(session: AsyncSession, depot_id: int, product_id: int) -> Decimal | None:
    """Faol me'yor foizi; o'chirilgan (arxivdagi) me'yor hisobga olinmaydi (T6)."""
    return await session.scalar(
        select(LossNorm.percent).where(LossNorm.depot_id == depot_id,
                                       LossNorm.product_id == product_id,
                                       LossNorm.is_active))


async def missing_norm_warning(session: AsyncSession, doc, line) -> str | None:
    """Qaror S8: mahsulot bo'yicha me'yor belgilanmagan — o'tkazma to'xtamaydi,
    lekin operator 0% olinganini bilishi kerak."""
    key = next((k for k, s in OP_SPEC.items()
                if s["doc_type"] == doc.doc_type and s["operation"] == doc.operation), None)
    if key is None or OP_SPEC[key]["norm"] != "product":
        return None
    if await active_norm(session, doc.depot_id, line.product_id) is not None:
        return None
    name = await session.scalar(select(Product.name).where(Product.id == line.product_id))
    return (f"\"{name}\" uchun me'yoriy yo'qotish belgilanmagan — 0% olindi. "
            f"Spravochnikda me'yorni kiriting")


@app.get("/documents/form-spec", tags=["documents"])
async def form_spec(user: CurrentUser = Depends(get_current_user)):
    """Hujjat formalarining tuzilishi: har bir operatsiya uchun maydonlar va guruhlar.

    Interfeys formani shu ma'lumotdan quradi, shuning uchun yangi maydon
    qo'shilganda faqat server tomonini o'zgartirish yetarli.
    """
    return {
        "operations": [
            {
                "key": key,
                "label": spec["label"],
                "doc_type": spec["doc_type"],
                "operation": spec["operation"],
                "direction": spec["direction"],
                "compare": spec["compare"],
                "groups": spec["groups"],
            }
            for key, spec in OP_SPEC.items()
        ],
        "vagon_norm_pct": str(VAGON_NORM_PCT),
    }


@app.post("/documents", response_model=DocumentOut, status_code=201)
async def create_document(data: DocumentIn, session: AsyncSession = Depends(get_session),
                          user: CurrentUser = Depends(get_current_user)):
    """Hujjat yaratish (holati: draft).

    Miqdorlar nakladnoy va fakt bo'yicha kiritiladi. Farq me'yor bilan
    solishtiriladi: me'yor ichida bo'lsa qoldiqqa nakladnoy miqdori, oshsa
    fakt miqdori yoziladi, ortgan qism esa kamomad yoki ortiqcha sifatida saqlanadi.
    """
    spec = OP_SPEC[data.operation]
    direction = spec["direction"]
    payload = data.model_dump(exclude_none=True)

    # Operatsiyaga tegishli bo'lmagan maydonlar yuborilmasin
    permitted = allowed_fields(data.operation) | {"operation", "tank_id", "product_id",
                                                  "number", "shift_id"}
    extra = set(payload) - permitted
    if extra:
        raise HTTPException(
            422, f"{spec['label']} uchun mos kelmaydigan maydonlar: {', '.join(sorted(extra))}")
    # doc_date, tank_id va product_id alohida tekshiriladi (product_id rezervuardan olinadi)
    handled = {"doc_date", "tank_id", "product_id"}
    missing = [f for f in required_fields(data.operation)
               if f not in payload and f not in handled]
    if missing:
        raise HTTPException(422, f"Majburiy maydonlar to'ldirilmagan: {', '.join(missing)}")

    try:
        async with session.begin():
            tank = await session.scalar(select(Tank).where(Tank.id == data.tank_id))
            if tank is None:
                raise HTTPException(404, f"{data.tank_id} raqamli rezervuar topilmadi")
            scope = depot_scope(user)
            if scope is not None and tank.depot_id not in scope:
                raise HTTPException(403, "Bu rezervuar boshqa neftbazaga tegishli")
            if tank.status != "active":
                raise HTTPException(422, f"{tank.code} rezervuari \"{status_text(tank.status)}\" holatida")


            product_id = await tank_product_id(session, tank, data.product_id)

            if data.counterparty_id is not None:
                exists = await session.scalar(
                    select(Counterparty.id).where(Counterparty.id == data.counterparty_id))
                if exists is None:
                    raise HTTPException(404, f"{data.counterparty_id} raqamli kontragent topilmadi")

            if data.shift_id is not None:
                shift = await writable_shift(session, data.shift_id, tank)
            elif user.role == "operator":
                shift = await operator_shift(session, user, tank)
            else:
                shift = await session.scalar(
                    select(Shift).where(Shift.depot_id == tank.depot_id, Shift.status == "open"))
            if shift is not None:
                await not_foreign_open_shift(session, user, shift)
            if shift is None:
                # Qaysi baza ekanini aytamiz: foydalanuvchi bir nechta baza bilan
                # ishlayotgan bo'lsa, boshqa bazada smena ochiq bo'lishi mumkin.
                depot_name = await session.scalar(
                    select(Depot.name).where(Depot.id == tank.depot_id)) or tank.depot_id
                raise HTTPException(
                    409, f"\"{depot_name}\" bazasida ochiq smena yo'q "
                         f"({tank.code} rezervuari shu bazada). Avval o'sha bazada smenani oching")

            # Hisob-kitob: nakladnoy va fakt, me'yor, qabul qilinadigan miqdor
            norm = await norm_percent(session, data.operation, tank.depot_id, product_id)
            try:
                calc = calculate(data.operation, payload, norm)
            except ValueError as error:
                raise HTTPException(422, str(error))
            if calc["accepted_kg"] is None or calc["accepted_kg"] <= 0:
                raise HTTPException(422, "Qoldiqqa yoziladigan miqdor aniqlanmadi: "
                                         "kg yoki litr va zichlikni kiriting")

            doc_date = data.doc_date or date.today()
            number = (data.number or "").strip() or await next_document_number(
                session, data.operation, tank.depot_id, doc_date)

            doc = Document(
                doc_type=spec["doc_type"], operation=spec["operation"],
                number=number, doc_date=doc_date, depot_id=tank.depot_id,
                shift_id=shift.id, created_by=user.id,
                counterparty_id=data.counterparty_id,
                ttn_number=data.ref_number,          # orqaga moslik uchun
                ref_number=data.ref_number, ref_date=data.ref_date,
                cargo_status=data.cargo_status, from_place=data.from_place,
                destination=data.destination, region=data.region,
                auto_number=data.auto_number, trailer_number=data.trailer_number,
                driver=data.driver, wagon_number=data.wagon_number,
                wagon_type=data.wagon_type, tare_kg=data.tare_kg, tonnage=data.tonnage,
                date_departed=data.date_departed, date_arrived=data.date_arrived,
                installation_name=data.installation_name, cause_type=data.cause_type,
                note=data.note,
            )
            session.add(doc)
            await session.flush()

            doc_line = DocumentLine(
                document_id=doc.id, tank_id=tank.id, product_id=product_id,
                direction=direction,
                doc_mass_kg=calc["doc_mass_kg"], doc_density=calc["doc_density"],
                doc_volume_l=calc["doc_volume_l"],
                fact_mass_kg=calc["fact_mass_kg"], fact_density=calc["fact_density"],
                fact_volume_l=calc["fact_volume_l"],
                fill_height_mm=calc["fill_height_mm"], temperature_c=calc["temperature_c"],
                diff_kg=calc["diff_kg"], norm_pct=calc["norm_pct"],
                tolerance_kg=calc["tolerance_kg"],
                shortage_surplus_kg=calc["shortage_surplus_kg"],
                accepted_kg=calc["accepted_kg"],
                # Provodka va qoldiq hisobi shu ikki maydondan foydalanadi
                calc_mass_kg=calc["accepted_kg"],
                calc_volume_l=calc["accepted_volume_l"] or Decimal("0"),
                no_measurements=True,
            )
            session.add(doc_line)
            await session.flush()

            result_lines = [LineOut(
                line_id=doc_line.id, tank=tank.code,
                volume_l=doc_line.calc_volume_l, mass_kg=doc_line.calc_mass_kg,
                doc_mass_kg=calc["doc_mass_kg"] or Decimal("0"),
                fact_mass_kg=calc["fact_mass_kg"],
                diff_kg=calc["diff_kg"], norm_pct=calc["norm_pct"],
                tolerance_kg=calc["tolerance_kg"],
                shortage_surplus_kg=calc["shortage_surplus_kg"],
                accepted_kg=calc["accepted_kg"],
                deviation_pct=Decimal("0"),
            )]
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))

    return DocumentOut(
        document_id=doc.id, number=doc.number, doc_type=doc.doc_type,
        operation=doc.operation, status="draft", shift_id=doc.shift_id,
        lines=result_lines,
    )


# ---------------------------------------------------------------------------
# Qoralama hujjatni tahrirlash
# ---------------------------------------------------------------------------
# Tahrirlash formasi hujjat yaratish formasi bilan bir xil maydonlardan iborat,
# shuning uchun model DocumentIn dan hosil qilinadi: yangi maydon qo'shilganda
# faqat DocumentIn o'zgaradi, bu yer o'z-o'zidan yangilanadi.
# Operatsiya va raqam o'zgarmaydi — ular hujjat raqamiga kirgan.
_PATCH_SKIP = {"operation", "number", "shift_id"}
DocumentPatchIn = create_model(                          # type: ignore[call-overload]
    "DocumentPatchIn",
    __config__=ConfigDict(extra="forbid"),
    **{
        name: (field.annotation | None, FieldInfo.merge_field_infos(field, default=None))
        for name, field in DocumentIn.model_fields.items()
        if name not in _PATCH_SKIP
    },
)

#: Hujjat sarlavhasida tahrirlanadigan maydonlar
HEADER_FIELDS = (
    "doc_date", "ref_number", "ref_date", "cargo_status", "counterparty_id",
    "from_place", "destination", "region", "auto_number", "trailer_number",
    "driver", "wagon_number", "wagon_type", "tare_kg", "tonnage",
    "date_departed", "date_arrived", "installation_name", "cause_type", "note",
)
#: Qatorda tahrirlanadigan miqdor maydonlari
QUANTITY_FIELDS = (
    "doc_mass_kg", "doc_density", "doc_volume_l",
    "fact_mass_kg", "fact_density", "fact_volume_l",
    "fill_height_mm", "temperature_c",
)


@app.patch("/documents/{document_id}", response_model=DocumentOut)
async def update_document(document_id: int, data: DocumentPatchIn,   # type: ignore[valid-type]
                          session: AsyncSession = Depends(get_session),
                          user: CurrentUser = Depends(get_current_user)):
    """Qoralama hujjatni tahrirlash.

    Yuborilgan maydonlar saqlangan qiymatlar ustiga qo'yiladi, qolganlari
    o'zgarmaydi. Hisob-kitob (farq, me'yor, qabul qilinadigan miqdor) qaytadan
    bajariladi.

    Tipik qo'llanishi: yuk "yo'lda" holatida yaratilgan hujjatga mahsulot
    yetib kelgach fakt ko'rsatkichlarini kiritish — `cargo_status` ni
    "arrived" ga o'zgartirib, fakt kg/litr/zichlikni yuborish yetarli.

    Shartlar: hujjat qoralama (yoki tasdiq kutayotgan) bo'lishi, smenasi
    ochiq bo'lishi va tahrirlovchi muallif yoki administrator bo'lishi kerak.
    Tasdiq kutayotgan hujjat tahrirlangach qoralamaga qaytadi — o'zgargan
    ma'lumot qayta tekshirilishi uchun.
    """
    incoming = data.model_dump(exclude_unset=True)

    try:
        async with session.begin():
            doc = await session.scalar(
                select(Document).where(Document.id == document_id).with_for_update())
            if doc is None:
                raise HTTPException(404, f"{document_id} raqamli hujjat topilmadi")
            if await is_hidden(session, user, doc):
                # Boshqa operatorning tugallanmagan hujjati (T4)
                raise HTTPException(404, f"{document_id} raqamli hujjat topilmadi")
            if doc.status not in EDITABLE_STATUSES:
                raise HTTPException(
                    409, f"{doc.number} hujjati \"{status_text(doc.status)}\" holatida va tahrirlanmaydi. "
                         f"Faqat qoralama yoki tasdiq kutayotgan hujjat tahrirlanadi")
            if user.role != "admin" and doc.created_by != user.id:
                raise HTTPException(403, "Hujjatni faqat muallifi yoki administrator tahrirlaydi")

            # Smena yopilgach hujjat qulflanadi. Administrator bu qulfni ocha oladi:
            # ma'lumotda kamchilik topilsa tuzatish kerak bo'ladi va bu amal
            # audit jurnaliga yoziladi.
            # Administrator vaqtincha ochib bergan smena ham tahrirlanadi.
            writable = await session.scalar(
                select(shift_writable()).select_from(Shift).where(Shift.id == doc.shift_id))
            if not writable and user.role != "admin":
                raise HTTPException(
                    409, f"{doc.number} hujjatining smenasi yopilgan — hujjat qulflangan. "
                         f"O'zgartirish uchun administratorga murojaat qiling")

            line = await session.scalar(
                select(DocumentLine).where(DocumentLine.document_id == doc.id))
            if line is None:
                raise HTTPException(409, f"{doc.number} hujjatida qator yo'q")

            operation = next(k for k, s in OP_SPEC.items()
                             if s["doc_type"] == doc.doc_type and s["operation"] == doc.operation)
            spec = OP_SPEC[operation]

            # Operatsiyaga tegishli bo'lmagan maydon yuborilmasin
            permitted = allowed_fields(operation) | {"tank_id", "product_id"}
            extra = set(incoming) - permitted
            if extra:
                raise HTTPException(
                    422, f"{spec['label']} uchun mos kelmaydigan maydonlar: {', '.join(sorted(extra))}")

            # Saqlangan qiymatlar ustiga yangilarini qo'yamiz
            stored = {name: getattr(doc, name) for name in HEADER_FIELDS}
            stored.update({name: getattr(line, name) for name in QUANTITY_FIELDS})
            stored["tank_id"] = line.tank_id
            stored["product_id"] = line.product_id
            merged = {**stored, **incoming}

            missing = [f for f in required_fields(operation) if merged.get(f) is None]
            if missing:
                raise HTTPException(422, f"Majburiy maydonlar to'ldirilmagan: {', '.join(missing)}")

            tank = await session.scalar(select(Tank).where(Tank.id == merged["tank_id"]))
            if tank is None:
                raise HTTPException(404, f"{merged['tank_id']} raqamli rezervuar topilmadi")
            scope = depot_scope(user)
            if scope is not None and tank.depot_id not in scope:
                raise HTTPException(403, "Bu rezervuar boshqa neftbazaga tegishli")
            if tank.status != "active":
                raise HTTPException(422, f"{tank.code} rezervuari \"{status_text(tank.status)}\" holatida")


            # Hujjat boshqa bazaga ko'chirilmaydi: u o'z bazasining smenasida turadi
            if tank.depot_id != doc.depot_id:
                raise HTTPException(
                    422, f"{tank.code} rezervuari boshqa bazada. Hujjatni boshqa bazaga "
                         f"ko'chirib bo'lmaydi — uni bekor qilib, yangisini kiriting")
            # Faqat shu so'rovda kelgan product_id tekshiriladi: rezervuar
            # almashtirilsa, mahsulot yangi rezervuarnikiga o'zi almashadi.
            product_id = await tank_product_id(session, tank, incoming.get("product_id"))
            merged["product_id"] = product_id

            if merged.get("counterparty_id") is not None:
                exists = await session.scalar(
                    select(Counterparty.id).where(Counterparty.id == merged["counterparty_id"]))
                if exists is None:
                    raise HTTPException(
                        404, f"{merged['counterparty_id']} raqamli kontragent topilmadi")

            norm = await norm_percent(session, operation, tank.depot_id, product_id)
            payload = {k: v for k, v in merged.items() if v is not None}
            try:
                calc = calculate(operation, payload, norm)
            except ValueError as error:
                raise HTTPException(422, str(error))
            if calc["accepted_kg"] is None or calc["accepted_kg"] <= 0:
                raise HTTPException(422, "Qoldiqqa yoziladigan miqdor aniqlanmadi: "
                                         "kg yoki litr va zichlikni kiriting")

            # Sarlavha
            for name in HEADER_FIELDS:
                setattr(doc, name, merged[name])
            doc.counterparty_id = merged.get("counterparty_id")
            doc.ttn_number = merged.get("ref_number")        # orqaga moslik uchun

            # Qator
            line.tank_id = tank.id
            line.product_id = product_id
            for name in QUANTITY_FIELDS:
                setattr(line, name, calc[name])
            line.diff_kg = calc["diff_kg"]
            line.norm_pct = calc["norm_pct"]
            line.tolerance_kg = calc["tolerance_kg"]
            line.shortage_surplus_kg = calc["shortage_surplus_kg"]
            line.accepted_kg = calc["accepted_kg"]
            line.calc_mass_kg = calc["accepted_kg"]
            line.calc_volume_l = calc["accepted_volume_l"] or Decimal("0")

            old_status = doc.status
            if doc.status == PENDING_APPROVAL:
                doc.status = DRAFT       # o'zgargan hujjat qayta tekshiriladi

            session.add(AuditLog(
                user_id=user.id, entity="documents", entity_id=doc.id,
                action="document_updated",
                reason=f"Tahrirlangan maydonlar: {', '.join(sorted(incoming)) or '—'}",
                changes={"old_status": old_status, "new_status": doc.status,
                         "fields": sorted(incoming)},
            ))

            result_lines = [LineOut(
                line_id=line.id, tank=tank.code,
                volume_l=line.calc_volume_l, mass_kg=line.calc_mass_kg,
                doc_mass_kg=calc["doc_mass_kg"] or Decimal("0"),
                fact_mass_kg=calc["fact_mass_kg"], diff_kg=calc["diff_kg"],
                norm_pct=calc["norm_pct"], tolerance_kg=calc["tolerance_kg"],
                shortage_surplus_kg=calc["shortage_surplus_kg"],
                accepted_kg=calc["accepted_kg"], deviation_pct=Decimal("0"),
            )]
            status_now, type_now, op_now = doc.status, doc.doc_type, doc.operation
            number_now, shift_now = doc.number, doc.shift_id
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))

    return DocumentOut(
        document_id=document_id, number=number_now, doc_type=type_now,
        operation=op_now, status=status_now, shift_id=shift_now, lines=result_lines,
    )


# ---------------------------------------------------------------------------
# Tafovutni tasdiqlash (administrator qarori)
# ---------------------------------------------------------------------------
class ApprovalIn(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=5, description="Qaror sababi (majburiy)")

    model_config = {
        "json_schema_extra": {
            "examples": [{
                "decision": "approved",
                "reason": "Zichlik qayta o'lchandi, farq harorat ta'sirida yuzaga kelgan",
            }]
        }
    }


class ApprovalOut(BaseModel):
    document_id: int
    number: str
    decision: str
    status: str
    deviation_pct: Decimal
    decided_by: str
    lines: list[PostedLineOut]


@app.post("/documents/{document_id}/approval", response_model=ApprovalOut)
async def decide_discrepancy(document_id: int, data: ApprovalIn,
                             session: AsyncSession = Depends(get_session),
                             admin: CurrentUser = Depends(require_admin)):
    """Tafovutli hujjat bo'yicha administrator qarori.

    approved — hujjat darhol o'tkazma qilinadi (qaror S3). Sig'im kabi mutlaq
    cheklovlar shu yerda ham qayta tekshiriladi.
    rejected — hujjat sababi bilan muallifga QORALAMA bo'lib qaytadi (qaror S4):
    mahsulot jismonan kelgan bo'lishi mumkin, hujjat yo'qolmasin. Operator
    tuzatib qayta o'tkazma qiladi yoki o'zi bekor qiladi.
    Qaror discrepancy_approvals jadvaliga, iz esa audit_log'ga yoziladi.
    """
    reason = data.reason.strip()
    if len(reason) < 5:
        raise HTTPException(422, "Qaror sababini yozing (kamida 5 belgi)")

    try:
        async with session.begin():
            doc = await session.scalar(
                select(Document).where(Document.id == document_id).with_for_update()
            )
            if doc is None:
                raise HTTPException(404, f"{document_id} raqamli hujjat topilmadi")
            if doc.status != "pending_approval":
                raise HTTPException(
                    409, f"{doc.number} hujjati \"{status_text(doc.status)}\" holatida. "
                         f"Qaror faqat tasdiq kutayotgan hujjat uchun qabul qilinadi"
                )

            lines = await load_lines(session, doc)
            deviation = max_deviation(lines) or Decimal("0")

            session.add(DiscrepancyApproval(
                document_id=doc.id,
                deviation_pct=deviation,
                decision=data.decision,
                reason=reason,
                decided_by=admin.id,
            ))

            if data.decision == "approved":
                posted = await write_ledger(session, doc, lines)
            else:
                doc.status = DRAFT
                posted = []

            session.add(AuditLog(
                user_id=admin.id,
                entity="documents",
                entity_id=doc.id,
                action=f"discrepancy_{data.decision}",
                reason=reason,
                changes={
                    "old_status": "pending_approval",
                    "new_status": doc.status,
                    "deviation_pct": str(deviation),
                },
            ))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))

    return ApprovalOut(
        document_id=doc.id,
        number=doc.number,
        decision=data.decision,
        status=doc.status,
        deviation_pct=deviation,
        decided_by=admin.full_name,
        lines=posted,
    )


# ---------------------------------------------------------------------------
# Hujjatlarni ko'rish: ro'yxat va bitta hujjat
# ---------------------------------------------------------------------------
class DocumentRowOut(BaseModel):
    document_id: int
    number: str
    doc_type: str
    operation: str
    doc_date: date
    status: str
    shift_id: int
    ttn_number: str | None
    lines_count: int
    total_mass_kg: Decimal
    created_by: str


class DocumentDetailOut(BaseModel):
    document_id: int
    number: str
    doc_type: str
    operation: str
    #: form-spec dagi operatsiya kaliti (receipt_auto, shipment_wagon, ...)
    operation_key: str
    doc_date: date
    status: str
    depot_id: int
    shift_id: int
    shift_status: str
    ttn_number: str | None
    created_by: str
    #: Muallif id si — interfeys "bu meniki emas" ni ism bo'yicha emas, shu bilan biladi
    created_by_id: int | None = None
    #: Hujjat tahrirlanadimi — interfeys tugmani shunga qarab ko'rsatadi
    editable: bool
    #: Forma maydonlarining joriy qiymatlari (kalitlar form-spec bilan bir xil).
    #: Interfeys tahrirlash formasini shu ma'lumotdan to'ldiradi, shuning uchun
    #: yangi maydon qo'shilganda bu yer o'z-o'zidan ishlaydi.
    fields: dict[str, object]
    lines: list[LineOut]
    #: Hujjat nima uchun administrator tasdig'iga yuborilgan (faqat pending_approval)
    approval_reasons: list[str] = []
    #: Administrator rad etib qoralamaga qaytargan bo'lsa — uning sababi
    rejection_reason: str | None = None


@app.get("/documents", response_model=list[DocumentRowOut])
async def list_documents(
    status: Literal["draft", "pending_approval", "posted", "cancelled"] | None = None,
    doc_type: Literal["receipt", "shipment", "transfer", "inventory", "blending"] | None = None,
    operation: Literal["auto", "wagon", "unit", "transfer",
                       "surplus", "shortage", "blending"] | None = None,
    shift_id: int | None = None,
    date_from: date | None = Query(default=None, description="Shu sanadan boshlab"),
    date_to: date | None = Query(default=None, description="Shu sanagacha (shu kun ham kiradi)"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
):
    """Hujjatlar ro'yxati: holat, tur, smena va sana bo'yicha filtr bilan.

    Har bir qatorda qatorlar soni va hisoblangan umumiy massa ko'rsatiladi,
    shuning uchun ro'yxatni ko'rish uchun har bir hujjatni alohida ochish shart emas.
    """
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from date_to dan katta bo'lmasligi kerak")

    stmt = (
        select(
            Document.id,
            Document.number,
            Document.doc_type,
            Document.operation,
            Document.doc_date,
            Document.status,
            Document.shift_id,
            Document.ttn_number,
            func.count(DocumentLine.id).label("lines_count"),
            func.coalesce(func.sum(DocumentLine.calc_mass_kg), 0).label("total_mass_kg"),
            User.full_name.label("created_by"),
        )
        .outerjoin(DocumentLine, DocumentLine.document_id == Document.id)
        .join(User, User.id == Document.created_by)
        .group_by(Document.id, User.full_name)
        .order_by(Document.doc_date.desc(), Document.id.desc())
        .limit(limit)
        .offset(offset)
    )

    # Operator faqat o'z neftbazasi hujjatlarini ko'radi; administrator — barchasini
    scope = depot_scope(user)
    if scope is not None:
        stmt = stmt.where(Document.depot_id.in_(scope))
    stmt = stmt.where(visible_to(user))
    if status:
        stmt = stmt.where(Document.status == status)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if operation:
        stmt = stmt.where(Document.operation == operation)
    if shift_id:
        stmt = stmt.where(Document.shift_id == shift_id)
    if date_from:
        stmt = stmt.where(Document.doc_date >= date_from)
    if date_to:
        stmt = stmt.where(Document.doc_date <= date_to)

    rows = (await session.execute(stmt)).mappings().all()
    return [DocumentRowOut(document_id=r["id"], **{k: v for k, v in r.items() if k != "id"})
            for r in rows]


#: Audit jurnalidagi amal: hujjat shubhali deb topilib tasdiqqa yuborildi
SENT_FOR_APPROVAL = "sent_for_approval"


def visible_to(user: CurrentUser):
    """SQL sharti: foydalanuvchi ko'ra oladigan hujjatlar (T4).

    Tugallanmagan hujjat (qoralama, tasdiq kutayotgan) muallifning shaxsiy
    ishi: boshqa operatorlar uni ko'rmaydi va unga tegmaydi. O'tkazma
    qilingan va bekor qilingan hujjatlar baza doirasida hammaga ko'rinadi.
    Administrator hammasini ko'radi (qaror S5: favqulodda bekor qilish uchun).

    Istisno (qaror S15): operator O'Z SMENASIDAGI hujjatni, muallifi kim
    bo'lishidan qat'i nazar, ko'radi — aks holda smenani yopa olmay qolardi
    va to'siq qaysi hujjat ekanini ham bilmasdi. Ko'radi, lekin tegolmaydi:
    o'tkazma, tahrir va bekor qilish muallif yoki administratorda.
    """
    if user.role == "admin":
        return true()
    own_shifts = select(Shift.id).where(Shift.opened_by == user.id)
    return or_(Document.status.notin_(EDITABLE_STATUSES), Document.created_by == user.id,
               Document.shift_id.in_(own_shifts))


async def is_hidden(session: AsyncSession, user: CurrentUser, doc) -> bool:
    """visible_to ning bitta hujjat uchun ko'rinishi."""
    if user.role == "admin" or doc.status not in EDITABLE_STATUSES or doc.created_by == user.id:
        return False
    opener = await session.scalar(select(Shift.opened_by).where(Shift.id == doc.shift_id))
    return opener != user.id


async def load_rejections(session: AsyncSession,
                          document_ids: list[int]) -> dict[int, str]:
    """Administrator rad etib, qoralamaga qaytargan hujjatlar: id -> sabab.

    Faqat hujjat bo'yicha OXIRGI qaror rad etish bo'lsa olinadi: operator
    tuzatib qayta yuborgan va tasdiqlangan hujjatda eski sabab ko'rinmaydi.
    """
    if not document_ids:
        return {}
    rows = (await session.execute(
        select(DiscrepancyApproval.document_id, DiscrepancyApproval.decision,
               DiscrepancyApproval.reason)
        .where(DiscrepancyApproval.document_id.in_(document_ids))
        .order_by(DiscrepancyApproval.id)
    )).all()
    last: dict[int, tuple[str, str]] = {}
    for doc_id, decision, reason in rows:
        last[doc_id] = (decision, reason)
    return {d: r for d, (dec, r) in last.items() if dec == "rejected"}


async def load_approval_reasons(session: AsyncSession,
                                document_ids: list[int]) -> dict[int, list[str]]:
    """Tasdiq kutayotgan hujjatlarning shubha sabablari (oxirgi yuborilish bo'yicha).

    Sabablar audit jurnalida saqlanadi — alohida ustun kerak emas va tarix
    yo'qolmaydi: hujjat tahrirlanib qayta yuborilsa, eng oxirgisi olinadi.
    """
    if not document_ids:
        return {}
    rows = (await session.execute(
        select(AuditLog.entity_id, AuditLog.changes)
        .where(AuditLog.entity == "documents",
               AuditLog.action == SENT_FOR_APPROVAL,
               AuditLog.entity_id.in_(document_ids))
        .order_by(AuditLog.id)
    )).all()
    result: dict[int, list[str]] = {}
    for entity_id, changes in rows:
        result[entity_id] = list((changes or {}).get("reasons") or [])
    return result


def build_detail(doc, line_rows, author: str, shift_status: str,
                 user: CurrentUser,
                 approval_reasons: list[str] | None = None,
                 rejection_reason: str | None = None) -> DocumentDetailOut:
    """Hujjat va uning qatorlaridan to'liq ko'rinish yig'adi.

    Bitta hujjat uchun ham, jurnal uchun ham shu funksiya ishlatiladi —
    shunda ikkala joyda ma'lumot bir xil bo'ladi.
    """
    lines = []
    for line_row in line_rows:
        line = line_row.DocumentLine
        volume = line.calc_volume_l or Decimal("0")
        mass = line.calc_mass_kg or Decimal("0")
        doc_mass = line.doc_mass_kg or Decimal("0")
        deviation = (
            ((mass - doc_mass) / doc_mass * 100).quantize(THREE_PLACES, ROUND_HALF_UP)
            if doc_mass else Decimal("0")
        )
        lines.append(LineOut(
            line_id=line.id, tank=line_row.tank, volume_l=volume, mass_kg=mass,
            doc_mass_kg=doc_mass,
            fact_mass_kg=line.fact_mass_kg, diff_kg=line.diff_kg,
            norm_pct=line.norm_pct, tolerance_kg=line.tolerance_kg,
            shortage_surplus_kg=line.shortage_surplus_kg, accepted_kg=line.accepted_kg,
            deviation_pct=deviation,
        ))

    operation_key = next(k for k, spec in OP_SPEC.items()
                         if spec["doc_type"] == doc.doc_type
                         and spec["operation"] == doc.operation)

    values: dict[str, object] = {name: getattr(doc, name) for name in HEADER_FIELDS}
    values["counterparty_id"] = doc.counterparty_id
    first = line_rows[0].DocumentLine if line_rows else None
    if first is not None:
        values.update({name: getattr(first, name) for name in QUANTITY_FIELDS})
        values["tank_id"] = first.tank_id
        values["product_id"] = first.product_id

    return DocumentDetailOut(
        document_id=doc.id, number=doc.number, doc_type=doc.doc_type,
        operation=doc.operation, operation_key=operation_key, doc_date=doc.doc_date,
        status=doc.status, depot_id=doc.depot_id, shift_id=doc.shift_id,
        shift_status=shift_status, ttn_number=doc.ttn_number, created_by=author,
        created_by_id=doc.created_by,
        # Administrator yopilgan smenadagi hujjatni ham tahrirlay oladi
        editable=(doc.status in EDITABLE_STATUSES
                  and (shift_status in ("open", "unlocked") or user.role == "admin")),
        fields={k: v for k, v in values.items() if v is not None},
        lines=lines,
        approval_reasons=approval_reasons or [],
        rejection_reason=rejection_reason if doc.status == DRAFT else None,
    )


@app.get("/documents/journal", response_model=list[DocumentDetailOut])
async def documents_journal(
    limit: int = Query(default=200, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
):
    """Jurnal: hujjatlar to'liq ma'lumoti bilan, bitta so'rovda.

    Interfeys jurnalni ko'rsatish uchun har bir hujjatni alohida so'rashi
    kerak emas — bu yuzlab so'rovni ikkitaga qisqartiradi.
    """
    base = (
        select(Document, SHIFT_STATE.label("shift_status"), User.full_name.label("author"))
        .join(Shift, Shift.id == Document.shift_id)
        .join(User, User.id == Document.created_by)
    )
    scope = depot_scope(user)
    if scope is not None:
        base = base.where(Document.depot_id.in_(scope))
    base = base.where(visible_to(user))
    recent = (await session.execute(
        base.order_by(Document.doc_date.desc(), Document.id.desc()).limit(limit))).all()
    # Tugallanmagan hujjatlar limitdan qat'i nazar har doim keladi: ular
    # smena yopilishini to'sadi va eski bo'lsa ham ko'rinib turishi kerak.
    unfinished = (await session.execute(
        base.where(Document.status.in_(EDITABLE_STATUSES)))).all()
    seen: set[int] = set()
    rows = []
    for r in [*recent, *unfinished]:
        if r.Document.id not in seen:
            seen.add(r.Document.id)
            rows.append(r)
    if not rows:
        return []

    ids = [r.Document.id for r in rows]
    line_rows = (await session.execute(
        select(DocumentLine, Tank.code.label("tank"))
        .join(Tank, Tank.id == DocumentLine.tank_id)
        .where(DocumentLine.document_id.in_(ids))
        .order_by(DocumentLine.id)
    )).all()

    by_document: dict[int, list] = {}
    for line_row in line_rows:
        by_document.setdefault(line_row.DocumentLine.document_id, []).append(line_row)

    reasons = await load_approval_reasons(
        session, [r.Document.id for r in rows if r.Document.status == PENDING_APPROVAL])
    rejections = await load_rejections(
        session, [r.Document.id for r in rows if r.Document.status == DRAFT])
    return [build_detail(r.Document, by_document.get(r.Document.id, []),
                         r.author, r.shift_status, user, reasons.get(r.Document.id),
                         rejections.get(r.Document.id))
            for r in rows]


@app.get("/documents/{document_id}", response_model=DocumentDetailOut)
async def get_document(document_id: int,
                       session: AsyncSession = Depends(get_session),
                       user: CurrentUser = Depends(get_current_user)):
    """Bitta hujjat va uning qatorlari (rezervuar, hajm, massa, tafovut)."""
    row = (await session.execute(
        select(Document, SHIFT_STATE.label("shift_status"), User.full_name.label("author"))
        .join(Shift, Shift.id == Document.shift_id)
        .join(User, User.id == Document.created_by)
        .where(Document.id == document_id)
    )).first()
    if row is None:
        raise HTTPException(404, f"{document_id} raqamli hujjat topilmadi")

    doc = row.Document
    scope = depot_scope(user)
    if scope is not None and doc.depot_id not in scope:
        raise HTTPException(403, "Bu hujjat boshqa neftbazaga tegishli")
    if await is_hidden(session, user, doc):
        # Boshqa operatorning tugallanmagan hujjati — borligini ham oshkor qilmaymiz
        raise HTTPException(404, f"{document_id} raqamli hujjat topilmadi")

    line_rows = (await session.execute(
        select(DocumentLine, Tank.code.label("tank"))
        .join(Tank, Tank.id == DocumentLine.tank_id)
        .where(DocumentLine.document_id == doc.id)
        .order_by(DocumentLine.id)
    )).all()

    reasons = await load_approval_reasons(
        session, [doc.id] if doc.status == PENDING_APPROVAL else [])
    rejections = await load_rejections(session, [doc.id] if doc.status == DRAFT else [])
    return build_detail(doc, line_rows, row.author, row.shift_status, user,
                        reasons.get(doc.id), rejections.get(doc.id))


# ---------------------------------------------------------------------------
# Qoralama hujjatni bekor qilish
# ---------------------------------------------------------------------------
class CancelIn(BaseModel):
    reason: str = Field(min_length=5, description="Bekor qilish sababi (majburiy)")

    model_config = {
        "json_schema_extra": {
            "examples": [{"reason": "Xato kiritildi, yangi hujjat yaratiladi"}]
        }
    }


class CancelOut(BaseModel):
    document_id: int
    number: str
    status: str
    cancelled_by: str


@app.post("/documents/{document_id}/cancel", response_model=CancelOut)
async def cancel_document(document_id: int, data: CancelIn,
                          session: AsyncSession = Depends(get_session),
                          user: CurrentUser = Depends(get_current_user)):
    """Qoralama hujjatni bekor qiladi (status: cancelled).

    Faqat 'draft' holatidagi hujjat bekor qilinadi: provodka qilingan hujjat
    o'zgartirilmaydi (uning o'rniga storno yozuvi kiritiladi), tafovut kutayotgan
    hujjat esa administrator qarori orqali hal qilinadi.

    Bekor qilishga hujjat muallifi yoki administrator haqli (administrator —
    favqulodda holatda, qaror S5). Boshqa operator hujjatni umuman ko'rmaydi.
    """
    reason = data.reason.strip()
    if len(reason) < 5:
        raise HTTPException(422, "Bekor qilish sababini yozing (kamida 5 belgi)")

    try:
        async with session.begin():
            doc = await session.scalar(
                select(Document).where(Document.id == document_id).with_for_update()
            )
            if doc is None:
                raise HTTPException(404, f"{document_id} raqamli hujjat topilmadi")
            scope = depot_scope(user)
            if scope is not None and doc.depot_id not in scope:
                raise HTTPException(403, "Bu hujjat boshqa neftbazaga tegishli")
            if await is_hidden(session, user, doc):
                raise HTTPException(404, f"{document_id} raqamli hujjat topilmadi")
            if doc.status == "pending_approval":
                raise HTTPException(
                    409,
                    f"{doc.number} hujjati administrator tasdig'ini kutmoqda — "
                    f"qarorni administrator qabul qiladi",
                )
            if doc.status != "draft":
                raise HTTPException(
                    409,
                    f"{doc.number} hujjati \"{status_text(doc.status)}\" holatida. "
                    f"Faqat qoralama hujjatni bekor qilish mumkin",
                )
            if doc.created_by != user.id and user.role != "admin":
                raise HTTPException(
                    403, "Hujjatni faqat uning muallifi yoki administrator bekor qila oladi"
                )

            doc.status = "cancelled"
            session.add(AuditLog(
                user_id=user.id,
                entity="documents",
                entity_id=doc.id,
                action="document_cancelled",
                reason=reason,
                changes={"old_status": "draft", "new_status": "cancelled"},
            ))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))

    return CancelOut(document_id=doc.id, number=doc.number,
                     status=doc.status, cancelled_by=user.full_name)
