"""Restaurant/attraction recommendation via Google Places API (Text Search
New), per user decision (2026-09-01 chat): use aggregate stats (rating,
review count) only - never reproduce review text - to avoid the copyright/ToS
issues flagged for scraping Trip.com/Airbnb. 1 restaurant + 1 attraction per
video, picked by highest rating among places with enough reviews to be
statistically meaningful (not a 4.9 rating from 3 reviews).

REST call shape (`POST https://places.googleapis.com/v1/places:searchText`,
headers `X-Goog-Api-Key` + `X-Goog-FieldMask`, JSON response with
`places[].displayName/rating/userRatingCount`) is from Google's public API
reference docs, not yet exercised against a live key - same "verify on first
real run, fail gracefully otherwise" posture as narration.py/flow_veo.py.

Attribution: Google's terms require attribution for displayed Place data.
Spoken-aloud credit ("정보 제공: Google") reads unnaturally in a travel
narration, so this module instead writes a small attribution note file next
to the final video for the PD to include in the video's description/credits
when publishing (see write_attribution_note) - not spoken, not burned into
the video.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Callable, Optional

from . import _dotenv

_dotenv.load()

logger = logging.getLogger(__name__)

_ENV_KEY = "GOOGLE_PLACES_API_KEY"
_API_URL = "https://places.googleapis.com/v1/places:searchText"
_FIELD_MASK = "places.displayName,places.rating,places.userRatingCount,places.formattedAddress,places.primaryType"
_MIN_REVIEWS = 100  # below this, a high rating isn't statistically meaningful


def _search_places(
    query: str,
    *,
    http_post: Optional[Callable[..., Any]] = None,
) -> list[dict[str, Any]]:
    api_key = os.environ.get(_ENV_KEY)
    if not api_key:
        return []

    try:
        if http_post is not None:
            response = http_post(_API_URL, api_key=api_key, field_mask=_FIELD_MASK, text_query=query)
        else:
            import httpx

            response = httpx.post(
                _API_URL,
                headers={
                    "Content-Type": "application/json",
                    "X-Goog-Api-Key": api_key,
                    "X-Goog-FieldMask": _FIELD_MASK,
                },
                json={"textQuery": query},
                timeout=15.0,
            )
        if response.status_code != 200:
            logger.warning("Places API returned %s for query %r: %s", response.status_code, query, response.text[:300])
            return []
        return response.json().get("places", [])
    except Exception as exc:  # noqa: BLE001 - this is a nice-to-have; never break the pipeline over it
        logger.warning("Places API search failed for %r: %s", query, exc)
        return []


def _pick_best(places: list[dict[str, Any]], min_reviews: int = _MIN_REVIEWS) -> Optional[dict[str, Any]]:
    candidates = [p for p in places if p.get("userRatingCount", 0) >= min_reviews and p.get("rating")]
    if not candidates:
        return None
    candidates.sort(key=lambda p: (p["rating"], p["userRatingCount"]), reverse=True)
    return candidates[0]


def find_recommendations(
    city_label: str,
    *,
    http_post: Optional[Callable[..., Any]] = None,
) -> dict[str, Optional[dict[str, Any]]]:
    """Return {"restaurant": place_or_None, "attraction": place_or_None}.

    Never raises: no API key or any API failure just means no recommendation
    for that category - script.py skips the sentence rather than blocking
    the pipeline over what's a nice-to-have, not a core deliverable.
    """
    restaurant = _pick_best(_search_places(f"{city_label} 맛집", http_post=http_post))
    attraction = _pick_best(_search_places(f"{city_label} 관광명소", http_post=http_post))
    return {"restaurant": restaurant, "attraction": attraction}


def write_attribution_note(recommendations: dict[str, Optional[dict[str, Any]]], out_path: Path) -> Optional[Path]:
    """Google's ToS requires attribution for displayed Place data. Written as
    a plain note for the PD to paste into the video description on publish -
    not spoken in narration, not burned into the video."""
    used = {k: v for k, v in recommendations.items() if v is not None}
    if not used:
        return None
    note = {
        "instructions": "Include this attribution in the video description/credits when publishing.",
        "attribution_text": "장소 정보 제공: Google",
        "places": {
            k: {"name": v["displayName"]["text"], "rating": v.get("rating"), "review_count": v.get("userRatingCount")}
            for k, v in used.items()
        },
    }
    out_path.write_text(json.dumps(note, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path
