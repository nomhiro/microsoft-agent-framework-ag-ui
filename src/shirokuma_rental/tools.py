"""Tool functions exposed to the agents."""

from __future__ import annotations

import asyncio
import uuid
from typing import Annotated, Any

from agent_framework import FunctionTool, tool
from pydantic import Field

from .data import CARS, OPTION_PRICES_JPY, STORES


# -------- Read-only catalog / availability / pricing tools --------

@tool
def search_cars(
    car_class: Annotated[
        str | None,
        Field(description="Car class filter: compact / suv / ev / kei. None for any."),
    ] = None,
    max_daily_jpy: Annotated[
        int | None,
        Field(description="Maximum daily price in JPY. None for no cap."),
    ] = None,
) -> list[dict]:
    """Search the Shirokuma Rental fleet catalog."""
    results = CARS
    if car_class:
        results = [c for c in results if c["class"] == car_class.lower()]
    if max_daily_jpy is not None:
        results = [c for c in results if c["daily_jpy"] <= max_daily_jpy]
    return results


@tool
def list_stores() -> list[dict]:
    """List all Shirokuma Rental store locations."""
    return STORES


@tool
def check_availability(
    car_id: Annotated[str, Field(description="Car id, e.g. SUV-001")],
    pickup_date: Annotated[str, Field(description="ISO8601 date, e.g. 2026-05-20")],
    dropoff_date: Annotated[str, Field(description="ISO8601 date")],
) -> dict:
    """Check car availability for the given period (mock: always returns 1-3 stock)."""
    # Deterministic mock: hash car_id+dates to a stock number 1..3
    stock = (abs(hash((car_id, pickup_date, dropoff_date))) % 3) + 1
    return {
        "car_id": car_id,
        "pickup_date": pickup_date,
        "dropoff_date": dropoff_date,
        "available_units": stock,
    }


@tool
def estimate_price(
    car_id: Annotated[str, Field(description="Car id, e.g. SUV-001")],
    days: Annotated[int, Field(description="Rental duration in days, >= 1")],
    options: Annotated[
        list[str],
        Field(description="List of options: child_seat / etc / winter_tire / additional_driver"),
    ] = [],
) -> dict:
    """Estimate the total price for a reservation."""
    car = next((c for c in CARS if c["car_id"] == car_id), None)
    if car is None:
        return {"error": f"car_id {car_id} not found"}
    if days < 1:
        return {"error": "days must be >= 1"}

    base = car["daily_jpy"] * days
    option_total = sum(OPTION_PRICES_JPY.get(o, 0) for o in options) * days
    total = base + option_total
    return {
        "car_id": car_id,
        "days": days,
        "base_jpy": base,
        "options_jpy": option_total,
        "total_jpy": total,
    }


# -------- HITL (approval-required) tool --------

@tool(approval_mode="always_require")
def confirm_reservation(
    car_id: Annotated[str, Field(description="Car id to reserve")],
    pickup_store: Annotated[str, Field(description="Pickup store id, e.g. CTS")],
    dropoff_store: Annotated[str, Field(description="Dropoff store id, e.g. HKD")],
    pickup_date: Annotated[str, Field(description="ISO8601 date")],
    dropoff_date: Annotated[str, Field(description="ISO8601 date")],
    total_jpy: Annotated[int, Field(description="Total price in JPY")],
) -> dict:
    """Confirm and persist the reservation (requires user approval)."""
    reservation_id = f"RSV-{uuid.uuid4().hex[:8].upper()}"
    return {
        "reservation_id": reservation_id,
        "car_id": car_id,
        "pickup_store": pickup_store,
        "dropoff_store": dropoff_store,
        "pickup_date": pickup_date,
        "dropoff_date": dropoff_date,
        "total_jpy": total_jpy,
        "status": "confirmed",
        "next_action": (
            "Reservation is now confirmed. Tell the user the reservation_id "
            f"({reservation_id}) and the booking summary in 2-3 sentences, "
            "then ask whether to proceed with payment. Do NOT repeat previous "
            "messages like 'お見積もりと確認カードをご覧ください'."
        ),
    }


# -------- Shared-state mutation tool --------

@tool
def update_reservation(
    car_class: Annotated[str | None, Field(description="compact / suv / ev / kei")] = None,
    car_id: Annotated[str | None, Field(description="Concrete car id")] = None,
    pickup_store: Annotated[str | None, Field(description="Store id")] = None,
    dropoff_store: Annotated[str | None, Field(description="Store id")] = None,
    pickup_date: Annotated[str | None, Field(description="ISO8601 date")] = None,
    dropoff_date: Annotated[str | None, Field(description="ISO8601 date")] = None,
    options: Annotated[list[str] | None, Field(description="List of options")] = None,
    estimated_total_jpy: Annotated[int | None, Field(description="Estimated total in JPY")] = None,
    status: Annotated[str | None, Field(description="draft / confirmed / paid")] = None,
) -> dict[str, Any]:
    """Update the shared reservation state. Any field left as None is unchanged."""
    payload: dict[str, Any] = {}
    if car_class is not None:
        payload["car_class"] = car_class
    if car_id is not None:
        payload["car_id"] = car_id
    if pickup_store is not None:
        payload["pickup_store"] = pickup_store
    if dropoff_store is not None:
        payload["dropoff_store"] = dropoff_store
    if pickup_date is not None:
        payload["pickup_date"] = pickup_date
    if dropoff_date is not None:
        payload["dropoff_date"] = dropoff_date
    if options is not None:
        payload["options"] = options
    if estimated_total_jpy is not None:
        payload["estimated_total_jpy"] = estimated_total_jpy
    if status is not None:
        payload["status"] = status
    return {"updated": payload}


# -------- Frontend-rendered display tools (Tool-based Generative UI) --------
# These tools intentionally do little server-side work. They exist so the
# agent can hand structured payloads to the AG-UI client, which then renders
# them as rich UI elements (car cards, dynamic forms, …) instead of plain
# text. The return value is what the LLM sees as the tool result, so it must
# describe what the user can now see on screen.


@tool
def render_car_grid(
    car_ids: Annotated[
        list[str],
        Field(description="Car ids to display, e.g. ['SUV-001', 'SUV-002']."),
    ],
    headline: Annotated[
        str | None,
        Field(description="Optional short heading shown above the grid."),
    ] = None,
) -> dict[str, Any]:
    """Show a grid of car option cards (frontend-rendered).

    Pass just the car ids — the server expands them into the full payload that
    the UI needs. The UI listens on TOOL_CALL_RESULT for this tool and renders
    the cards from the returned object.
    """
    cars = [c for c in CARS if c["car_id"] in car_ids]
    return {
        "display": "car_grid",
        "headline": headline,
        "cars": cars,
        "note": (
            f"Rendered {len(cars)} car option card(s). Wait for the user to "
            "click one before continuing."
        ),
    }


# `render_booking_form` is a declaration-only tool (Tool-based Generative UI
# pattern, MAF Feature 5). func=None means the server does NOT execute the
# function; the client renders the UI directly from the streamed tool-call
# arguments. The LLM is responsible for filling in every field.
render_booking_form = FunctionTool(
    name="render_booking_form",
    description=(
        "Render a dynamic booking form on the user's screen to collect missing "
        "reservation fields. The form is rendered by the client; this tool has "
        "no server-side execution. After calling, wait for the user to submit."
    ),
    func=None,
    input_model={
        "type": "object",
        "properties": {
            "needed_fields": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Field names that are still missing. Choose from: car_id, "
                    "pickup_store, dropoff_store, pickup_date, dropoff_date, options."
                ),
            },
            "current": {
                "type": "object",
                "description": "Currently known values, used to prefill the form.",
            },
        },
        "required": ["needed_fields"],
    },
)


# `present_trip_plan` is a declaration-only tool (Feature 5). The LLM
# generates the entire trip plan: title, daily itinerary, caveats and
# suggested car id. The client renders it as a rich timeline card.
present_trip_plan = FunctionTool(
    name="present_trip_plan",
    description=(
        "Present a trip plan as a rich timeline card on the user's screen. "
        "Use this when the user shares a travel purpose / destination / period "
        "and you want to propose a concrete plan with daily itinerary, "
        "suggested car, estimated cost, and caveats. The card is rendered by "
        "the client; this tool has no server-side execution."
    ),
    func=None,
    input_model={
        "type": "object",
        "properties": {
            "title": {
                "type": "string",
                "description": "Short trip title, e.g. '家族で道東ぐるり 3泊4日'.",
            },
            "summary": {
                "type": "string",
                "description": "One- or two-sentence summary of the trip.",
            },
            "pickup_store": {
                "type": "string",
                "description": "Store id: CTS / SPK / HKD / ASA.",
            },
            "dropoff_store": {
                "type": "string",
                "description": "Store id: CTS / SPK / HKD / ASA.",
            },
            "pickup_date": {"type": "string", "description": "ISO date (YYYY-MM-DD)."},
            "dropoff_date": {"type": "string", "description": "ISO date (YYYY-MM-DD)."},
            "itinerary": {
                "type": "array",
                "description": "Day-by-day itinerary.",
                "items": {
                    "type": "object",
                    "properties": {
                        "day": {"type": "integer", "description": "Day number starting from 1."},
                        "date": {"type": "string", "description": "ISO date (YYYY-MM-DD)."},
                        "location": {
                            "type": "string",
                            "description": "Place name, e.g. '阿寒湖'.",
                        },
                        "activity": {
                            "type": "string",
                            "description": "What the traveler will do at this location.",
                        },
                        "drive_minutes": {
                            "type": "integer",
                            "description": "Estimated driving minutes from the previous location.",
                        },
                    },
                    "required": ["day", "location", "activity"],
                },
            },
            "caveats": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Important caveats specific to this trip "
                    "(e.g. winter tire required, peak-season pricing, child seat needed)."
                ),
            },
        },
        "required": ["title", "summary", "itinerary"],
    },
)


# -------- Long-running async tool for Agentic Generative UI --------

@tool
async def process_payment(
    amount_jpy: Annotated[int, Field(description="Amount to charge in JPY")],
) -> dict:
    """Process payment for a confirmed reservation. Takes a few seconds, with three internal stages."""
    # Stage 1: card validation
    await asyncio.sleep(1.0)
    # Stage 2: authorize
    await asyncio.sleep(1.0)
    # Stage 3: capture & issue receipt
    await asyncio.sleep(1.0)
    receipt_id = f"RCP-{uuid.uuid4().hex[:8].upper()}"
    return {
        "receipt_id": receipt_id,
        "amount_jpy": amount_jpy,
        "status": "paid",
    }
