"""Mock catalog data for the Shirokuma Rental Car PoC."""

from __future__ import annotations

CARS: list[dict] = [
    {
        "car_id": "CMP-001",
        "class": "compact",
        "model": "シロクマ・コンパクト",
        "daily_jpy": 6800,
        "seats": 5,
        "transmission": "AT",
    },
    {
        "car_id": "CMP-002",
        "class": "compact",
        "model": "シロクマ・ハッチ",
        "daily_jpy": 7200,
        "seats": 5,
        "transmission": "AT",
    },
    {
        "car_id": "SUV-001",
        "class": "suv",
        "model": "シロクマ・アルパイン",
        "daily_jpy": 12800,
        "seats": 5,
        "transmission": "AT",
    },
    {
        "car_id": "SUV-002",
        "class": "suv",
        "model": "シロクマ・ツンドラ",
        "daily_jpy": 14500,
        "seats": 7,
        "transmission": "AT",
    },
    {
        "car_id": "EV-001",
        "class": "ev",
        "model": "シロクマ・アイス EV",
        "daily_jpy": 11800,
        "seats": 5,
        "transmission": "AT",
    },
    {
        "car_id": "KEI-001",
        "class": "kei",
        "model": "シロクマ・ミニ",
        "daily_jpy": 4800,
        "seats": 4,
        "transmission": "AT",
    },
]

STORES: list[dict] = [
    {"store_id": "CTS", "name": "新千歳空港店", "city": "千歳"},
    {"store_id": "SPK", "name": "札幌駅前店", "city": "札幌"},
    {"store_id": "HKD", "name": "函館店", "city": "函館"},
    {"store_id": "ASA", "name": "旭川店", "city": "旭川"},
]

OPTION_PRICES_JPY: dict[str, int] = {
    "child_seat": 500,
    "etc": 300,
    "winter_tire": 1500,
    "additional_driver": 1000,
}
