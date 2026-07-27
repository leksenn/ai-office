"""FR-18: инварианты уровня СУБД на реальном PostgreSQL (testcontainers).

Закрытие долга модуля 1 (spec-module1 §4.1): зелёный SQLite не доказывает Postgres.
Без Docker — автоматический skip: локальный прогон владельца не краснеет.
В CI (AIOFFICE_REQUIRE_PG=1) skip отключён: без Docker тесты упадут, а не пропустятся.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from functools import cache
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from aioffice.models import Base, Business, DealLine, Product

ROOT = Path(__file__).resolve().parent.parent


@cache
def _docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        subprocess.run(["docker", "info"], capture_output=True, timeout=20, check=True)
        return True
    except (subprocess.SubprocessError, OSError):
        return False


_REQUIRE_PG = os.environ.get("AIOFFICE_REQUIRE_PG") == "1"

pytestmark = [
    pytest.mark.pg,
    pytest.mark.skipif(
        not _REQUIRE_PG and not _docker_available(),
        reason="Docker недоступен — pg-тесты пропущены (в CI обязательны)",
    ),
]


#: Целевая СУБД — PostgreSQL 16+ (dev-kickoff §1); образ переопределяем локально,
#: если 16 недоступен для pull (проверяемые инварианты одинаковы с 15).
PG_IMAGE = os.environ.get("AIOFFICE_PG_IMAGE", "postgres:16-alpine")


@pytest.fixture(scope="module")
def pg_url():
    try:
        from testcontainers.community.postgres import PostgresContainer
    except ImportError:  # testcontainers < 4.x раскладки community
        from testcontainers.postgres import PostgresContainer

    with PostgresContainer(PG_IMAGE, driver="psycopg") as container:
        yield container.get_connection_url()


@pytest.fixture()
def pg_engine(pg_url):
    engine = sa.create_engine(pg_url)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def pg_session(pg_engine):
    with Session(pg_engine) as session:
        yield session


def _business(session: Session, name: str = "Бизнес") -> Business:
    business = Business(name=name, btype="goods", country="RU", currency="RUB", owner_name="Лёха")
    session.add(business)
    session.flush()
    return business


# ---------- Согласованность миграций и моделей ----------


def _schema_snapshot(engine: sa.Engine) -> dict:
    """Отражённая схема: колонки/типы/nullable, PK, UQ, FK, индексы."""
    inspector = sa.inspect(engine)
    snapshot: dict = {}
    for table in inspector.get_table_names():
        if table == "alembic_version":
            continue
        snapshot[table] = {
            "columns": {
                c["name"]: (str(c["type"]), bool(c["nullable"]))
                for c in inspector.get_columns(table)
            },
            "pk": tuple(inspector.get_pk_constraint(table)["constrained_columns"]),
            "uq": sorted(
                tuple(sorted(u["column_names"])) for u in inspector.get_unique_constraints(table)
            ),
            "fk": sorted(
                (
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    tuple(fk["referred_columns"]),
                )
                for fk in inspector.get_foreign_keys(table)
            ),
            "ix": sorted(
                (tuple(i["column_names"]), bool(i["unique"])) for i in inspector.get_indexes(table)
            ),
        }
    return snapshot


def test_fr18_alembic_upgrade_head_matches_create_all_schema(pg_url):
    """alembic upgrade head == Base.metadata.create_all — иначе разъехались молча."""
    from alembic.config import Config

    from alembic import command

    engine = sa.create_engine(pg_url)
    try:
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        config.set_main_option("sqlalchemy.url", pg_url)

        command.upgrade(config, "head")
        migrated = _schema_snapshot(engine)
        command.downgrade(config, "base")  # заодно доказывает обратимость ревизии
        with engine.begin() as conn:
            conn.execute(sa.text("DROP TABLE IF EXISTS alembic_version"))

        Base.metadata.create_all(engine)
        created = _schema_snapshot(engine)
        Base.metadata.drop_all(engine)

        assert migrated == created, "Миграции и модели дают разные схемы"
        assert set(created) == {
            "business",
            "product",
            "deal",
            "deal_line",
            "stock_movement",
            "signal",
            "question",
            "audit_log",
        }
    finally:
        engine.dispose()


# ---------- Инварианты, которым SQLite не судья ----------


def test_fr18_unique_product_name_per_business_on_postgres(pg_session):
    business = _business(pg_session)
    pg_session.add(Product(business_id=business.id, name="Кеды"))
    pg_session.flush()
    pg_session.add(Product(business_id=business.id, name="Кеды"))
    with pytest.raises(sa.exc.IntegrityError):
        pg_session.flush()


def test_fr18_currency_not_null_on_postgres(pg_session):
    business = _business(pg_session)
    pg_session.add(
        DealLine(
            business_id=business.id,
            deal_id=1,
            product_id=1,
            qty=1,
            unit_price_minor=100,
            currency=None,  # type: ignore[arg-type]
        )
    )
    with pytest.raises(sa.exc.IntegrityError):
        pg_session.flush()


def test_fr9_business_isolation_on_postgres(pg_session):
    a = _business(pg_session, "A")
    b = _business(pg_session, "B")
    pg_session.add(Product(business_id=a.id, name="Кеды"))
    pg_session.add(Product(business_id=b.id, name="Кеды"))
    pg_session.flush()  # одинаковые имена у разных бизнесов — разные позиции
