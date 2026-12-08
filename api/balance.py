"""Rezervuar qoldig'i — kg va litrda. Butun tizim uchun bitta hisob.

Qoida (CLAUDE.md, "Rezervuar qoldig'i"):

    qoldiq = oxirgi qo'lda o'lchov + o'lchovdan keyingi kirimlar − chiqimlar

Avval faqat kg hisoblanardi, litr esa kg ni o'lchovdagi zichlikka bo'lib
topilardi. O'lchov kiritilmagan rezervuarda zichlik yo'q edi, shuning uchun
litr bo'sh chiqardi: Boshqaruv panelida rezervuar mahsulot bilan to'la
bo'lsa ham 0% ko'rinardi.

Endi litr ham kg kabi harakatlar jurnalidan yig'iladi: har bir harakatning
hajmi movement_ledger.volume_l da ishorasi bilan saqlanadi. Zichlik bilan
taxmin qilish kerak emas.

Bu funksiyani ishlatadiganlar:
  * Spravochnik va Boshqaruv paneli (refs.tank_row_out);
  * provodkadagi manfiy qoldiq va sig'im tekshiruvi (main.write_ledger).
"""
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import MovementLedger, Tank

ZERO = Decimal("0")
LITRES = Decimal("0.001")


@dataclass(frozen=True)
class TankBalance:
    kg: Decimal
    #: Sof hajm, litr. None — hajmni aniqlab bo'lmaydi (o'lchovda faqat kg
    #: kiritilgan va zichlik noma'lum). Bunday holat amalda juda kam.
    litres: Decimal | None

    @property
    def density(self) -> Decimal | None:
        """O'rtacha zichlik, kg/l: hajm ma'lum va noldan katta bo'lsa."""
        if self.litres is None or self.litres <= 0:
            return None
        return (self.kg / self.litres).quantize(Decimal("0.0001"))


async def tank_balance(session: AsyncSession, tank: Tank) -> TankBalance:
    """Rezervuarning joriy qoldig'i: kg va litr."""
    sums = select(
        func.coalesce(func.sum(MovementLedger.mass_kg), 0),
        func.coalesce(func.sum(MovementLedger.volume_l), 0),
    ).where(MovementLedger.tank_id == tank.id)

    if tank.measured_at is not None and tank.measured_net_kg is not None:
        # Oxirgi o'lchov + undan keyingi harakatlar
        kg_after, l_after = (await session.execute(
            sums.where(MovementLedger.posted_at > tank.measured_at))).one()
        base_l = tank.measured_net_l
        if base_l is None and tank.measured_density:
            base_l = (tank.measured_net_kg / tank.measured_density).quantize(LITRES)
        litres = None if base_l is None else base_l + Decimal(l_after)
        return TankBalance(kg=tank.measured_net_kg + Decimal(kg_after), litres=litres)

    # O'lchov hali kiritilmagan: barcha harakatlar yig'indisi.
    # kg uchun avvalgidek oxirgi yozuvdagi qoldiq olinadi — u yig'indiga teng,
    # lekin eski ma'lumotlar bilan to'liq mos bo'lishi uchun o'zgartirilmadi.
    last_kg = await session.scalar(
        select(MovementLedger.balance_after_kg)
        .where(MovementLedger.tank_id == tank.id)
        .order_by(MovementLedger.id.desc()).limit(1))
    _, total_l = (await session.execute(sums)).one()
    return TankBalance(kg=last_kg if last_kg is not None else ZERO,
                       litres=Decimal(total_l))


def capacity_error(tank: Tank, current: TankBalance, add_l: Decimal,
                   fallback_density: Decimal | None = None) -> str | None:
    """Kirimdan keyin rezervuar sig'imidan oshib ketadimi.

    Taqqoslash LITRDA: sig'im hajmiy kattalik. Joriy hajm noma'lum bo'lsa
    (juda kam holat), u kirimning zichligi bilan baholanadi.
    Qaytaradi: xato matni yoki None (sig'adi).
    """
    if not tank.capacity_l or add_l is None or add_l <= 0:
        return None
    current_l = current.litres
    if current_l is None:
        if not fallback_density:
            return None   # hajmni baholab bo'lmaydi — tekshiruv o'tkazib yuboriladi
        current_l = (current.kg / fallback_density).quantize(LITRES)
    total_l = current_l + add_l
    if total_l <= tank.capacity_l:
        return None
    free_l = max(tank.capacity_l - current_l, ZERO)
    return (f"{tank.code} rezervuariga sig'maydi: hozir {current_l.quantize(LITRES)} l, "
            f"kirim {add_l.quantize(LITRES)} l, jami {total_l.quantize(LITRES)} l — "
            f"sig'im {tank.capacity_l} l. Bo'sh joy: {free_l.quantize(LITRES)} l")
