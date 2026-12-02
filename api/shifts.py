"""Smena endpointlari: ochish, yopish va joriy smenani ko'rish.

Smena — bu ish navbati. Bazadagi trigger yopilgan smenaga provodka qilishni
taqiqlaydi, shuning uchun operator avval smenani ochishi kerak.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser, get_current_user
from common import db_error_text, resolve_depot
from database import get_session
from models import AuditLog, Document, Measurement, Shift, Tank, User

router = APIRouter(prefix="/shifts", tags=["shifts"])

# Smenani yopishga xalaqit beradigan holatlar: tugallanmagan hujjatlar
UNFINISHED_STATUSES = ("draft", "pending_approval")


class MeasurementIn(BaseModel):
    tank_id: int
    level_mm: int = Field(ge=0, description="O'lchangan sath, mm")
    density: float | None = Field(default=None, gt=0, lt=10,
                                 description="Zichlik, kg/l (masalan, 0.745)")
    temperature_c: float | None = Field(default=None, ge=-60, le=100)


class ShiftOpenIn(BaseModel):
    depot_id: int | None = Field(
        default=None,
        description="Neftbaza. Foydalanuvchiga biriktirilgan bo'lsa, bo'sh qoldiring",
    )
    measurements: list[MeasurementIn] = Field(
        default_factory=list,
        description="Smena boshidagi zamerlar (ixtiyoriy)",
    )


class ShiftCloseIn(BaseModel):
    measurements: list[MeasurementIn] = Field(
        default_factory=list,
        description="Smena oxiridagi zamerlar (ixtiyoriy)",
    )


class ShiftOut(BaseModel):
    shift_id: int
    depot_id: int
    status: str
    opened_at: datetime
    opened_by: str
    closed_at: datetime | None = None
    closed_by: str | None = None
    documents_total: int = 0
    documents_unfinished: int = 0


async def user_name(session: AsyncSession, user_id: int | None) -> str | None:
    if user_id is None:
        return None
    return await session.scalar(select(User.full_name).where(User.id == user_id))


async def document_counts(session: AsyncSession, shift_id: int) -> tuple[int, int]:
    """Smenadagi hujjatlar soni va ulardan nechtasi tugallanmagani."""
    total = await session.scalar(
        select(func.count()).select_from(Document).where(Document.shift_id == shift_id)
    )
    unfinished = await session.scalar(
        select(func.count()).select_from(Document).where(
            Document.shift_id == shift_id,
            Document.status.in_(UNFINISHED_STATUSES),
        )
    )
    return total or 0, unfinished or 0


async def save_measurements(session: AsyncSession, shift_id: int, depot_id: int,
                            kind: str, items: list[MeasurementIn]) -> None:
    """Zamerlarni saqlaydi. Rezervuar shu neftbazaga tegishli bo'lishi shart."""
    if not items:
        return
    tank_ids = {m.tank_id for m in items}
    rows = (await session.execute(
        select(Tank.id, Tank.depot_id).where(Tank.id.in_(tank_ids))
    )).all()
    found = {r.id: r.depot_id for r in rows}

    missing = tank_ids - found.keys()
    if missing:
        raise HTTPException(404, f"Rezervuar topilmadi: {sorted(missing)}")
    foreign = [tid for tid, did in found.items() if did != depot_id]
    if foreign:
        raise HTTPException(422, f"Rezervuar boshqa neftbazaga tegishli: {sorted(foreign)}")

    for m in items:
        session.add(Measurement(
            tank_id=m.tank_id,
            shift_id=shift_id,
            kind=kind,
            level_mm=m.level_mm,
            density=m.density,
            temperature_c=m.temperature_c,
        ))


@router.post("/open", response_model=ShiftOut, status_code=201)
async def open_shift(data: ShiftOpenIn,
                     session: AsyncSession = Depends(get_session),
                     user: CurrentUser = Depends(get_current_user)):
    """Neftbazada yangi smena ochadi.

    Bitta neftbazada bir vaqtda faqat bitta ochiq smena bo'lishi mumkin
    (buni bazadagi unikal indeks ham kafolatlaydi).
    """
    try:
        async with session.begin():
            depot_id = await resolve_depot(session, user, data.depot_id)

            open_shift_row = await session.scalar(
                select(Shift).where(Shift.depot_id == depot_id, Shift.status == "open")
            )
            if open_shift_row is not None:
                raise HTTPException(
                    409,
                    f"Neftbazada {open_shift_row.id} raqamli smena allaqachon ochiq. "
                    f"Avval uni yoping",
                )

            shift = Shift(depot_id=depot_id, opened_by=user.id, status="open")
            session.add(shift)
            await session.flush()          # shift.id ni olish uchun

            await save_measurements(session, shift.id, depot_id, "shift_open", data.measurements)

            session.add(AuditLog(
                user_id=user.id,
                entity="shifts",
                entity_id=shift.id,
                action="shift_opened",
                changes={"depot_id": depot_id, "measurements": len(data.measurements)},
            ))
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))

    return ShiftOut(
        shift_id=shift.id,
        depot_id=shift.depot_id,
        status=shift.status,
        opened_at=shift.opened_at,
        opened_by=user.full_name,
    )


@router.post("/close", response_model=ShiftOut)
async def close_shift(data: ShiftCloseIn,
                      depot_id: int | None = None,
                      session: AsyncSession = Depends(get_session),
                      user: CurrentUser = Depends(get_current_user)):
    """Ochiq smenani yopadi.

    Tugallanmagan hujjat (draft yoki pending_approval) qolgan bo'lsa, smena
    yopilmaydi: avval ularni provodka qilish yoki bekor qilish kerak.
    """
    try:
        async with session.begin():
            resolved_depot = await resolve_depot(session, user, depot_id)

            shift = await session.scalar(
                select(Shift)
                .where(Shift.depot_id == resolved_depot, Shift.status == "open")
                .with_for_update()
            )
            if shift is None:
                raise HTTPException(409, "Neftbazada ochiq smena yo'q")

            total, unfinished = await document_counts(session, shift.id)
            if unfinished:
                raise HTTPException(
                    409,
                    f"Smenada {unfinished} ta tugallanmagan hujjat bor. "
                    f"Ularni provodka qiling yoki bekor qiling, so'ng smenani yoping",
                )

            await save_measurements(session, shift.id, resolved_depot,
                                    "shift_close", data.measurements)

            shift.status = "closed"
            shift.closed_by = user.id
            shift.closed_at = func.now()
            await session.flush()
            await session.refresh(shift)   # closed_at ning haqiqiy qiymatini olamiz

            session.add(AuditLog(
                user_id=user.id,
                entity="shifts",
                entity_id=shift.id,
                action="shift_closed",
                changes={"documents": total, "measurements": len(data.measurements)},
            ))
            opened_by_name = await user_name(session, shift.opened_by)
    except DBAPIError as error:
        raise HTTPException(409, db_error_text(error))

    return ShiftOut(
        shift_id=shift.id,
        depot_id=shift.depot_id,
        status=shift.status,
        opened_at=shift.opened_at,
        opened_by=opened_by_name or "",
        closed_at=shift.closed_at,
        closed_by=user.full_name,
        documents_total=total,
    )


@router.get("/current", response_model=ShiftOut)
async def current_shift(depot_id: int | None = None,
                        session: AsyncSession = Depends(get_session),
                        user: CurrentUser = Depends(get_current_user)):
    """Neftbazadagi hozirgi ochiq smena. Ochiq smena bo'lmasa — 404."""
    resolved_depot = await resolve_depot(session, user, depot_id)
    shift = await session.scalar(
        select(Shift).where(Shift.depot_id == resolved_depot, Shift.status == "open")
    )
    if shift is None:
        raise HTTPException(404, "Neftbazada ochiq smena yo'q")

    total, unfinished = await document_counts(session, shift.id)
    return ShiftOut(
        shift_id=shift.id,
        depot_id=shift.depot_id,
        status=shift.status,
        opened_at=shift.opened_at,
        opened_by=await user_name(session, shift.opened_by) or "",
        documents_total=total,
        documents_unfinished=unfinished,
    )


@router.get("", response_model=list[ShiftOut])
async def list_shifts(depot_id: int | None = None,
                      limit: int = 20,
                      session: AsyncSession = Depends(get_session),
                      user: CurrentUser = Depends(get_current_user)):
    """Oxirgi smenalar ro'yxati (yangisidan eskisiga)."""
    limit = max(1, min(limit, 100))
    resolved_depot = await resolve_depot(session, user, depot_id)

    opener = User.__table__.alias("opener")
    closer = User.__table__.alias("closer")
    rows = (await session.execute(
        select(Shift, opener.c.full_name.label("opened_name"),
               closer.c.full_name.label("closed_name"))
        .outerjoin(opener, opener.c.id == Shift.opened_by)
        .outerjoin(closer, closer.c.id == Shift.closed_by)
        .where(Shift.depot_id == resolved_depot)
        .order_by(Shift.id.desc())
        .limit(limit)
    )).all()

    result = []
    for row in rows:
        shift = row.Shift
        total, unfinished = await document_counts(session, shift.id)
        result.append(ShiftOut(
            shift_id=shift.id,
            depot_id=shift.depot_id,
            status=shift.status,
            opened_at=shift.opened_at,
            opened_by=row.opened_name or "",
            closed_at=shift.closed_at,
            closed_by=row.closed_name,
            documents_total=total,
            documents_unfinished=unfinished,
        ))
    return result
