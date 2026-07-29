"""Очередь вопросов владельцу. FR-8: один активный вопрос на бизнес."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aioffice.models import Business, Question, QuestionStatus


class QuestionAlreadyActiveError(ValueError):
    """У бизнеса уже есть активный вопрос: прикладной проверкой или ограничением СУБД."""


#: Ограничение из models.Question, за которым стоит «активный вопрос уже есть».
#: Единственное нарушение целостности, которое очередь вправе переводить в домен.
ACTIVE_QUESTION_CONSTRAINT = "uq_question_one_active_per_business"
#: Колонка того же индекса: SQLite имени не сообщает, только её (проверено —
#: «UNIQUE constraint failed: question.business_id», без слова про индекс).
ACTIVE_QUESTION_CONSTRAINT_COLUMN = "question.business_id"


def _is_second_active_question(exc: IntegrityError) -> bool:
    """Это именно второй активный вопрос, а не любое нарушение целостности.

    Широкий `except IntegrityError` выдавал бы за «активный уже есть» и обрыв FK,
    и любую будущую уникальность — то есть врал бы о причине и прятал настоящую
    поломку. PostgreSQL называет ограничение в диагностике драйвера, SQLite —
    только колонку, поэтому спрашиваем сначала имя, потом колонку (симметрично
    `purchaser._is_double_restock` и `deals._is_duplicate_product_name`).

    Колоночный список сверяется ЦЕЛИКОМ, а не по вхождению подстроки: составное
    уникальное ограничение по `(business_id, ...)`, появись оно на этой таблице
    завтра, дало бы сообщение «...: question.business_id, question.entity» —
    вхождение нашлось бы, и чужое нарушение выдало бы себя за наше. Оговорка
    «другого такого ограничения в схеме нет» держалась бы честным словом.
    """
    orig = exc.orig
    name = getattr(getattr(orig, "diag", None), "constraint_name", None)
    if name:
        return bool(name == ACTIVE_QUESTION_CONSTRAINT)
    text = str(orig)
    if ACTIVE_QUESTION_CONSTRAINT in text:
        return True
    return text.endswith(f"UNIQUE constraint failed: {ACTIVE_QUESTION_CONSTRAINT_COLUMN}")


def lock_queue(session: Session, business_id: int) -> None:
    """Взять очередь вопросов бизнеса под блокировку до конца транзакции.

    Точка сериализации очереди — строка самого бизнеса: «один активный на бизнес»
    это свойство бизнеса целиком, а не какой-то одной строки `question`. Блокировать
    вопрос-кандидат бесполезно — две транзакции выберут РАЗНЫХ кандидатов, каждая
    заблокирует своего и обе активируют (тот же класс, что был с остатками:
    `stock.lock_product`).

    Режим — `FOR NO KEY UPDATE`, и это не мелочь. `FOR UPDATE` здесь был бы
    дефектом: PostgreSQL при вставке ЛЮБОЙ строки с внешним ключом на бизнес берёт
    на его строке `FOR KEY SHARE`, а тот конфликтует ровно с `FOR UPDATE`. Очередь
    вопросов заперла бы весь тенант — приход, продажу, сигнал, аудит, — и открыла
    бы дедлок: писатель берёт бизнес последним (неявно, при INSERT), а `activate_next`
    первым, то есть в обратном порядке. `FOR NO KEY UPDATE` взаимно исключает
    только сами `activate_next` (проверено на живой БД: с собой конфликтует,
    вставку дочерней строки пропускает) — а больше нам ничего и не нужно: ключевые
    поля строки бизнеса мы не трогаем.

    Слабый режим снимает пересечение с неявными FK-локами — и только его. С
    ЯВНЫМИ блокировками (`stock.lock_product`, `FOR UPDATE` на сделке) пересечение
    остаётся, поэтому порядок **бизнес → сделка → позиция** несущий: кто берёт и
    очередь, и позицию в одной транзакции, берёт очередь первой. Обратный порядок
    даёт настоящий дедлок, воспроизведено: «сделка, потом очередь» против «очередь,
    потом сделка» → `deadlock detected`. Сегодня ни один путь в `src/` не берёт обе
    (у `activate_next` вообще нет прод-вызова), но первая же естественная композиция
    «создать сделку, затем показать следующий вопрос» его материализует —
    см. адресный долг в `REVIEW-iter3.md`.

    На SQLite это no-op (запись сериализована на уровне файла), на PostgreSQL —
    настоящая блокировка; доказывается pg-тестами, а не рассуждением: один проверяет,
    что заслон есть, другой — что он не запирает лишнего.
    """
    locked = session.scalars(
        select(Business.id)
        .where(Business.id == business_id)
        .with_for_update(key_share=True)  # FOR NO KEY UPDATE
    ).first()
    if locked is None:
        raise ValueError(f"Бизнес {business_id} не найден")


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
    """Активировать самый приоритетный pending, если активных нет. FR-8.

    Очередь берётся под блокировку до чтения (`lock_queue`): «прочитал — записал»
    без неё это две транзакции, каждая из которых видит «активных нет», выбирает
    СВОЕГО кандидата и активирует его. Инвариант FR-8 держался бы тогда только
    кодом и только при удачном планировщике.

    Вторая страховка живёт в СУБД: `uq_question_one_active_per_business`. Гонку,
    которую прикладная проверка не ловит, ловит ограничение — наружу и в этом
    случае идёт `QuestionAlreadyActiveError`, а не сырое исключение драйвера;
    чужое нарушение целостности уходит наверх как есть. Транзакция после него
    аборчена: откат за вызывающим (симметрично `purchaser.AlreadyRestockedError`).
    """
    lock_queue(session, business_id)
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
    try:
        session.flush()
    except IntegrityError as exc:
        if not _is_second_active_question(exc):
            raise  # чужое нарушение целостности — не наша ошибка и не наша легенда
        raise QuestionAlreadyActiveError(
            f"У бизнеса {business_id} уже есть активный вопрос"
        ) from exc
    return nxt


def answer(session: Session, question: Question) -> None:
    question.status = QuestionStatus.answered
    session.flush()
