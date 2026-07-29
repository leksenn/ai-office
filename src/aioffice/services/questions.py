"""Очередь вопросов владельцу. FR-8: один активный вопрос на бизнес."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from aioffice.models import Question, QuestionStatus


def ask(
    session: Session,
    business_id: int,
    author_role: str,
    text: str,
    priority: int = 5,
    *,
    entity: str | None = None,
    entity_id: int | None = None,
) -> Question:
    """Положить вопрос в очередь (pending). Активацию решает activate_next.

    entity/entity_id — привязка к объекту, чтобы вопрос можно было закрыть
    действием владельца, а не только текстовым ответом (см. close_for).
    """
    question = Question(
        business_id=business_id,
        author_role=author_role,
        text=text,
        priority=priority,
        entity=entity,
        entity_id=entity_id,
    )
    session.add(question)
    session.flush()
    return question


def close_for(session: Session, business_id: int, entity: str, entity_id: int) -> int:
    """Закрыть вопросы по объекту: на них ответили действием. Возвращает число закрытых.

    Без этого вопрос вида «оприходовать возврат?» остаётся активным и после
    подтверждения — единственный слот FR-8 занят навсегда.
    """
    open_questions = session.scalars(
        select(Question).where(
            Question.business_id == business_id,
            Question.entity == entity,
            Question.entity_id == entity_id,
            Question.status.in_((QuestionStatus.pending, QuestionStatus.active)),
        )
    ).all()
    for question in open_questions:
        question.status = QuestionStatus.answered
    session.flush()
    return len(open_questions)


def get_active(session: Session, business_id: int) -> Question | None:
    return session.scalars(
        select(Question).where(
            Question.business_id == business_id,
            Question.status == QuestionStatus.active,
        )
    ).first()


def activate_next(session: Session, business_id: int) -> Question | None:
    """Активировать самый приоритетный pending, если активных нет. FR-8."""
    active = get_active(session, business_id)
    if active is not None:
        return active
    nxt = session.scalars(
        select(Question)
        .where(
            Question.business_id == business_id,
            Question.status == QuestionStatus.pending,
        )
        .order_by(Question.priority.asc(), Question.created_at.asc())
    ).first()
    if nxt is None:
        return None
    nxt.status = QuestionStatus.active
    session.flush()
    return nxt


def answer(session: Session, question: Question) -> None:
    question.status = QuestionStatus.answered
    session.flush()
