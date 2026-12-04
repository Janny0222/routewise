"""MetroSwift Logistics — the demo company, as data.

Everything is fixed here so building the template needs no geocoding: addresses are
real Metro Manila streets with coordinates placed on them, all within ~25 km of the
Pasig depot. House numbers and customers are invented; MetroSwift is a sample company.
Bump DEMO_SEED_VERSION whenever anything below changes, so the template is rebuilt.
"""

import random
from dataclasses import dataclass
from datetime import time
from decimal import Decimal

from app.domain import FailureReason, FuelType, VehicleType

DEMO_SEED_VERSION = 1

COMPANY_NAME = "MetroSwift Logistics (Demo)"
TIMEZONE = "Asia/Manila"
CURRENCY = "PHP"
SOLVER_TIME_LIMIT_S = 5


@dataclass(frozen=True)
class Place:
    customer: str
    address: str
    lat: float
    lng: float


@dataclass(frozen=True)
class SeedVehicle:
    name: str
    code: str
    plate: str
    type: VehicleType
    capacity_kg: Decimal
    km_per_liter: Decimal
    fuel: FuelType


@dataclass(frozen=True)
class SeedDelivery:
    reference: str
    place: Place
    weight_kg: Decimal
    #: Local delivery window on the delivery's day, if any.
    window: tuple[time, time] | None
    service_minutes: int


@dataclass(frozen=True)
class Outcome:
    delivered: bool
    reason: FailureReason | None


@dataclass(frozen=True)
class HistoryDay:
    day_offset: int  # −7 … −1
    vehicle_codes: tuple[str, ...]
    deliveries: tuple[SeedDelivery, ...]
    outcomes: tuple[Outcome, ...]  # same order as deliveries


DEPOT = Place("MetroSwift Pasig", "Ortigas Ave Ext, Rosario, Pasig", 14.5794, 121.0819)
DEPOT_HOURS = (time(6, 0), time(20, 0))

VEHICLES: tuple[SeedVehicle, ...] = (
    SeedVehicle(
        "Van 1", "VAN1", "NBC 1024", VehicleType.VAN, Decimal("800"), Decimal("9"), FuelType.DIESEL
    ),
    SeedVehicle(
        "Van 2", "VAN2", "NBC 2048", VehicleType.VAN, Decimal("800"), Decimal("9"), FuelType.DIESEL
    ),
    SeedVehicle(
        "Truck 1",
        "TRK1",
        "NDA 4096",
        VehicleType.TRUCK,
        Decimal("2000"),
        Decimal("6"),
        FuelType.DIESEL,
    ),
    SeedVehicle(
        "Moto 1",
        "MOT1",
        "123 ABC",
        VehicleType.MOTORCYCLE,
        Decimal("60"),
        Decimal("35"),
        FuelType.GASOLINE,
    ),
    SeedVehicle(
        "Moto 2",
        "MOT2",
        "456 DEF",
        VehicleType.MOTORCYCLE,
        Decimal("60"),
        Decimal("35"),
        FuelType.GASOLINE,
    ),
)

#: The first driver is the one the visitor can "switch to" (a guest account is linked
#: to it in each sandbox).
DRIVERS: tuple[str, ...] = (
    "Ina Reyes",
    "Paolo Santos",
    "Liza Mercado",
    "Jun Villanueva",
    "Carlo Ramos",
)
SHIFT = (time(7, 0), time(19, 0))

PLACES: tuple[Place, ...] = (
    Place("Ayala Corner Café", "118 Ayala Ave, Makati", 14.5547, 121.0244),
    Place("Salcedo Books", "35 Tordesillas St, Salcedo Village, Makati", 14.5600, 121.0222),
    Place("Legazpi Pharmacy", "112 Legazpi St, Legazpi Village, Makati", 14.5550, 121.0170),
    Place("Poblacion Bike Shop", "5600 Kalayaan Ave, Poblacion, Makati", 14.5650, 121.0300),
    Place("High Street Bakery", "9th Ave cor 29th St, BGC, Taguig", 14.5509, 121.0509),
    Place("Uptown Florist", "36th St cor 9th Ave, BGC, Taguig", 14.5566, 121.0546),
    Place("McKinley Hardware", "Upper McKinley Rd, Taguig", 14.5341, 121.0510),
    Place("Emerald Office Supply", "Emerald Ave, Ortigas Center, Pasig", 14.5869, 121.0614),
    Place("ADB Avenue Deli", "ADB Ave, Ortigas Center, Pasig", 14.5880, 121.0590),
    Place("Kapitolyo Kitchen", "East Capitol Dr, Kapitolyo, Pasig", 14.5714, 121.0597),
    Place("Caruncho Market Stall 12", "Caruncho Ave, Malinao, Pasig", 14.5605, 121.0770),
    Place("Ugong Auto Parts", "E. Rodriguez Jr Ave, Ugong, Pasig", 14.5820, 121.0700),
    Place("Shaw Mobile Repair", "Shaw Blvd, Wack-Wack, Mandaluyong", 14.5810, 121.0450),
    Place("Boni Pet Supplies", "Boni Ave, Mandaluyong", 14.5740, 121.0340),
    Place("Greenhills Gadget Hub", "Ortigas Ave, Greenhills, San Juan", 14.6010, 121.0480),
    Place("Pinaglabanan Print Shop", "N. Domingo St, San Juan", 14.6040, 121.0330),
    Place("Timog Grill", "Timog Ave, South Triangle, Quezon City", 14.6340, 121.0350),
    Place("Morato Music", "Tomas Morato Ave, Quezon City", 14.6310, 121.0330),
    Place("Katipunan Copy Center", "Katipunan Ave, Loyola Heights, Quezon City", 14.6390, 121.0750),
    Place("Cubao Electronics", "Aurora Blvd, Cubao, Quezon City", 14.6190, 121.0530),
    Place("E. Rod Clinic Supplies", "E. Rodriguez Sr Ave, Quezon City", 14.6150, 121.0220),
    Place("Diliman Campus Store", "C.P. Garcia Ave, Diliman, Quezon City", 14.6540, 121.0640),
    Place("Kamuning Laundry", "Kamuning Rd, Quezon City", 14.6290, 121.0390),
    Place("West Ave Tiles", "West Ave, Quezon City", 14.6440, 121.0270),
    Place("Shoe Ave Workshop", "Shoe Ave, Marikina", 14.6340, 121.0990),
    Place("Concepcion Sari-Sari", "Bayan-Bayanan Ave, Concepcion, Marikina", 14.6510, 121.1050),
    Place("Malate Coffee Roasters", "Remedios St, Malate, Manila", 14.5710, 120.9890),
    Place("Taft Uniform Shop", "Taft Ave, Ermita, Manila", 14.5830, 120.9840),
    Place("España Bookstore", "España Blvd, Sampaloc, Manila", 14.6090, 120.9900),
    Place("Ongpin Tea House", "Ongpin St, Binondo, Manila", 14.6000, 120.9740),
    Place("Paco Party Supplies", "Pedro Gil St, Paco, Manila", 14.5800, 121.0000),
    Place("Sta. Mesa Water Station", "V. Mapa St, Sta. Mesa, Manila", 14.6000, 121.0130),
    Place("Libertad Fish Supply", "Libertad St, Pasay", 14.5470, 120.9990),
    Place("Bay Area Kiosk", "Seaside Blvd, Pasay", 14.5350, 120.9820),
    Place("Pateros Balut Co.", "M. Almeda St, Pateros", 14.5450, 121.0680),
    Place("BF Homes Grocery", "Aguirre Ave, BF Homes, Parañaque", 14.4500, 121.0230),
    Place("Rosario Hardware", "Ortigas Ave Ext, Rosario, Pasig", 14.5880, 121.0890),
    Place("Bagong Ilog Bakery", "Pasig Blvd, Bagong Ilog, Pasig", 14.5650, 121.0680),
    Place("Valle Verde Florist", "Valle Verde, Ugong, Pasig", 14.5900, 121.0720),
    Place("Rockwell Gift Shop", "Estrella St, Rockwell, Makati", 14.5640, 121.0370),
)

FAILURE_REASONS = (
    FailureReason.CUSTOMER_ABSENT,
    FailureReason.ADDRESS_ISSUE,
    FailureReason.REFUSED,
)

# Deterministic sample data, not security: the same seed version builds the same week.
_rng = random.Random(f"metroswift-{DEMO_SEED_VERSION}")  # noqa: S311

_WINDOWS = ((time(9, 0), time(12, 0)), (time(13, 0), time(17, 0)), (time(8, 0), time(11, 0)))


def _delivery(prefix: str, n: int, place: Place, light: bool = False) -> SeedDelivery:
    window = _rng.choice(_WINDOWS) if _rng.random() < 0.25 else None
    weight = _rng.randint(2, 15) if light else _rng.randint(2, 80)
    return SeedDelivery(
        reference=f"{prefix}-{n:03d}",
        place=place,
        weight_kg=Decimal(weight),
        window=window,
        service_minutes=_rng.choice((5, 5, 10)),
    )


def _pick(count: int) -> list[Place]:
    return _rng.sample(PLACES, count)


TODAY: tuple[SeedDelivery, ...] = tuple(
    _delivery("MS", i + 1, place) for i, place in enumerate(_pick(25))
)

#: Today's already-published run for the linked driver: 6 stops, 2 delivered.
MORNING_RUN_VEHICLE = "VAN1"
MORNING_RUN: tuple[SeedDelivery, ...] = tuple(
    SeedDelivery(f"MR-{i + 1:03d}", place, Decimal(_rng.randint(5, 40)), None, 5)
    for i, place in enumerate(_pick(6))
)
MORNING_RUN_DONE = 2


def _history() -> tuple[HistoryDay, ...]:
    days = []
    for offset in range(-7, 0):
        count = _rng.randint(10, 18)
        deliveries = tuple(
            _delivery(f"H{-offset}", i + 1, place) for i, place in enumerate(_pick(count))
        )
        outcomes = tuple(
            Outcome(True, None)
            if _rng.random() < 0.86
            else Outcome(False, _rng.choice(FAILURE_REASONS))
            for _ in deliveries
        )
        if all(o.delivered for o in outcomes):  # every week has at least one failure
            outcomes = (Outcome(False, FAILURE_REASONS[0]), *outcomes[1:])
        days.append(HistoryDay(offset, ("VAN1", "VAN2", "TRK1"), deliveries, outcomes))
    return tuple(days)


HISTORY: tuple[HistoryDay, ...] = _history()
