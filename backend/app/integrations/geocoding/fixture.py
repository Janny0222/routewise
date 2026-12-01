"""Offline geocoder over a small list of Metro Manila public landmarks.

Used by the test suite and by a clearly labeled offline demo mode, so neither needs
network access or spends the Nominatim budget.
"""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.integrations.geocoding.base import GeocodeCandidate

_DATA = Path(__file__).parent / "fixtures" / "metro_manila.json"
_ORDER = {"address": 0, "street": 1, "area": 2, "city": 3}
_CONFIDENCE = {"address": 0.95, "street": 0.8, "area": 0.5, "city": 0.25}


@lru_cache
def _entries() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = json.loads(_DATA.read_text(encoding="utf-8"))
    return entries


class FixtureProvider:
    name = "fixture"

    async def search(self, query: str, country: str, limit: int) -> list[GeocodeCandidate]:
        q = query.lower()
        # Whole-word matches only, so "ust" (Santo Tomas) doesn't match "industrial".
        matches = [
            e
            for e in _entries()
            if any(re.search(rf"(?<!\w){re.escape(k)}(?!\w)", q) for k in e["match"])
        ]
        matches.sort(key=lambda e: _ORDER[e["precision"]])
        return [
            GeocodeCandidate(
                label=e["label"],
                lat=e["lat"],
                lng=e["lng"],
                confidence=_CONFIDENCE[e["precision"]],
                precision=e["precision"],
                provider=self.name,
            )
            for e in matches[:limit]
        ]
