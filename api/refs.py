"""Spravochniklar: mahsulotlar, kontragentlar, rezervuarlar va kalibrovka jadvali.

O'qish barcha foydalanuvchilarga ochiq. Yozish: administrator — hamma joyda,
operator — ochiq smenasi bazasida va umumiy spravochniklarda (T2, qoidalar
ref_rights.py da). Neftbazalarning o'zi va arxivdan tiklash — faqat admin.
Spravochnik yozuvlari o'chirilmaydi: ular hujjatlarga bog'langan, shuning uchun
faqat tahrirlanadi (rezervuar esa 'decommissioned' holatiga o'tkaziladi).
"""
import csv
import io
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser, get_current_user, require_admin
from balance import tank_balance as balance_of
from common import apply_depot_filter, db_error_text, depot_scope, resolve_depot
from database import get_session
from doc_spec import MeasurementError, solve_mass_volume_density
from ref_rights import (check_record_depot, check_restore, product_for_depot,
                        target_depot, writer_depot)
from archive import restore_conflict


def sees_archive(user: CurrentUser, include_archived: bool) -> bool:
    """Arxivdagi yozuvlarni faqat administrator ko'radi (T1).

    Admin uchun standart — arxiv ham qaytadi (adapter arxivdagini nom
    bo'yicha qaytarish uchun shunga tayanadi). Operator va mehmonga arxiv
    hech qachon qaytarilmaydi, parametr bo'lsa ham.
    """
    return user.role == "admin" and include_archived
from models import (AuditLog, Counterparty, Depot, LookupValue, LossNorm, Product,
                    Tank, TankCalibration, MovementLedger,)

router = APIRouter(prefix="/refs", tags=["refs"])

# Kalibrovka jadvalida ruxsat etilgan eng ko'p qator (bitta rezervuar uchun)
MAX_CALIBRATION_ROWS = 5000


def audit(user: CurrentUser, entity: str, entity_id: int, action: str, changes: dict):
    return AuditLog(user_id=user.id, entity=entity, entity_id=entity_id,
                    action=action, changes=changes)


# ---------------------------------------------------------------------------
# Mahsulotlar
# ---------------------------------------------------------------------------
class ProductIn(BaseModel):
    code_1c: str = Field(min_length=1, max_length=50, description="1C dagi kod")
    name: str = Field(min_length=1, max_length=120)
    density: Decimal = Field(gt=0, lt=10, description="Zichlik, kg/l (masalan, 0.745)")
    depot_id: int | None = Field(default=None,
        description="Neftbazaga biriktirish; bo'sh bo'lsa barcha bazalarda ko'rinadi")


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    density: Decimal | None = Field(default=None, gt=0, lt=10)
    depot_id: int | None = None
    is_active: bool | None = Field(default=None,
        description="false — arxivga olinadi, yangi hujjatlarda tanlanmaydi")


class ProductOut(BaseModel):
    id: int
    code_1c: str
    name: str
    density: Decimal
    depot_id: int | None = None
    is_active: bool = True


@router.get("/products", response_model=list[ProductOut])
async def list_products(include_archived: bool = True,
                        session: AsyncSession = Depends(get_session),
                        user: CurrentUser = Depends(get_current_user)):
    stmt = select(Product).order_by(Product.name)
    if not sees_archive(user, include_archived):
        stmt = stmt.where(Product.is_active)
    rows = (await session.scalars(stmt)).all()
    return [ProductOut(id=p.id, code_1c=p.code_1c, name=p.name, density=p.density,
                       depot_id=p.depot_id, is_active=p.is_active) for p in rows]


@router.post("/products", response_model=ProductOut, status_code=201)
async def create_product(data: ProductIn,
                         session: AsyncSession = Depends(get_session),
                         admin: CurrentUser = Depends(get_current_user)):
    try:
        async with session.begin():
            # Bazasiz (umumiy) mahsulot — S2; bazaga bog'langani — faqat o'z bazasi
            await writer_depot(session, admin)
            if data.depot_id is not None:
                data.depot_id = await target_depot(session, admin, data.depot_id)
            product = Product(code_1c=data.code_1c.strip(), name=data.name.strip(),
                              density=data.density, depot_id=data.depot_id)
            session.add(product)
            await session.flush()
            session.add(audit(admin, "products", product.id, "product_created",
                              {"code_1c": product.code_1c, "name": product.name}))
            await session.refresh(product)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return ProductOut(id=product.id, code_1c=product.code_1c, name=product.name,
                      density=product.density, depot_id=product.depot_id,
                      is_active=product.is_active)


@router.patch("/products/{product_id}", response_model=ProductOut)
async def update_product(product_id: int, data: ProductPatch,
                         session: AsyncSession = Depends(get_session),
                         admin: CurrentUser = Depends(get_current_user)):
    """Mahsulot nomi yoki zichligini o'zgartiradi.

    Diqqat: zichlik o'zgarishi eski hujjatlarga ta'sir qilmaydi — ular provodka
    paytidagi qiymat bilan hisoblangan va harakatlar jurnalida saqlanadi.
    """
    try:
        async with session.begin():
            product = await session.scalar(
                select(Product).where(Product.id == product_id).with_for_update())
            if product is None:
                raise HTTPException(404, f"{product_id} raqamli mahsulot topilmadi")
            await check_record_depot(session, admin, product.depot_id, f"\"{product.name}\" mahsuloti")
            if data.depot_id is not None and data.depot_id != product.depot_id:
                data.depot_id = await target_depot(session, admin, data.depot_id)
            if data.is_active is not None:
                check_restore(admin, product.is_active, data.is_active)
                if data.is_active and not product.is_active:
                    await restore_conflict(session, "products", product)
            changes = {}
            if data.name is not None and data.name.strip() != product.name:
                changes["name"] = {"old": product.name, "new": data.name.strip()}
                product.name = data.name.strip()
            if data.density is not None and data.density != product.density:
                changes["density"] = {"old": str(product.density), "new": str(data.density)}
                product.density = data.density
            if data.depot_id is not None and data.depot_id != product.depot_id:
                changes["depot_id"] = {"old": product.depot_id, "new": data.depot_id}
                product.depot_id = data.depot_id
            if data.is_active is not None and data.is_active != product.is_active:
                changes["is_active"] = {"old": product.is_active, "new": data.is_active}
                product.is_active = data.is_active
            if changes:
                session.add(audit(admin, "products", product.id, "product_updated", changes))
                await session.flush()
                # Bazadagi aniqlikni qaytaramiz: numeric(8,3) -> 752.500, 752.5 emas
                await session.refresh(product)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return ProductOut(id=product.id, code_1c=product.code_1c, name=product.name,
                      density=product.density, depot_id=product.depot_id,
                      is_active=product.is_active)


# ---------------------------------------------------------------------------
# Kontragentlar
# ---------------------------------------------------------------------------
KIND_VALUES = ("supplier", "customer", "carrier", "mixed")


class CounterpartyIn(BaseModel):
    code_1c: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    inn: str | None = Field(default=None, pattern=r"^[0-9]{9}$", description="STIR: 9 raqam")
    kind: str = Field(description="supplier | customer | carrier | mixed")


class CounterpartyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    inn: str | None = Field(default=None, pattern=r"^[0-9]{9}$")
    kind: str | None = None
    is_active: bool | None = Field(default=None,
        description="false — arxivga olinadi, yangi hujjatlarda tanlanmaydi")


class CounterpartyOut(BaseModel):
    id: int
    code_1c: str
    name: str
    inn: str | None
    kind: str
    is_active: bool = True


def check_kind(kind: str | None) -> None:
    if kind is not None and kind not in KIND_VALUES:
        raise HTTPException(422, f"kind quyidagilardan biri bo'lishi kerak: {', '.join(KIND_VALUES)}")


@router.get("/counterparties", response_model=list[CounterpartyOut])
async def list_counterparties(kind: str | None = None,
                              include_archived: bool = True,
                              session: AsyncSession = Depends(get_session),
                              user: CurrentUser = Depends(get_current_user)):
    check_kind(kind)
    stmt = select(Counterparty).order_by(Counterparty.name)
    if not sees_archive(user, include_archived):
        stmt = stmt.where(Counterparty.is_active)
    if kind:
        stmt = stmt.where(Counterparty.kind == kind)
    rows = (await session.scalars(stmt)).all()
    return [CounterpartyOut(id=c.id, code_1c=c.code_1c, name=c.name, inn=c.inn,
                            kind=c.kind, is_active=c.is_active)
            for c in rows]


@router.post("/counterparties", response_model=CounterpartyOut, status_code=201)
async def create_counterparty(data: CounterpartyIn,
                              session: AsyncSession = Depends(get_session),
                              admin: CurrentUser = Depends(get_current_user)):
    check_kind(data.kind)
    try:
        async with session.begin():
            await writer_depot(session, admin)          # umumiy spravochnik (S2)
            item = Counterparty(code_1c=data.code_1c.strip(), name=data.name.strip(),
                                inn=data.inn, kind=data.kind)
            session.add(item)
            await session.flush()
            session.add(audit(admin, "counterparties", item.id, "counterparty_created",
                              {"code_1c": item.code_1c, "name": item.name, "kind": item.kind}))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return CounterpartyOut(id=item.id, code_1c=item.code_1c, name=item.name,
                           inn=item.inn, kind=item.kind, is_active=item.is_active)


@router.patch("/counterparties/{counterparty_id}", response_model=CounterpartyOut)
async def update_counterparty(counterparty_id: int, data: CounterpartyPatch,
                              session: AsyncSession = Depends(get_session),
                              admin: CurrentUser = Depends(get_current_user)):
    check_kind(data.kind)
    try:
        async with session.begin():
            await writer_depot(session, admin)          # umumiy spravochnik (S2)
            item = await session.scalar(
                select(Counterparty).where(Counterparty.id == counterparty_id).with_for_update())
            if item is None:
                raise HTTPException(404, f"{counterparty_id} raqamli kontragent topilmadi")
            changes = {}
            for field in ("name", "inn", "kind"):
                value = getattr(data, field)
                if value is not None:
                    value = value.strip() if isinstance(value, str) else value
                    if value != getattr(item, field):
                        changes[field] = {"old": getattr(item, field), "new": value}
                        setattr(item, field, value)
            # Arxivlash: avval maydon qabul qilinardi-yu, saqlanmasdi —
            # kontragent "o'chirilgach" keyingi yuklashda qaytib chiqardi.
            if data.is_active is not None and data.is_active != item.is_active:
                check_restore(admin, item.is_active, data.is_active)
                if data.is_active:
                    await restore_conflict(session, "counterparties", item)
                changes["is_active"] = {"old": item.is_active, "new": data.is_active}
                item.is_active = data.is_active
            if changes:
                session.add(audit(admin, "counterparties", item.id,
                                  "counterparty_updated", changes))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return CounterpartyOut(id=item.id, code_1c=item.code_1c, name=item.name,
                           inn=item.inn, kind=item.kind, is_active=item.is_active)


# ---------------------------------------------------------------------------
# Rezervuarlar
# ---------------------------------------------------------------------------
TANK_STATUSES = ("active", "maintenance", "decommissioned")


class TankIn(BaseModel):
    code: str = Field(min_length=1, max_length=50, description="Rezervuar raqami, masalan R-1")
    capacity_l: Decimal = Field(gt=0, description="Nominal sig'im, litr")
    kind: str | None = Field(default=None, max_length=20, description="RVS / RGS")
    capacity_label: str | None = Field(default=None, max_length=40,
                                       description="Hajm belgisi, masalan V-1000")
    product_id: int | None = Field(default=None, description="Biriktirilgan mahsulot")
    depot_id: int | None = Field(default=None, description="Neftbaza (bo'sh bo'lsa — sizniki)")


class TankMeasurementIn(BaseModel):
    """Qo'lda o'lchash natijasi.

    Yuborilganda rezervuarning o'lchov vaqti yangilanadi va qoldiq shu
    qiymatdan boshlab qayta hisoblanadi.
    """
    level_cm: Decimal | None = Field(default=None, ge=0, description="Umumiy sath, sm")
    volume_l: Decimal | None = Field(default=None, ge=0, description="Umumiy hajm, litr")
    # Chegaralarni solve_mass_volume_density tekshiradi — tushunarli xabar bilan (T7)
    net_l: Decimal | None = Field(default=None, description="Sof hajm, litr")
    net_kg: Decimal | None = Field(default=None, description="Sof og'irlik, kg")
    density: Decimal | None = Field(default=None, description="Zichlik, kg/l")


class TankPatch(BaseModel):
    capacity_l: Decimal | None = Field(default=None, gt=0)
    capacity_label: str | None = Field(default=None, max_length=40)
    kind: str | None = Field(default=None, max_length=20)
    product_id: int | None = None
    measurement: TankMeasurementIn | None = Field(
        default=None, description="Qo'lda o'lchash natijasi; yuborilsa qoldiq shundan boshlanadi")
    status: str | None = Field(default=None, description=" | ".join(TANK_STATUSES))


class TankRefOut(BaseModel):
    id: int
    depot_id: int
    code: str
    capacity_l: Decimal
    capacity_label: str | None = None
    kind: str | None = None
    product_id: int | None
    product: str | None
    # Oxirgi qo'lda o'lchov
    measured_level_cm: Decimal | None = None
    measured_volume_l: Decimal | None = None
    measured_net_l: Decimal | None = None
    measured_net_kg: Decimal | None = None
    measured_density: Decimal | None = None
    measured_at: datetime | None = None
    # Joriy qoldiq: o'lchov + keyingi kirim - keyingi chiqim
    balance_kg: Decimal = Decimal("0")
    balance_l: Decimal | None = None
    status: str
    calibration_rows: int
    calibration_valid_from: date | None


async def tank_balance(session: AsyncSession, tank: Tank) -> Decimal:
    """Rezervuarning joriy qoldig'i, kg (balance.tank_balance ning kg qismi)."""
    return (await balance_of(session, tank)).kg


async def tank_row_out(session: AsyncSession, tank: Tank) -> TankRefOut:
    """Rezervuar ma'lumoti va uning kalibrovka jadvali holati."""
    product_name = None
    if tank.product_id is not None:
        product_name = await session.scalar(
            select(Product.name).where(Product.id == tank.product_id))
    latest = await session.scalar(
        select(func.max(TankCalibration.valid_from)).where(TankCalibration.tank_id == tank.id))
    rows = 0
    if latest is not None:
        rows = await session.scalar(
            select(func.count()).select_from(TankCalibration)
            .where(TankCalibration.tank_id == tank.id, TankCalibration.valid_from == latest)
        ) or 0
    # Joriy qoldiq: oxirgi o'lchov + keyingi harakatlar — kg va litrda.
    # Litr harakatlar jurnalidan yig'iladi, zichlikdan taxmin qilinmaydi:
    # o'lchovi yo'q rezervuar ham panelda to'g'ri foiz bilan ko'rinadi.
    current = await balance_of(session, tank)
    balance_kg, balance_l = current.kg, current.litres

    return TankRefOut(
        id=tank.id, depot_id=tank.depot_id, code=tank.code, capacity_l=tank.capacity_l,
        capacity_label=tank.capacity_label,
        kind=tank.kind, product_id=tank.product_id, product=product_name, status=tank.status,
        measured_level_cm=tank.measured_level_cm,
        measured_volume_l=tank.measured_volume_l,
        measured_net_l=tank.measured_net_l,
        measured_net_kg=tank.measured_net_kg,
        measured_density=tank.measured_density,
        measured_at=tank.measured_at,
        balance_kg=balance_kg, balance_l=balance_l,
        calibration_rows=rows, calibration_valid_from=latest,
    )


@router.get("/tanks", response_model=list[TankRefOut])
async def list_tanks(depot_id: int | None = None,
                     include_archived: bool = True,
                     session: AsyncSession = Depends(get_session),
                     user: CurrentUser = Depends(get_current_user)):
    """Rezervuarlar ro'yxati: har birida kalibrovka jadvali bor-yo'qligi ko'rinadi.

    Hisobdan chiqarilgan (arxivdagi) rezervuarlar faqat administratorga."""
    stmt = apply_depot_filter(select(Tank), Tank.depot_id, user, depot_id)
    if not sees_archive(user, include_archived):
        stmt = stmt.where(Tank.status != "decommissioned")
    tanks = (await session.scalars(stmt.order_by(Tank.code))).all()
    return [await tank_row_out(session, t) for t in tanks]


@router.post("/tanks", response_model=TankRefOut, status_code=201)
async def create_tank(data: TankIn,
                      session: AsyncSession = Depends(get_session),
                      admin: CurrentUser = Depends(get_current_user)):
    try:
        async with session.begin():
            depot_id = await target_depot(session, admin, data.depot_id)
            if data.product_id is not None:
                await product_for_depot(session, data.product_id, depot_id)
            tank = Tank(depot_id=depot_id, code=data.code.strip(),
                        capacity_l=data.capacity_l, product_id=data.product_id,
                        kind=(data.kind or None),
                        capacity_label=(data.capacity_label or None), status="active")
            session.add(tank)
            await session.flush()
            session.add(audit(admin, "tanks", tank.id, "tank_created",
                              {"code": tank.code, "capacity_l": str(tank.capacity_l)}))
            await session.refresh(tank)
            result = await tank_row_out(session, tank)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return result


@router.patch("/tanks/{tank_id}", response_model=TankRefOut)
async def update_tank(tank_id: int, data: TankPatch,
                      session: AsyncSession = Depends(get_session),
                      admin: CurrentUser = Depends(get_current_user)):
    if data.status is not None and data.status not in TANK_STATUSES:
        raise HTTPException(422, f"status quyidagilardan biri: {', '.join(TANK_STATUSES)}")
    try:
        async with session.begin():
            tank = await session.scalar(
                select(Tank).where(Tank.id == tank_id).with_for_update())
            if tank is None:
                raise HTTPException(404, f"{tank_id} raqamli rezervuar topilmadi")
            scope = depot_scope(admin)
            if scope is not None and tank.depot_id not in scope:
                raise HTTPException(403, "Bu rezervuar boshqa neftbazaga tegishli")
            await check_record_depot(session, admin, tank.depot_id, f"{tank.code} rezervuari")
            if data.status is not None:
                # Hisobdan chiqarilgan rezervuarni qaytarish — arxivdan tiklash (S2)
                check_restore(admin, tank.status != "decommissioned",
                              data.status != "decommissioned")
                if tank.status == "decommissioned" and data.status != "decommissioned":
                    await restore_conflict(session, "tanks", tank)

            changes = {}
            if data.capacity_l is not None and data.capacity_l != tank.capacity_l:
                changes["capacity_l"] = {"old": str(tank.capacity_l), "new": str(data.capacity_l)}
                tank.capacity_l = data.capacity_l
            if data.product_id is not None and data.product_id != tank.product_id:
                await product_for_depot(session, data.product_id, tank.depot_id)
                changes["product_id"] = {"old": tank.product_id, "new": data.product_id}
                tank.product_id = data.product_id
            if data.kind is not None and data.kind != tank.kind:
                changes["kind"] = {"old": tank.kind, "new": data.kind}
                tank.kind = data.kind
            if data.capacity_label is not None and data.capacity_label != tank.capacity_label:
                changes["capacity_label"] = {"old": tank.capacity_label,
                                             "new": data.capacity_label}
                tank.capacity_label = data.capacity_label
            if data.status is not None and data.status != tank.status:
                changes["status"] = {"old": tank.status, "new": data.status}
                tank.status = data.status

            if data.measurement is not None:
                # Qo'lda o'lchash natijasi: hisob shu paytdan qayta boshlanadi.
                # Yetishmagan qiymatni zichlik orqali to'ldiramiz, shunda
                # operator kg yoki litrdan bittasini kiritsa yetarli bo'ladi.
                # T7: kg, litr va zichlikdan istalgan ikkitasi yetarli, uchinchisi
                # hisoblanadi; uchalasi kelsa — mosligi tekshiriladi (S9, 0,1%).
                m = data.measurement
                density = m.density
                if density is None and (m.net_kg is None or m.net_l is None):
                    # Faqat kg yoki faqat litr kelgan — oxirgi o'lchov zichligi
                    # olinadi (avvalgi xulq saqlanadi)
                    density = tank.measured_density
                try:
                    net_kg, net_l, density = solve_mass_volume_density(
                        m.net_kg, m.net_l, density)
                except MeasurementError as error:
                    raise HTTPException(422, str(error))

                before = await tank_balance(session, tank)
                tank.measured_level_cm = m.level_cm
                tank.measured_volume_l = m.volume_l
                tank.measured_net_l = net_l
                tank.measured_net_kg = net_kg
                tank.measured_density = density
                tank.measured_at = datetime.now(timezone.utc)
                changes["measurement"] = {
                    "old_balance_kg": str(before), "new_balance_kg": str(net_kg),
                    "level_cm": str(m.level_cm), "density": str(density),
                }

            if changes:
                session.add(audit(admin, "tanks", tank.id, "tank_updated", changes))
                await session.flush()
                await session.refresh(tank)
            result = await tank_row_out(session, tank)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return result


# ---------------------------------------------------------------------------
# Kalibrovka jadvali
# ---------------------------------------------------------------------------
class CalibrationRow(BaseModel):
    level_mm: int = Field(ge=0)
    volume_l: Decimal = Field(ge=0)


class CalibrationIn(BaseModel):
    valid_from: date = Field(description="Jadval shu sanadan boshlab amal qiladi")
    rows: list[CalibrationRow] = Field(min_length=2, description="Kamida ikkita nuqta")


class CalibrationOut(BaseModel):
    tank_id: int
    tank: str
    valid_from: date
    rows_saved: int
    min_level_mm: int
    max_level_mm: int
    max_volume_l: Decimal


def validate_rows(rows: list[CalibrationRow]) -> list[CalibrationRow]:
    """Kalibrovka jadvali tekshiruvi: takror sath yo'q, hajm sath bilan birga o'sadi."""
    if len(rows) > MAX_CALIBRATION_ROWS:
        raise HTTPException(422, f"Jadval juda katta: {len(rows)} qator "
                                 f"(ruxsat etilgani {MAX_CALIBRATION_ROWS})")
    ordered = sorted(rows, key=lambda r: r.level_mm)
    for previous, current in zip(ordered, ordered[1:]):
        if previous.level_mm == current.level_mm:
            raise HTTPException(422, f"{current.level_mm} mm sathi ikki marta kiritilgan")
        if current.volume_l < previous.volume_l:
            raise HTTPException(
                422,
                f"{current.level_mm} mm da hajm kamayib ketdi "
                f"({previous.volume_l} -> {current.volume_l}). "
                f"Sath oshganda hajm kamaymasligi kerak",
            )
    return ordered


async def save_calibration(session: AsyncSession, tank: Tank, valid_from: date,
                           rows: list[CalibrationRow], admin: CurrentUser) -> CalibrationOut:
    ordered = validate_rows(rows)

    # Shu sanadagi eski versiya bo'lsa, uni almashtiramiz (xato kiritilgan jadvalni tuzatish uchun)
    existing = (await session.scalars(
        select(TankCalibration).where(TankCalibration.tank_id == tank.id,
                                      TankCalibration.valid_from == valid_from))).all()
    for row in existing:
        await session.delete(row)
    await session.flush()

    for row in ordered:
        session.add(TankCalibration(tank_id=tank.id, level_mm=row.level_mm,
                                    volume_l=row.volume_l, valid_from=valid_from))

    session.add(audit(admin, "tank_calibration", tank.id, "calibration_loaded",
                      {"valid_from": str(valid_from), "rows": len(ordered),
                       "replaced": len(existing)}))

    return CalibrationOut(
        tank_id=tank.id, tank=tank.code, valid_from=valid_from, rows_saved=len(ordered),
        min_level_mm=ordered[0].level_mm, max_level_mm=ordered[-1].level_mm,
        max_volume_l=ordered[-1].volume_l,
    )


async def get_tank_for_admin(session: AsyncSession, tank_id: int, admin: CurrentUser) -> Tank:
    """Kalibrovka yoziladigan rezervuar: operator — faqat smenasi bazasida (T2)."""
    tank = await session.scalar(select(Tank).where(Tank.id == tank_id))
    if tank is None:
        raise HTTPException(404, f"{tank_id} raqamli rezervuar topilmadi")
    scope = depot_scope(admin)
    if scope is not None and tank.depot_id not in scope:
        raise HTTPException(403, "Bu rezervuar boshqa neftbazaga tegishli")
    await check_record_depot(session, admin, tank.depot_id, f"{tank.code} rezervuari")
    return tank


@router.get("/tanks/{tank_id}/calibration", response_model=list[CalibrationRow])
async def get_calibration(tank_id: int, at: date | None = None,
                          session: AsyncSession = Depends(get_session),
                          user: CurrentUser = Depends(get_current_user)):
    """Rezervuarning kalibrovka jadvali (berilgan sanada amal qiladigan versiya)."""
    at = at or date.today()
    valid_from = await session.scalar(
        select(func.max(TankCalibration.valid_from))
        .where(TankCalibration.tank_id == tank_id, TankCalibration.valid_from <= at))
    if valid_from is None:
        return []
    rows = (await session.scalars(
        select(TankCalibration)
        .where(TankCalibration.tank_id == tank_id, TankCalibration.valid_from == valid_from)
        .order_by(TankCalibration.level_mm))).all()
    return [CalibrationRow(level_mm=r.level_mm, volume_l=r.volume_l) for r in rows]


@router.post("/tanks/{tank_id}/calibration", response_model=CalibrationOut, status_code=201)
async def load_calibration(tank_id: int, data: CalibrationIn,
                           session: AsyncSession = Depends(get_session),
                           admin: CurrentUser = Depends(get_current_user)):
    """Kalibrovka jadvalini qo'lda (JSON ko'rinishida) yuklaydi.

    Eski versiyalar o'chirilmaydi: yangi `valid_from` sanasi bilan yangi versiya
    qo'shiladi, eski hujjatlar esa o'z davridagi jadval bo'yicha qayta hisoblanadi.
    """
    try:
        async with session.begin():
            tank = await get_tank_for_admin(session, tank_id, admin)
            result = await save_calibration(session, tank, data.valid_from, data.rows, admin)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return result


@router.post("/tanks/{tank_id}/calibration/csv", response_model=CalibrationOut, status_code=201)
async def load_calibration_csv(tank_id: int,
                               valid_from: date = Form(description="Amal qilish sanasi"),
                               file: UploadFile = File(description="CSV: level_mm;volume_l"),
                               session: AsyncSession = Depends(get_session),
                               admin: CurrentUser = Depends(get_current_user)):
    """Kalibrovka jadvalini CSV fayldan yuklaydi.

    Fayl ikki ustundan iborat: `level_mm` va `volume_l`. Ajratgich — nuqta-vergul
    yoki vergul. Birinchi qator sarlavha bo'lishi mumkin. Kasr qismi uchun nuqta
    ham, vergul ham qabul qilinadi (Excel ruscha formatda vergul yozadi).
    """
    raw = await file.read()
    if len(raw) > 2_000_000:
        raise HTTPException(413, "Fayl juda katta (2 MB dan oshmasin)")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("cp1251")       # Excel ba'zan shu kodlashda saqlaydi
        except UnicodeDecodeError:
            raise HTTPException(422, "Fayl kodlashini o'qib bo'lmadi (UTF-8 yoki Windows-1251 kerak)")

    delimiter = ";" if text.count(";") >= text.count(",") else ","
    rows: list[CalibrationRow] = []
    for line_number, parts in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), start=1):
        if len(parts) < 2 or not any(p.strip() for p in parts):
            continue
        level_text, volume_text = parts[0].strip(), parts[1].strip()
        try:
            level = int(Decimal(level_text.replace(",", ".").replace(" ", "")))
            volume = Decimal(volume_text.replace(",", ".").replace(" ", ""))
        except Exception:
            if line_number == 1:
                continue                      # sarlavha qatori
            raise HTTPException(422, f"{line_number}-qatorni o'qib bo'lmadi: {parts[:2]}")
        if level < 0 or volume < 0:
            raise HTTPException(422, f"{line_number}-qatorda manfiy qiymat")
        rows.append(CalibrationRow(level_mm=level, volume_l=volume))

    if len(rows) < 2:
        raise HTTPException(422, "Faylda kamida ikkita qator bo'lishi kerak "
                                 "(ustunlar: level_mm; volume_l)")
    try:
        async with session.begin():
            tank = await get_tank_for_admin(session, tank_id, admin)
            result = await save_calibration(session, tank, valid_from, rows, admin)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return result


# ---------------------------------------------------------------------------
# Neftbazalar
# ---------------------------------------------------------------------------
class DepotIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=50,
                             description="Qisqa kod; ko'rsatilmasa nomdan yasaladi")
    address: str | None = Field(default=None, max_length=300)


class DepotPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=300)
    is_active: bool | None = None


class DepotOut(BaseModel):
    id: int
    code: str
    name: str
    is_active: bool


def _depot_code(name: str, taken: set[str]) -> str:
    """Nomdan qisqa kod yasaydi: "Zirabod neftbazasi" -> "ZIRABOD-NEFTBAZASI"."""
    base = "".join(ch if ch.isalnum() else "-" for ch in name.upper())
    base = "-".join(part for part in base.split("-") if part)[:40] or "BAZA"
    code, n = base, 1
    while code in taken:
        n += 1
        code = f"{base}-{n}"
    return code


@router.get("/depots", response_model=list[DepotOut])
async def list_depots(include_archived: bool = True,
                      session: AsyncSession = Depends(get_session),
                      user: CurrentUser = Depends(get_current_user)):
    stmt = select(Depot).order_by(Depot.name)
    if not sees_archive(user, include_archived):
        stmt = stmt.where(Depot.is_active)
    rows = (await session.scalars(stmt)).all()
    return [DepotOut(id=d.id, code=d.code, name=d.name, is_active=d.is_active) for d in rows]


@router.post("/depots", response_model=DepotOut, status_code=201)
async def create_depot(data: DepotIn,
                       session: AsyncSession = Depends(get_session),
                       admin: CurrentUser = Depends(require_admin)):
    """Yangi neftbaza qo'shadi."""
    try:
        async with session.begin():
            taken = set((await session.scalars(select(Depot.code))).all())
            depot = Depot(
                name=data.name.strip(),
                code=(data.code or "").strip() or _depot_code(data.name.strip(), taken),
                address=(data.address or None),
                is_active=True,
            )
            session.add(depot)
            await session.flush()
            session.add(audit(admin, "depots", depot.id, "depot_created",
                              {"code": depot.code, "name": depot.name}))
            await session.refresh(depot)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return DepotOut(id=depot.id, code=depot.code, name=depot.name, is_active=depot.is_active)


@router.patch("/depots/{depot_id}", response_model=DepotOut)
async def update_depot(depot_id: int, data: DepotPatch,
                       session: AsyncSession = Depends(get_session),
                       admin: CurrentUser = Depends(require_admin)):
    """Neftbaza nomini o'zgartiradi yoki uni arxivga oladi.

    Neftbaza o'chirilmaydi: unga bog'langan rezervuarlar, hujjatlar va
    harakatlar jurnali saqlanib qolishi kerak. `is_active=false` qilinganda
    baza ro'yxatlarda ko'rinmaydi, lekin eski ma'lumotlar buzilmaydi.
    """
    try:
        async with session.begin():
            depot = await session.scalar(
                select(Depot).where(Depot.id == depot_id).with_for_update())
            if depot is None:
                raise HTTPException(404, f"{depot_id} raqamli neftbaza topilmadi")

            changes: dict = {}
            if data.name is not None and data.name.strip() != depot.name:
                changes["name"] = {"old": depot.name, "new": data.name.strip()}
                depot.name = data.name.strip()
            if data.address is not None and data.address != depot.address:
                changes["address"] = {"old": depot.address, "new": data.address}
                depot.address = data.address
            if data.is_active is not None and data.is_active != depot.is_active:
                if not data.is_active:
                    # Faol rezervuari bor bazani arxivga olishga yo'l qo'ymaymiz
                    active_tanks = await session.scalar(
                        select(func.count()).select_from(Tank)
                        .where(Tank.depot_id == depot.id, Tank.status == "active")) or 0
                    if active_tanks:
                        raise HTTPException(
                            409, f"{depot.name} bazasida {active_tanks} ta faol rezervuar bor. "
                                 f"Avval ularni arxivga oling")
                else:
                    await restore_conflict(session, "depots", depot)   # T1
                changes["is_active"] = {"old": depot.is_active, "new": data.is_active}
                depot.is_active = data.is_active

            if changes:
                session.add(audit(admin, "depots", depot.id, "depot_updated", changes))
                await session.flush()
                await session.refresh(depot)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return DepotOut(id=depot.id, code=depot.code, name=depot.name, is_active=depot.is_active)


# ---------------------------------------------------------------------------
# Me'yoriy yo'qotish: mahsulot bo'yicha ruxsat etilgan farq foizi
# ---------------------------------------------------------------------------
class LossNormIn(BaseModel):
    product_id: int
    percent: Decimal = Field(ge=0, le=100, description="Me'yor, %")
    depot_id: int | None = None


class LossNormOut(BaseModel):
    id: int
    depot_id: int
    product_id: int
    product: str
    percent: Decimal
    is_active: bool = True


def norm_out(norm: LossNorm, product_name: str) -> LossNormOut:
    return LossNormOut(id=norm.id, depot_id=norm.depot_id, product_id=norm.product_id,
                       product=product_name, percent=norm.percent, is_active=norm.is_active)


@router.get("/loss-norms", response_model=list[LossNormOut])
async def list_loss_norms(depot_id: int | None = None,
                          include_archived: bool = False,
                          session: AsyncSession = Depends(get_session),
                          user: CurrentUser = Depends(get_current_user)):
    """Me'yorlar ro'yxati (standart — faqat faollari).

    Me'yori yo'q mahsulot uchun farq 0% deb hisoblanadi va o'tkazmada
    ogohlantirish chiqadi (qaror S8). Arxivdagilar `include_archived=true`
    bilan keladi (arxiv bo'limi uchun).
    """
    stmt = apply_depot_filter(
        select(LossNorm, Product.name).join(Product, Product.id == LossNorm.product_id),
        LossNorm.depot_id, user, depot_id)
    if not sees_archive(user, include_archived):
        stmt = stmt.where(LossNorm.is_active)
    rows = (await session.execute(stmt.order_by(Product.name))).all()
    return [norm_out(r.LossNorm, r.name) for r in rows]


@router.put("/loss-norms", response_model=LossNormOut)
async def set_loss_norm(data: LossNormIn,
                        session: AsyncSession = Depends(get_session),
                        admin: CurrentUser = Depends(get_current_user)):
    """Mahsulot uchun me'yorni o'rnatadi yoki yangilaydi.

    Me'yor o'zgarishi eski hujjatlarga ta'sir qilmaydi: ularda qo'llanilgan
    foiz va hisoblangan natija hujjat qatorida saqlangan.
    Arxivdagi (o'chirilgan) juftlik uchun yangi qator yaratilmaydi — eskisi
    yangi foiz bilan qayta faollashadi (qaror S12, operatorga ham ruxsat).
    """
    try:
        async with session.begin():
            depot_id = await target_depot(session, admin, data.depot_id)
            product = await product_for_depot(session, data.product_id, depot_id)

            norm = await session.scalar(
                select(LossNorm).where(LossNorm.depot_id == depot_id,
                                       LossNorm.product_id == data.product_id)
                .with_for_update())
            if norm is None:
                norm = LossNorm(depot_id=depot_id, product_id=data.product_id,
                                percent=data.percent)
                session.add(norm)
                action, changes = "loss_norm_created", {"percent": str(data.percent)}
            elif not norm.is_active:
                action = "loss_norm_restored"
                changes = {"percent": {"old": str(norm.percent), "new": str(data.percent)},
                           "is_active": {"old": False, "new": True}}
                norm.is_active = True
                norm.percent = data.percent
            elif Decimal(str(norm.percent)) == Decimal(str(data.percent)):
                # Qiymat o'zgarmagan — yozish ham, audit yozuvi ham kerak emas.
                # Audit jurnalidan o'chirib bo'lmaydi, shuning uchun unga
                # "o'zgardi: 0.65 → 0.65" kabi bo'sh yozuvlar tushmasligi kerak.
                action = None
            else:
                action = "loss_norm_updated"
                changes = {"percent": {"old": str(norm.percent), "new": str(data.percent)}}
                norm.percent = data.percent
            await session.flush()
            if action is not None:
                session.add(audit(admin, "loss_norms", norm.id, action,
                                  {"product": product.name, **changes}))
            await session.refresh(norm)
            result = norm_out(norm, product.name)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return result


@router.delete("/loss-norms/{norm_id}", status_code=204)
async def archive_loss_norm(norm_id: int,
                            session: AsyncSession = Depends(get_session),
                            user: CurrentUser = Depends(get_current_user)):
    """Me'yorni o'chiradi — aslida arxivlaydi (T6).

    Qator jismonan o'chirilmaydi: eski hujjatlarda qo'llangan foiz hujjat
    qatorining o'zida (norm_pct) saqlangan, shuning uchun ular o'zgarmaydi.
    Yangi hujjatlarda bu mahsulot uchun me'yor 0% olinadi va o'tkazmada
    ogohlantirish chiqadi (qaror S8). Arxivdan tiklash — T1 arxiv bo'limi.
    """
    async with session.begin():
        norm = await session.scalar(
            select(LossNorm).where(LossNorm.id == norm_id).with_for_update())
        if norm is None:
            raise HTTPException(404, f"{norm_id} raqamli me'yor topilmadi")
        scope = depot_scope(user)
        if scope is not None and norm.depot_id not in scope:
            raise HTTPException(403, "Bu me'yor boshqa neftbazaga tegishli")
        await check_record_depot(session, user, norm.depot_id, "Bu me'yor")
        if norm.is_active:
            product = await session.scalar(select(Product.name).where(Product.id == norm.product_id))
            norm.is_active = False
            session.add(audit(user, "loss_norms", norm.id, "loss_norm_archived",
                              {"product": product, "percent": str(norm.percent),
                               "is_active": {"old": True, "new": False}}))
    return None


# ---------------------------------------------------------------------------
# Yordamchi ro'yxatlar: avtomobil, pritsep, haydovchi, joy, viloyat, qurilma
# ---------------------------------------------------------------------------
LOOKUP_KINDS = ("auto", "trailer", "driver", "place", "region", "installation",
                "organization")


class LookupIn(BaseModel):
    kind: str = Field(description=" | ".join(LOOKUP_KINDS))
    value: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=200,
        description="Avtomobil/pritsep uchun tashkilot, tashkilot uchun STIR")


class LookupOut(BaseModel):
    id: int
    kind: str
    value: str
    note: str | None = None


def check_lookup_kind(kind: str | None) -> None:
    if kind is not None and kind not in LOOKUP_KINDS:
        raise HTTPException(422, f"kind quyidagilardan biri: {', '.join(LOOKUP_KINDS)}")


@router.get("/lookups", response_model=list[LookupOut])
async def list_lookups(kind: str | None = None,
                       session: AsyncSession = Depends(get_session),
                       user: CurrentUser = Depends(get_current_user)):
    """Forma tanlovlari uchun ro'yxatlar (faqat faollari). `kind` berilmasa — hammasi.

    Arxivdagi qiymatlar — GET /archive?kind=lookups (faqat administrator)."""
    check_lookup_kind(kind)
    stmt = select(LookupValue).where(LookupValue.is_active).order_by(
        LookupValue.kind, LookupValue.value)
    if kind:
        stmt = stmt.where(LookupValue.kind == kind)
    rows = (await session.scalars(stmt)).all()
    return [LookupOut(id=r.id, kind=r.kind, value=r.value, note=r.note) for r in rows]


@router.post("/lookups", response_model=LookupOut, status_code=201)
async def create_lookup(data: LookupIn,
                        session: AsyncSession = Depends(get_session),
                        admin: CurrentUser = Depends(get_current_user)):
    check_lookup_kind(data.kind)
    try:
        async with session.begin():
            await writer_depot(session, admin)          # umumiy spravochnik (S2)
            item = LookupValue(kind=data.kind, value=data.value.strip(),
                               note=(data.note or None))
            session.add(item)
            await session.flush()
            session.add(audit(admin, "lookup_values", item.id, "lookup_created",
                              {"kind": item.kind, "value": item.value}))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return LookupOut(id=item.id, kind=item.kind, value=item.value, note=item.note)


@router.delete("/lookups/{lookup_id}", status_code=204)
async def deactivate_lookup(lookup_id: int,
                            session: AsyncSession = Depends(get_session),
                            admin: CurrentUser = Depends(get_current_user)):
    """Ro'yxatdan olib tashlaydi (yozuv o'chirilmaydi: eski hujjatlarda ishlatilgan)."""
    async with session.begin():
        await writer_depot(session, admin)              # umumiy spravochnik (S2)
        item = await session.scalar(
            select(LookupValue).where(LookupValue.id == lookup_id).with_for_update())
        if item is None:
            raise HTTPException(404, f"{lookup_id} raqamli yozuv topilmadi")
        item.is_active = False
        session.add(audit(admin, "lookup_values", item.id, "lookup_deactivated",
                          {"kind": item.kind, "value": item.value}))
    return None
