"""Reservation state shared between agent and AG-UI client."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ReservationState(BaseModel):
    car_class: str | None = Field(default=None, description="compact / suv / ev / kei")
    car_id: str | None = Field(default=None, description="Concrete car id once chosen")
    pickup_store: str | None = Field(default=None, description="Store id, e.g. CTS")
    dropoff_store: str | None = Field(default=None, description="Store id, e.g. HKD")
    pickup_date: str | None = Field(default=None, description="ISO8601 date, e.g. 2026-05-20")
    dropoff_date: str | None = Field(default=None, description="ISO8601 date")
    options: list[str] = Field(default_factory=list)
    estimated_total_jpy: int | None = None
    status: str = Field(default="draft", description="draft / confirmed / paid")
