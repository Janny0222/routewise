"""Domain vocabularies shared by models, schemas and services.

Stored as checked strings (not Postgres ENUM types) so adding a value later is a
one-line migration instead of an ALTER TYPE dance.
"""

from enum import StrEnum


class VehicleType(StrEnum):
    MOTORCYCLE = "motorcycle"
    VAN = "van"
    TRUCK = "truck"
    CUSTOM = "custom"


class VehicleStatus(StrEnum):
    AVAILABLE = "available"
    ASSIGNED = "assigned"
    UNAVAILABLE = "unavailable"
    MAINTENANCE = "maintenance"


class FuelType(StrEnum):
    GASOLINE = "gasoline"
    DIESEL = "diesel"
    ELECTRIC = "electric"
    OTHER = "other"


class DriverStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    PLANNED = "planned"
    ASSIGNED = "assigned"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Priority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class LocationStatus(StrEnum):
    PENDING = "pending"  # not located yet
    VERIFIED = "verified"  # confident geocode, CSV coordinates, or a person chose it
    NEEDS_REVIEW = "needs_review"  # geocoder unsure; a person must pick or pin
    FAILED = "failed"  # geocoder found nothing; a person must pin


class GeoSource(StrEnum):
    MANUAL = "manual"
    CSV = "csv"
    NOMINATIM = "nominatim"
    FIXTURE = "fixture"


class PlanStatus(StrEnum):
    DRAFT = "draft"  # selections saved, no current result
    OPTIMIZING = "optimizing"  # a job is queued or running
    READY = "ready"  # has a completed result


class JobStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE_JOB_STATUSES = frozenset({JobStatus.QUEUED, JobStatus.PROCESSING})


class JobStage(StrEnum):
    MATRIX = "matrix"
    SOLVING = "solving"
    GEOMETRY = "geometry"
    SAVING = "saving"


class RouteKind(StrEnum):
    OPTIMIZED = "optimized"
    BASELINE = "baseline"


class GeometrySource(StrEnum):
    ROAD = "road"
    STRAIGHT_LINE_ESTIMATE = "straight_line_estimate"


#: Deliveries in these states can still be edited or re-planned.
EDITABLE_DELIVERY_STATUSES = frozenset({DeliveryStatus.PENDING, DeliveryStatus.PLANNED})
