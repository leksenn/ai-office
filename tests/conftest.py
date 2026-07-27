from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from aioffice.models import Base, Business

# Допущение ТЗ (раздел 4): логика на SQLite in-memory; инварианты СУБД
# перепроверяются на Postgres в CI до итерации 3.


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture()
def session(session_factory) -> Session:
    with session_factory() as s:
        yield s


@pytest.fixture()
def business(session) -> Business:
    b = Business(
        name="Кроссовки от Лёхи",
        btype="goods",
        country="RU",
        currency="RUB",
        owner_name="Лёха",
    )
    session.add(b)
    session.flush()
    return b
