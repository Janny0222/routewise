from typing import Any

import pytest
from httpx import AsyncClient

from tests.conftest import create_workspace, csrf_headers, register

HEADER = (
    "reference,customer_name,address,latitude,longitude,contact_phone,weight_kg,volume_m3,"
    "priority,window_start,window_end,service_minutes,notes"
)


@pytest.fixture
async def ws(client: AsyncClient) -> str:
    await register(client, email="owner@example.com")
    return str((await create_workspace(client))["id"])


def url(ws: str, path: str) -> str:
    return f"/api/v1/workspaces/{ws}/deliveries{path}"


async def upload(client: AsyncClient, ws: str, path: str, text: str | bytes) -> Any:
    data = text.encode("utf-8") if isinstance(text, str) else text
    return await client.post(
        url(ws, path),
        files={"file": ("deliveries.csv", data, "text/csv")},
        headers=csrf_headers(client),
    )


def csv(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


GOOD = 'MS-1,SM Megamall receiving,"EDSA, Mandaluyong",14.585,121.0567,0917 000 0000,8,,high,2026-12-02 09:00,2026-12-02 12:00,10,Gate B'  # noqa: E501 - a real CSV line reads best unbroken
NO_COORDS = 'MS-2,Trinoma,"North Ave, Quezon City",,,,12.5,0.4,normal,,,,'


async def test_template_has_the_documented_columns(client: AsyncClient, ws: str) -> None:
    response = await client.get(url(ws, "/csv-template"))

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    # Saved with a UTF-8 BOM so Excel shows accents (e.g. "Doña") correctly.
    assert response.text.lstrip("﻿").splitlines()[0] == HEADER
    assert len(response.text.strip().splitlines()) == 3


async def test_preview_reports_valid_rows_without_creating(client: AsyncClient, ws: str) -> None:
    preview = (await upload(client, ws, "/import/preview", csv(GOOD, NO_COORDS))).json()
    listed = (await client.get(url(ws, ""))).json()

    assert (preview["valid"], preview["invalid"]) == (2, 0)
    assert preview["rows"][0]["row"] == 2
    assert preview["rows"][0]["errors"] == {}
    assert listed["total"] == 0


async def test_import_creates_rows_and_verifies_csv_coordinates(
    client: AsyncClient, ws: str
) -> None:
    result = (await upload(client, ws, "/import", csv(GOOD, NO_COORDS))).json()
    items = {d["reference"]: d for d in (await client.get(url(ws, ""))).json()["items"]}

    assert (result["created"], result["skipped"]) == (2, 0)
    assert items["MS-1"]["location_status"] == "verified"
    assert items["MS-1"]["geocode_source"] == "csv"
    assert items["MS-1"]["service_minutes"] == 10
    # 09:00 in Asia/Manila (the workspace time zone) is 01:00 UTC.
    assert items["MS-1"]["window_start"] == "2026-12-02T01:00:00Z"
    assert items["MS-2"]["location_status"] == "pending"
    assert items["MS-2"]["service_minutes"] == 5


async def test_duplicate_references_are_row_errors(client: AsyncClient, ws: str) -> None:
    await upload(client, ws, "/import", csv(GOOD))

    preview = (await upload(client, ws, "/import/preview", csv(GOOD, NO_COORDS, NO_COORDS))).json()

    errors = [r["errors"] for r in preview["rows"]]
    assert "already exists" in errors[0]["reference"]
    assert errors[1] == {}
    assert "appears more than once" in errors[2]["reference"]


async def test_import_skips_invalid_rows_and_creates_the_rest(client: AsyncClient, ws: str) -> None:
    bad = 'MS-9,,"Somewhere",14.5,,,-3,,asap,2026-12-02 12:00,2026-12-02 09:00,,'

    result = (await upload(client, ws, "/import", csv(GOOD, bad))).json()
    errors = result["rows"][1]["errors"]

    assert (result["created"], result["skipped"]) == (1, 1)
    assert set(errors) >= {"customer_name", "longitude", "weight_kg", "priority", "window_end"}


async def test_bom_and_blank_lines_are_tolerated(client: AsyncClient, ws: str) -> None:
    content = "﻿" + HEADER + "\n\n" + GOOD + "\n\n"

    preview = (await upload(client, ws, "/import/preview", content)).json()

    assert preview["valid"] == 1


async def test_missing_columns_rejected(client: AsyncClient, ws: str) -> None:
    response = await upload(client, ws, "/import/preview", "reference,address\nA,B\n")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "CSV_INVALID"
    assert "customer_name" in response.json()["error"]["message"]


async def test_non_utf8_rejected(client: AsyncClient, ws: str) -> None:
    response = await upload(client, ws, "/import/preview", csv(GOOD).encode("utf-16"))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "CSV_INVALID"


async def test_too_many_rows_rejected(client: AsyncClient, ws: str) -> None:
    rows = [f"R-{i},Customer {i},Address {i},,,,1,,normal,,,," for i in range(501)]

    response = await upload(client, ws, "/import/preview", csv(*rows))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "CSV_TOO_LARGE"
