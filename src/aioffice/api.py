"""Минимальный API модуля 1. Auth — вне скоупа (ТЗ, раздел 1): business_id в запросе.

ВНИМАНИЕ: до модуля аутентификации API непригоден для публичного развёртывания.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from aioffice.models import Business
from aioffice.services import deals


class BusinessIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    btype: str = Field(pattern="^(goods|services|mixed)$")
    country: str = Field(min_length=2, max_length=2)
    currency: str = Field(min_length=3, max_length=3)
    language: str = "ru"
    address_form: str = Field(default="ty", pattern="^(ty|vy|en)$")
    owner_name: str = Field(min_length=1, max_length=100)


class DealIn(BaseModel):
    business_id: int
    product_name: str = Field(min_length=1, max_length=300)
    qty: int = Field(gt=0)
    unit_price_minor: int = Field(ge=0)
    cost_price_minor: int | None = Field(default=None, ge=0)
    initial_stock: int | None = Field(default=None, ge=0)


class DealOut(BaseModel):
    deal_id: int
    product_id: int
    margin_minor: int | None
    stock_after: int | None
    blind_spots: list[str]
    critical: list[str]


def create_app(session_factory: sessionmaker) -> FastAPI:
    app = FastAPI(title="AI Office", version="0.1.0")

    def get_session():
        session: Session = session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    # Depends один раз здесь, не в дефолтах аргументов (B008); get_session — локальное
    # замыкание, поэтому Annotated со строковыми аннотациями (PEP 563) непригоден.
    session_dep = Depends(get_session)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/businesses", status_code=201)
    def create_business(payload: BusinessIn, session: Session = session_dep) -> dict:
        business = Business(**payload.model_dump())
        session.add(business)
        session.flush()
        return {"business_id": business.id}

    @app.post("/deals", status_code=201, response_model=DealOut)
    def create_deal(payload: DealIn, session: Session = session_dep) -> DealOut:
        business = session.get(Business, payload.business_id)
        if business is None:
            raise HTTPException(status_code=404, detail="Бизнес не найден")
        try:
            result = deals.create_deal_with_product(
                session,
                business,
                product_name=payload.product_name,
                qty=payload.qty,
                unit_price_minor=payload.unit_price_minor,
                cost_price_minor=payload.cost_price_minor,
                initial_stock=payload.initial_stock,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return DealOut(
            deal_id=result.deal.id,
            product_id=result.product.id,
            margin_minor=result.margin_minor,
            stock_after=result.stock_after,
            blind_spots=result.blind_spots,
            critical=result.critical,
        )

    return app
