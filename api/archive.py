"""Arxiv bo'limi: arxivlangan ma'lumotlarni ko'rish va tiklash (T1).

Arxivlash = soft delete: qator o'chirilmaydi, faqat bayroq o'zgaradi
(`is_active=false`, rezervuarda `status='decommissioned'`). Shuning uchun
tiklashda yozuv O'SHA id bilan qayta faollashadi va unga bog'langan
hamma narsa (hujjatlar, harakatlar, kalibrovka, me'yorlar) saqlanib qoladi.
Jismonan o'chirish bilan aralashtirilmaydi — bu modulda DELETE yo'q.

Qoidalar:
  * ko'rish va tiklash — faqat administrator (operator va mehmon → 403);
  * tiklashdan oldin konflikt tekshiriladi (`restore_conflict`):
      - ota yozuv faol bo'lishi kerak: rezervuar, nomenklatura, me'yor →
        neftbaza; rezervuar, me'yor → mahsulot; foydalanuvchi → bazalari;
      - faol yozuvlar orasida nom / kod takrorlanmasligi kerak;
    aks holda 409 va tushunarli xabar;
  * har bir tiklash audit_log'ga `restored` amali bilan yoziladi.
Konflikt tekshiruvi PATCH orqali qayta faollashtirishda ham ishlatiladi
(refs.py, users.py) — qoida bitta joyda.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser, require_admin
from database import get_session
from models import (AuditLog, Counterparty, Depot, LookupValue, LossNorm, Product,
                    Tank, User)

router = APIRouter(prefix="/archive", tags=["Arxiv"])

DECOMMISSIONED = "decommissioned"

#: tur → (model, audit uchun jadval nomi, o'zbekcha nomi)
KINDS = {
    "depots": (Depot, "depots", "Neftbaza"),
    "products": (Product, "products", "Nomenklatura"),
    "counterparties": (Counterparty, "counterparties", "Kontragent"),
    "tanks": (Tank, "tanks", "Rezervuar"),
    "lookups": (LookupValue, "lookup_values", "Ro'yxat qiymati"),
    "loss_norms": (LossNorm, "loss_norms", "Me'yoriy yo'qotish"),
    "users": (User, "users", "Foydalanuvchi"),
}


#: Ichki kodlar o'rniga foydalanuvchiga ko'rinadigan nomlar (T5: interfeysda
#: inglizcha kod qolmasin; rus tiliga lug'at o'giradi)
COUNTERPARTY_KIND_TEXT = {"supplier": "yetkazib beruvchi", "customer": "xaridor",
                          "carrier": "tashuvchi", "mixed": "aralash"}
LOOKUP_KIND_TEXT = {"auto": "avtomobil", "trailer": "pritsep", "driver": "haydovchi",
                    "place": "yo'nalish", "region": "viloyat", "installation": "qurilma",
                    "organization": "tashkilot"}


def is_archived(kind: str, obj) -> bool:
    if kind == "tanks":
        return obj.status == DECOMMISSIONED
    return not obj.is_active


def _same(column, value: str):
    return func.lower(func.trim(column)) == value.strip().lower()


async def _depot(session: AsyncSession, depot_id: int | None) -> Depot | None:
    if depot_id is None:
        return None
    return await session.scalar(select(Depot).where(Depot.id == depot_id))


async def _need_active_depot(session, depot_id, what: str) -> None:
    depot = await _depot(session, depot_id)
    if depot is not None and not depot.is_active:
        raise HTTPException(
            409, f"{what} \"{depot.name}\" neftbazasiga tegishli, u esa arxivda. "
                 f"Avval neftbazani tiklang")


async def restore_conflict(session: AsyncSession, kind: str, obj) -> None:
    """Tiklash mumkin emas bo'lsa — 409 (xabar foydalanuvchiga ko'rsatiladi)."""
    if kind == "depots":
        dup = await session.scalar(select(Depot.name).where(
            Depot.is_active, Depot.id != obj.id, _same(Depot.name, obj.name)))
        if dup:
            raise HTTPException(409, f"\"{dup}\" nomli faol neftbaza allaqachon bor")

    elif kind == "products":
        await _need_active_depot(session, obj.depot_id, f"\"{obj.name}\" mahsuloti")
        stmt = select(Product.name).where(
            Product.is_active, Product.id != obj.id, _same(Product.name, obj.name))
        stmt = stmt.where(Product.depot_id.is_(None) if obj.depot_id is None
                          else Product.depot_id == obj.depot_id)
        if await session.scalar(stmt):
            raise HTTPException(
                409, f"\"{obj.name}\" nomli faol nomenklatura shu bazada allaqachon bor — "
                     f"ikki xil yozuv chalkashlik keltiradi")

    elif kind == "counterparties":
        dup = await session.scalar(select(Counterparty.name).where(
            Counterparty.is_active, Counterparty.id != obj.id,
            _same(Counterparty.name, obj.name)))
        if dup:
            raise HTTPException(409, f"\"{dup}\" nomli faol kontragent allaqachon bor")
        if obj.inn:
            dup = await session.scalar(select(Counterparty.name).where(
                Counterparty.is_active, Counterparty.id != obj.id, Counterparty.inn == obj.inn))
            if dup:
                raise HTTPException(409, f"STIR {obj.inn} faol kontragentda band: \"{dup}\"")

    elif kind == "tanks":
        await _need_active_depot(session, obj.depot_id, f"{obj.code} rezervuari")
        if obj.product_id is not None:
            product = await session.scalar(select(Product).where(Product.id == obj.product_id))
            if product is not None and not product.is_active:
                raise HTTPException(
                    409, f"{obj.code} rezervuarining mahsuloti \"{product.name}\" arxivda. "
                         f"Avval mahsulotni tiklang")
        dup = await session.scalar(select(Tank.id).where(
            Tank.status != DECOMMISSIONED, Tank.id != obj.id,
            Tank.depot_id == obj.depot_id, _same(Tank.code, obj.code)))
        if dup:
            raise HTTPException(409, f"Shu bazada {obj.code} kodli faol rezervuar allaqachon bor")

    elif kind == "lookups":
        dup = await session.scalar(select(LookupValue.id).where(
            LookupValue.is_active, LookupValue.id != obj.id,
            LookupValue.kind == obj.kind, _same(LookupValue.value, obj.value)))
        if dup:
            raise HTTPException(409, f"\"{obj.value}\" qiymati ro'yxatda allaqachon faol")

    elif kind == "loss_norms":
        await _need_active_depot(session, obj.depot_id, "Bu me'yor")
        product = await session.scalar(select(Product).where(Product.id == obj.product_id))
        if product is not None and not product.is_active:
            raise HTTPException(
                409, f"Me'yor mahsuloti \"{product.name}\" arxivda. Avval mahsulotni tiklang")

    elif kind == "users":
        rows = (await session.execute(text(
            """SELECT d.name FROM neftbaza.user_depots ud
               JOIN neftbaza.depots d ON d.id = ud.depot_id
               WHERE ud.user_id = :u AND NOT d.is_active"""), {"u": obj.id})).all()
        if rows:
            names = ", ".join(f"\"{r[0]}\"" for r in rows)
            raise HTTPException(
                409, f"Foydalanuvchi arxivdagi neftbazaga biriktirilgan: {names}. "
                     f"Avval bazani tiklang yoki foydalanuvchining bazalarini o'zgartiring")


async def _depot_names(session) -> dict[int, str]:
    return {d.id: d.name for d in (await session.scalars(select(Depot))).all()}


async def _archived_at(session, entity: str, ids: list[int]) -> dict[int, str]:
    """Yozuv oxirgi marta qachon arxivlangan (audit jurnalidan, bo'lsa)."""
    if not ids:
        return {}
    rows = (await session.execute(
        select(AuditLog.entity_id, func.max(AuditLog.created_at))
        .where(AuditLog.entity == entity, AuditLog.entity_id.in_(ids))
        .group_by(AuditLog.entity_id))).all()
    return {r[0]: r[1].isoformat() if r[1] else None for r in rows}


class ArchiveRow(BaseModel):
    kind: str
    kind_label: str
    id: int
    name: str
    details: str = ""
    depot: str | None = None
    changed_at: str | None = None


@router.get("", response_model=list[ArchiveRow])
async def list_archive(kind: str | None = None,
                       session: AsyncSession = Depends(get_session),
                       admin: CurrentUser = Depends(require_admin)):
    """Barcha turdagi arxivlangan yozuvlar (faqat administrator)."""
    if kind is not None and kind not in KINDS:
        raise HTTPException(422, f"Noma'lum tur: {kind}. Mumkin: {', '.join(KINDS)}")
    depots = await _depot_names(session)
    out: list[ArchiveRow] = []
    for k in ([kind] if kind else list(KINDS)):
        model, entity, label = KINDS[k]
        cond = (model.status == DECOMMISSIONED) if k == "tanks" else model.is_active.is_(False)
        objs = (await session.scalars(select(model).where(cond).order_by(model.id))).all()
        when = await _archived_at(session, entity, [o.id for o in objs])
        products = {}
        if k in ("loss_norms", "tanks"):
            products = {p.id: p.name for p in (await session.scalars(select(Product))).all()}
        for o in objs:
            if k == "depots":
                name, details, depot = o.name, o.code or "", None
            elif k == "products":
                name, details, depot = o.name, o.code_1c or "", depots.get(o.depot_id, "umumiy")
            elif k == "counterparties":
                kind_text = COUNTERPARTY_KIND_TEXT.get(o.kind, o.kind)
                name, details, depot = o.name, " · ".join(x for x in (kind_text, o.inn) if x), None
            elif k == "tanks":
                name = o.code
                details = " · ".join(x for x in (o.kind, products.get(o.product_id)) if x)
                depot = depots.get(o.depot_id)
            elif k == "lookups":
                name, details, depot = o.value, LOOKUP_KIND_TEXT.get(o.kind, o.kind), None
            elif k == "loss_norms":
                name = products.get(o.product_id, str(o.product_id))
                details, depot = f"{o.percent}%", depots.get(o.depot_id)
            else:
                name, details, depot = o.full_name, o.login, depots.get(o.depot_id)
            out.append(ArchiveRow(kind=k, kind_label=label, id=o.id, name=name,
                                  details=details, depot=depot, changed_at=when.get(o.id)))
    return out


@router.post("/{kind}/{item_id}/restore", response_model=ArchiveRow)
async def restore(kind: str, item_id: int,
                  session: AsyncSession = Depends(get_session),
                  admin: CurrentUser = Depends(require_admin)):
    """Arxivdagi yozuvni o'sha id bilan qayta faollashtiradi (faqat administrator)."""
    if kind not in KINDS:
        raise HTTPException(422, f"Noma'lum tur: {kind}. Mumkin: {', '.join(KINDS)}")
    model, entity, label = KINDS[kind]
    async with session.begin():
        obj = await session.scalar(select(model).where(model.id == item_id).with_for_update())
        if obj is None:
            raise HTTPException(404, f"{label}: {item_id} raqamli yozuv topilmadi")
        if not is_archived(kind, obj):
            raise HTTPException(409, f"{label} arxivda emas — tiklash kerak emas")
        await restore_conflict(session, kind, obj)
        if kind == "tanks":
            changes = {"status": {"old": obj.status, "new": "active"}}
            obj.status = "active"
        else:
            changes = {"is_active": {"old": False, "new": True}}
            obj.is_active = True
        session.add(AuditLog(user_id=admin.id, entity=entity, entity_id=obj.id,
                             action="restored", changes=changes))
        name = getattr(obj, "name", None) or getattr(obj, "code", None) \
            or getattr(obj, "value", None) or getattr(obj, "full_name", None) or str(obj.id)
    return ArchiveRow(kind=kind, kind_label=label, id=item_id, name=str(name))
