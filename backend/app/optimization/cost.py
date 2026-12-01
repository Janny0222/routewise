"""Estimated running cost of one route (MVP formulas, architecture doc §D).

fuel = km ÷ km/L; cost = fuel × price/L + km × maintenance/km + hours × driver/h,
where hours = drive + service time. Always shown as an estimate.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class RouteCost:
    fuel_ml: int
    cost_centavos: int


def _round(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def route_cost(
    distance_m: int,
    drive_s: int,
    service_s: int,
    km_per_liter: Decimal,
    fuel_price_per_l: Decimal,
    maint_cost_per_km: Decimal,
    driver_hourly_cost: Decimal,
) -> RouteCost:
    km = Decimal(distance_m) / 1000
    liters = km / km_per_liter
    hours = Decimal(drive_s + service_s) / 3600
    pesos = liters * fuel_price_per_l + km * maint_cost_per_km + hours * driver_hourly_cost
    return RouteCost(fuel_ml=_round(liters * 1000), cost_centavos=_round(pesos * 100))
