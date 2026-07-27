"""Сигнальная шина. FR-7: сигнал — факт без вывода."""

from __future__ import annotations

from sqlalchemy.orm import Session

from aioffice.models import Signal, SignalUrgency

#: Ключи, которым не место в факте: выводы — монополия консалтинга.
FORBIDDEN_FACT_KEYS = {"conclusion", "verdict", "recommendation", "advice"}


class ConclusionInSignalError(ValueError):
    """Роль попыталась положить вывод в сигнал."""


def emit(
    session: Session,
    business_id: int,
    source_role: str,
    type_: str,
    fact: dict,
    urgency: SignalUrgency = SignalUrgency.info,
) -> Signal:
    bad = FORBIDDEN_FACT_KEYS & set(fact)
    if bad:
        raise ConclusionInSignalError(
            f"Сигнал содержит вывод ({', '.join(sorted(bad))}) — выводы делает консалтинг"
        )
    signal = Signal(
        business_id=business_id,
        source_role=source_role,
        type=type_,
        fact=fact,
        urgency=urgency,
    )
    session.add(signal)
    session.flush()
    return signal
