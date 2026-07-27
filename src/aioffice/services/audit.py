"""Журнал аудита: кто/что/над чем/когда (FR-10, FR-12)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from aioffice.models import AuditLog


def record(
    session: Session,
    business_id: int,
    actor: str,
    action: str,
    entity: str,
    entity_id: int,
    payload: dict | None = None,
) -> None:
    session.add(
        AuditLog(
            business_id=business_id,
            actor=actor,
            action=action,
            entity=entity,
            entity_id=entity_id,
            payload=payload or {},
        )
    )
