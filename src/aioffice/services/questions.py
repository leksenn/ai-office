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
) -> Question:
    """Положить вопрос в очередь (pending). Активацию решает activate_next."""
    question = Question(
        business_id=business_id, author_role=author_role, text=text, priority=priority
    )
    session.add(question)
    session.flush()
    return question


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
