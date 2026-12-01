"""CSV import of deliveries: preview (validate only) and import (create valid rows).

Each row stands alone: a bad row is reported and skipped, good rows are created.
Times without an offset ("2026-12-02 09:00") are read in the workspace time zone.
"""

import csv
import io
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain import DeliveryStatus, GeoSource
from app.models import Delivery, DeliveryStatusHistory
from app.repositories import activity
from app.schemas.delivery import DeliveryIn
from app.services.context import WorkspaceContext
from app.services.deliveries import build_delivery

COLUMNS = [
    "reference",
    "customer_name",
    "address",
    "latitude",
    "longitude",
    "contact_phone",
    "weight_kg",
    "volume_m3",
    "priority",
    "window_start",
    "window_end",
    "service_minutes",
    "notes",
]
REQUIRED = {"reference", "customer_name", "address"}
MAX_ROWS = 500
MAX_BYTES = 1_000_000

# CSV column → API field, where they differ.
_FIELD_FOR = {"latitude": "lat", "longitude": "lng"}
_COLUMN_FOR = {v: k for k, v in _FIELD_FOR.items()}

TEMPLATE = (
    ",".join(COLUMNS)
    + "\n"
    + 'MS-1001,SM Megamall receiving,"EDSA corner Doña Julia Vargas Ave, Mandaluyong",'
    + "14.5850,121.0567,0917 000 0000,8,0.05,high,2026-12-02 09:00,2026-12-02 12:00,10,"
    + "Use loading bay B\n"
    + 'MS-1002,TriNoma concierge,"North Avenue, Quezon City",,,,12.5,,normal,,,,'
    + "Address only: RouteWise will look up the location\n"
)


@dataclass
class RowResult:
    row: int  # spreadsheet line number (header is line 1)
    values: dict[str, str]
    errors: dict[str, str] = field(default_factory=dict)
    parsed: DeliveryIn | None = None

    def to_json(self) -> dict[str, Any]:
        return {"row": self.row, "values": self.values, "errors": self.errors}


def _decode(content: bytes) -> str:
    if len(content) > MAX_BYTES:
        raise AppError(
            422, "CSV_TOO_LARGE", "The file is larger than 1 MB. Split it and try again."
        )
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError(
            422, "CSV_INVALID", "Save the file as CSV UTF-8 and upload it again."
        ) from exc


def read_rows(content: bytes) -> list[tuple[int, dict[str, str], str | None]]:
    """Rows as (line number, values by column, layout problem or None)."""
    reader = csv.DictReader(io.StringIO(_decode(content)))
    try:
        headers = {(h or "").strip().lower() for h in (reader.fieldnames or [])}
        missing = REQUIRED - headers
        if missing:
            raise AppError(
                422,
                "CSV_INVALID",
                f"The file is missing these columns: {', '.join(sorted(missing))}. "
                "Start from the template.",
            )
        rows: list[tuple[int, dict[str, str], str | None]] = []
        for record in reader:
            values = {
                (k or "").strip().lower(): (v or "").strip()
                for k, v in record.items()
                if k is not None and isinstance(v, str)
            }
            if not any(values.values()):
                continue  # blank line
            layout = None
            if record.get(None):
                # More values than header columns: usually an unquoted comma.
                layout = (
                    "This row has more values than the header has columns. Put quotes around "
                    "values that contain commas."
                )
            rows.append((reader.line_num, {c: values.get(c, "") for c in COLUMNS}, layout))
            if len(rows) > MAX_ROWS:
                raise AppError(
                    422,
                    "CSV_TOO_LARGE",
                    f"The file has more than {MAX_ROWS} rows. Split it and try again.",
                )
    except csv.Error as exc:
        # Malformed quoting, a cell over the csv module's 128 KB limit, etc.
        raise AppError(
            422,
            "CSV_INVALID",
            f"The file couldn't be read as CSV near line {reader.line_num}. "
            "Start from the template.",
        ) from exc
    return rows


def _parse_time(value: str, tz: ZoneInfo) -> datetime | str:
    """ISO with offset is kept; a naive date-time is placed in the workspace zone."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value  # let validation report it
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=tz)


def _payload(values: dict[str, str], tz: ZoneInfo) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for column, raw in values.items():
        if raw == "":
            continue
        key = _FIELD_FOR.get(column, column)
        if column in ("window_start", "window_end"):
            payload[key] = _parse_time(raw, tz)
        elif column == "priority":
            payload[key] = raw.lower()
        else:
            payload[key] = raw
    return payload


def _errors(exc: ValidationError) -> dict[str, str]:
    errors: dict[str, str] = {}
    for err in exc.errors():
        loc = err.get("loc", ())
        name = str(loc[0]) if loc else ""
        message = str(err.get("msg", "Invalid value")).removeprefix("Value error, ")
        if not name:
            # Model-level checks: point them at the column the user should fix.
            name = "window_end" if "window" in message else "longitude"
        column = _COLUMN_FOR.get(name, name)
        errors.setdefault(column, message)
    return errors


def _cross_field_errors(
    values: dict[str, str], tz: ZoneInfo, found: dict[str, str]
) -> dict[str, str]:
    extra: dict[str, str] = {}
    if bool(values["latitude"]) != bool(values["longitude"]):
        missing = "longitude" if values["latitude"] else "latitude"
        if missing not in found:
            extra[missing] = "Give both latitude and longitude, or neither."
    start, end = _parse_time(values["window_start"], tz), _parse_time(values["window_end"], tz)
    if isinstance(start, datetime) and isinstance(end, datetime) and start >= end:
        extra.setdefault("window_end", "The delivery window must end after it starts.")
    return extra


async def validate(db: AsyncSession, ctx: WorkspaceContext, content: bytes) -> list[RowResult]:
    tz = ZoneInfo(ctx.workspace.timezone)
    results: list[RowResult] = []
    seen: set[str] = set()
    for line, values, layout in read_rows(content):
        result = RowResult(row=line, values=values)
        if layout:
            result.errors["row"] = layout
        for column, value in values.items():
            if "\x00" in value:  # NUL bytes break Postgres text columns
                result.errors.setdefault(
                    column, "Contains an invalid character. Re-save the file as CSV UTF-8."
                )
        try:
            result.parsed = DeliveryIn.model_validate(_payload(values, tz))
        except ValidationError as exc:
            result.errors = {**result.errors, **_errors(exc)}
            # Field errors stop pydantic before cross-field checks; report those too.
            result.errors.update(_cross_field_errors(values, tz, result.errors))
        ref = values["reference"]
        if ref:
            if ref in seen:
                result.errors.setdefault(
                    "reference", "This reference appears more than once in the file."
                )
            seen.add(ref)
        results.append(result)

    refs = [r.values["reference"] for r in results if r.values["reference"]]
    if refs:
        existing = set(
            await db.scalars(
                select(Delivery.reference).where(
                    Delivery.workspace_id == ctx.workspace.id,
                    Delivery.deleted_at.is_(None),
                    Delivery.reference.in_(refs),
                )
            )
        )
        for r in results:
            if r.values["reference"] in existing:
                r.errors.setdefault("reference", "A delivery with this reference already exists.")
    return results


async def import_rows(db: AsyncSession, ctx: WorkspaceContext, results: list[RowResult]) -> int:
    created = 0
    for r in results:
        if r.errors or r.parsed is None:
            continue
        delivery = build_delivery(ctx, r.parsed, source=GeoSource.CSV)
        db.add(delivery)
        db.add(
            DeliveryStatusHistory(
                workspace_id=ctx.workspace.id,
                delivery_id=delivery.id,
                from_status=None,
                to_status=DeliveryStatus.PENDING,
                reason="Imported from CSV",
                actor_user_id=ctx.user.id,
            )
        )
        created += 1
    if created:
        activity.record(
            db,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="delivery.imported",
            resource_type="delivery",
            details={"created": created},
        )
    try:
        await db.commit()
    except IntegrityError as exc:
        # Someone created one of these references after the file was checked.
        await db.rollback()
        raise AppError(
            409,
            "CSV_CONFLICT",
            "Some references were taken while importing. Check the file again and re-import.",
        ) from exc
    return created
