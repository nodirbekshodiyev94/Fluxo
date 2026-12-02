"""Spravochniklar: mahsulotlar, kontragentlar, rezervuarlar va kalibrovka jadvali.

O'qish barcha foydalanuvchilarga ochiq, o'zgartirish faqat administratorga.
Spravochnik yozuvlari o'chirilmaydi: ular hujjatlarga bog'langan, shuning uchun
faqat tahrirlanadi (rezervuar esa 'decommissioned' holatiga o'tkaziladi).
"""
import csv
import io
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser, get_current_user, require_admin
from common import db_error_text, resolve_depot
from database import get_session
from models import (AuditLog, Counterparty, Depot, LookupValue, LossNorm, Product,
                    Tank, TankCalibration)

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


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    density: Decimal | None = Field(default=None, gt=0, lt=10)


class ProductOut(BaseModel):
    id: int
    code_1c: str
    name: str
    density: Decimal


@router.get("/products", response_model=list[ProductOut])
async def list_products(session: AsyncSession = Depends(get_session),
                        user: CurrentUser = Depends(get_current_user)):
    rows = (await session.scalars(select(Product).order_by(Product.name))).all()
    return [ProductOut(id=p.id, code_1c=p.code_1c, name=p.name, density=p.density) for p in rows]


@router.post("/products", response_model=ProductOut, status_code=201)
async def create_product(data: ProductIn,
                         session: AsyncSession = Depends(get_session),
                         admin: CurrentUser = Depends(require_admin)):
    try:
        async with session.begin():
            product = Product(code_1c=data.code_1c.strip(), name=data.name.strip(),
                              density=data.density)
            session.add(product)
            await session.flush()
            session.add(audit(admin, "products", product.id, "product_created",
                              {"code_1c": product.code_1c, "name": product.name}))
            await session.refresh(product)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return ProductOut(id=product.id, code_1c=product.code_1c,
                      name=product.name, density=product.density)


@router.patch("/products/{product_id}", response_model=ProductOut)
async def update_product(product_id: int, data: ProductPatch,
                         session: AsyncSession = Depends(get_session),
                         admin: CurrentUser = Depends(require_admin)):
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
            changes = {}
            if data.name is not None and data.name.strip() != product.name:
                changes["name"] = {"old": product.name, "new": data.name.strip()}
                product.name = data.name.strip()
            if data.density is not None and data.density != product.density:
                changes["density"] = {"old": str(product.density), "new": str(data.density)}
                product.density = data.density
            if changes:
                session.add(audit(admin, "products", product.id, "product_updated", changes))
                await session.flush()
                # Bazadagi aniqlikni qaytaramiz: numeric(8,3) -> 752.500, 752.5 emas
                await session.refresh(product)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return ProductOut(id=product.id, code_1c=product.code_1c,
                      name=product.name, density=product.density)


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


class CounterpartyOut(BaseModel):
    id: int
    code_1c: str
    name: str
    inn: str | None
    kind: str


def check_kind(kind: str | None) -> None:
    if kind is not None and kind not in KIND_VALUES:
        raise HTTPException(422, f"kind quyidagilardan biri bo'lishi kerak: {', '.join(KIND_VALUES)}")


@router.get("/counterparties", response_model=list[CounterpartyOut])
async def list_counterparties(kind: str | None = None,
                              session: AsyncSession = Depends(get_session),
                              user: CurrentUser = Depends(get_current_user)):
    check_kind(kind)
    stmt = select(Counterparty).order_by(Counterparty.name)
    if kind:
        stmt = stmt.where(Counterparty.kind == kind)
    rows = (await session.scalars(stmt)).all()
    return [CounterpartyOut(id=c.id, code_1c=c.code_1c, name=c.name, inn=c.inn, kind=c.kind)
            for c in rows]


@router.post("/counterparties", response_model=CounterpartyOut, status_code=201)
async def create_counterparty(data: CounterpartyIn,
                              session: AsyncSession = Depends(get_session),
                              admin: CurrentUser = Depends(require_admin)):
    check_kind(data.kind)
    try:
        async with session.begin():
            item = Counterparty(code_1c=data.code_1c.strip(), name=data.name.strip(),
                                inn=data.inn, kind=data.kind)
            session.add(item)
            await session.flush()
            session.add(audit(admin, "counterparties", item.id, "counterparty_created",
                              {"code_1c": item.code_1c, "name": item.name, "kind": item.kind}))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return CounterpartyOut(id=item.id, code_1c=item.code_1c, name=item.name,
                           inn=item.inn, kind=item.kind)


@router.patch("/counterparties/{counterparty_id}", response_model=CounterpartyOut)
async def update_counterparty(counterparty_id: int, data: CounterpartyPatch,
                              session: AsyncSession = Depends(get_session),
                              admin: CurrentUser = Depends(require_admin)):
    check_kind(data.kind)
    try:
        async with session.begin():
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
            if changes:
                session.add(audit(admin, "counterparties", item.id,
                                  "counterparty_updated", changes))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return CounterpartyOut(id=item.id, code_1c=item.code_1c, name=item.name,
                           inn=item.inn, kind=item.kind)


# ---------------------------------------------------------------------------
# Rezervuarlar
# ---------------------------------------------------------------------------
TANK_STATUSES = ("active", "maintenance", "decommissioned")


class TankIn(BaseModel):
    code: str = Field(min_length=1, max_length=50, description="Rezervuar raqami, masalan R-1")
    capacity_l: Decimal = Field(gt=0, description="Nominal sig'im, litr")
    product_id: int | None = Field(default=None, description="Biriktirilgan mahsulot")
    depot_id: int | None = Field(default=None, description="Neftbaza (bo'sh bo'lsa — sizniki)")


class TankPatch(BaseModel):
    capacity_l: Decimal | None = Field(default=None, gt=0)
    product_id: int | None = None
    status: str | None = Field(default=None, description=" | ".join(TANK_STATUSES))


class TankRefOut(BaseModel):
    id: int
    depot_id: int
    code: str
    capacity_l: Decimal
    product_id: int | None
    product: str | None
    status: str
    calibration_rows: int
    calibration_valid_from: date | None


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
    return TankRefOut(
        id=tank.id, depot_id=tank.depot_id, code=tank.code, capacity_l=tank.capacity_l,
        product_id=tank.product_id, product=product_name, status=tank.status,
        calibration_rows=rows, calibration_valid_from=latest,
    )


@router.get("/tanks", response_model=list[TankRefOut])
async def list_tanks(depot_id: int | None = None,
                     session: AsyncSession = Depends(get_session),
                     user: CurrentUser = Depends(get_current_user)):
    """Rezervuarlar ro'yxati: har birida kalibrovka jadvali bor-yo'qligi ko'rinadi."""
    resolved = await resolve_depot(session, user, depot_id)
    tanks = (await session.scalars(
        select(Tank).where(Tank.depot_id == resolved).order_by(Tank.code))).all()
    return [await tank_row_out(session, t) for t in tanks]


@router.post("/tanks", response_model=TankRefOut, status_code=201)
async def create_tank(data: TankIn,
                      session: AsyncSession = Depends(get_session),
                      admin: CurrentUser = Depends(require_admin)):
    try:
        async with session.begin():
            depot_id = await resolve_depot(session, admin, data.depot_id)
            if data.product_id is not None:
                exists = await session.scalar(
                    select(Product.id).where(Product.id == data.product_id))
                if exists is None:
                    raise HTTPException(404, f"{data.product_id} raqamli mahsulot topilmadi")
            tank = Tank(depot_id=depot_id, code=data.code.strip(),
                        capacity_l=data.capacity_l, product_id=data.product_id,
                        status="active")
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
                      admin: CurrentUser = Depends(require_admin)):
    if data.status is not None and data.status not in TANK_STATUSES:
        raise HTTPException(422, f"status quyidagilardan biri: {', '.join(TANK_STATUSES)}")
    try:
        async with session.begin():
            tank = await session.scalar(
                select(Tank).where(Tank.id == tank_id).with_for_update())
            if tank is None:
                raise HTTPException(404, f"{tank_id} raqamli rezervuar topilmadi")
            if admin.depot_id is not None and tank.depot_id != admin.depot_id:
                raise HTTPException(403, "Bu rezervuar boshqa neftbazaga tegishli")

            changes = {}
            if data.capacity_l is not None and data.capacity_l != tank.capacity_l:
                changes["capacity_l"] = {"old": str(tank.capacity_l), "new": str(data.capacity_l)}
                tank.capacity_l = data.capacity_l
            if data.product_id is not None and data.product_id != tank.product_id:
                exists = await session.scalar(
                    select(Product.id).where(Product.id == data.product_id))
                if exists is None:
                    raise HTTPException(404, f"{data.product_id} raqamli mahsulot topilmadi")
                changes["product_id"] = {"old": tank.product_id, "new": data.product_id}
                tank.product_id = data.product_id
            if data.status is not None and data.status != tank.status:
                changes["status"] = {"old": tank.status, "new": data.status}
                tank.status = data.status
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
    tank = await session.scalar(select(Tank).where(Tank.id == tank_id))
    if tank is None:
        raise HTTPException(404, f"{tank_id} raqamli rezervuar topilmadi")
    if admin.depot_id is not None and tank.depot_id != admin.depot_id:
        raise HTTPException(403, "Bu rezervuar boshqa neftbazaga tegishli")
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
                           admin: CurrentUser = Depends(require_admin)):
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
                               admin: CurrentUser = Depends(require_admin)):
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
# Neftbazalar (faqat o'qish: yangi neftbaza kamdan-kam qo'shiladi)
# ---------------------------------------------------------------------------
class DepotOut(BaseModel):
    id: int
    code: str
    name: str
    is_active: bool


@router.get("/depots", response_model=list[DepotOut])
async def list_depots(session: AsyncSession = Depends(get_session),
                      user: CurrentUser = Depends(get_current_user)):
    rows = (await session.scalars(select(Depot).order_by(Depot.name))).all()
    return [DepotOut(id=d.id, code=d.code, name=d.name, is_active=d.is_active) for d in rows]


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


@router.get("/loss-norms", response_model=list[LossNormOut])
async def list_loss_norms(depot_id: int | None = None,
                          session: AsyncSession = Depends(get_session),
                          user: CurrentUser = Depends(get_current_user)):
    """Me'yorlar ro'yxati. Me'yori yo'q mahsulot uchun farq 0% deb hisoblanadi."""
    resolved = await resolve_depot(session, user, depot_id)
    rows = (await session.execute(
        select(LossNorm, Product.name)
        .join(Product, Product.id == LossNorm.product_id)
        .where(LossNorm.depot_id == resolved)
        .order_by(Product.name)
    )).all()
    return [LossNormOut(id=r.LossNorm.id, depot_id=r.LossNorm.depot_id,
                        product_id=r.LossNorm.product_id, product=r.name,
                        percent=r.LossNorm.percent) for r in rows]


@router.put("/loss-norms", response_model=LossNormOut)
async def set_loss_norm(data: LossNormIn,
                        session: AsyncSession = Depends(get_session),
                        admin: CurrentUser = Depends(require_admin)):
    """Mahsulot uchun me'yorni o'rnatadi yoki yangilaydi.

    Me'yor o'zgarishi eski hujjatlarga ta'sir qilmaydi: ularda qo'llanilgan
    foiz va hisoblangan natija hujjat qatorida saqlangan.
    """
    try:
        async with session.begin():
            depot_id = await resolve_depot(session, admin, data.depot_id)
            product = await session.scalar(
                select(Product).where(Product.id == data.product_id))
            if product is None:
                raise HTTPException(404, f"{data.product_id} raqamli mahsulot topilmadi")

            norm = await session.scalar(
                select(LossNorm).where(LossNorm.depot_id == depot_id,
                                       LossNorm.product_id == data.product_id)
                .with_for_update())
            if norm is None:
                norm = LossNorm(depot_id=depot_id, product_id=data.product_id,
                                percent=data.percent)
                session.add(norm)
                action, changes = "loss_norm_created", {"percent": str(data.percent)}
            else:
                action = "loss_norm_updated"
                changes = {"percent": {"old": str(norm.percent), "new": str(data.percent)}}
                norm.percent = data.percent
            await session.flush()
            session.add(audit(admin, "loss_norms", norm.id, action,
                              {"product": product.name, **changes}))
            await session.refresh(norm)
            result = LossNormOut(id=norm.id, depot_id=norm.depot_id,
                                 product_id=norm.product_id, product=product.name,
                                 percent=norm.percent)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return result


# ---------------------------------------------------------------------------
# Yordamchi ro'yxatlar: avtomobil, pritsep, haydovchi, joy, viloyat, qurilma
# ---------------------------------------------------------------------------
LOOKUP_KINDS = ("auto", "trailer", "driver", "place", "region", "installation")


class LookupIn(BaseModel):
    kind: str = Field(description=" | ".join(LOOKUP_KINDS))
    value: str = Field(min_length=1, max_length=200)


class LookupOut(BaseModel):
    id: int
    kind: str
    value: str


def check_lookup_kind(kind: str | None) -> None:
    if kind is not None and kind not in LOOKUP_KINDS:
        raise HTTPException(422, f"kind quyidagilardan biri: {', '.join(LOOKUP_KINDS)}")


@router.get("/lookups", response_model=list[LookupOut])
async def list_lookups(kind: str | None = None,
                       session: AsyncSession = Depends(get_session),
                       user: CurrentUser = Depends(get_current_user)):
    """Forma tanlovlari uchun ro'yxatlar. `kind` berilmasa — hammasi."""
    check_lookup_kind(kind)
    stmt = select(LookupValue).where(LookupValue.is_active).order_by(
        LookupValue.kind, LookupValue.value)
    if kind:
        stmt = stmt.where(LookupValue.kind == kind)
    rows = (await session.scalars(stmt)).all()
    return [LookupOut(id=r.id, kind=r.kind, value=r.value) for r in rows]


@router.post("/lookups", response_model=LookupOut, status_code=201)
async def create_lookup(data: LookupIn,
                        session: AsyncSession = Depends(get_session),
                        admin: CurrentUser = Depends(require_admin)):
    check_lookup_kind(data.kind)
    try:
        async with session.begin():
            item = LookupValue(kind=data.kind, value=data.value.strip())
            session.add(item)
            await session.flush()
            session.add(audit(admin, "lookup_values", item.id, "lookup_created",
                              {"kind": item.kind, "value": item.value}))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))
    return LookupOut(id=item.id, kind=item.kind, value=item.value)


@router.delete("/lookups/{lookup_id}", status_code=204)
async def deactivate_lookup(lookup_id: int,
                            session: AsyncSession = Depends(get_session),
                            admin: CurrentUser = Depends(require_admin)):
    """Ro'yxatdan olib tashlaydi (yozuv o'chirilmaydi: eski hujjatlarda ishlatilgan)."""
    async with session.begin():
        item = await session.scalar(
            select(LookupValue).where(LookupValue.id == lookup_id).with_for_update())
        if item is None:
            raise HTTPException(404, f"{lookup_id} raqamli yozuv topilmadi")
        item.is_active = False
        session.add(audit(admin, "lookup_values", item.id, "lookup_deactivated",
                          {"kind": item.kind, "value": item.value}))
    return None
