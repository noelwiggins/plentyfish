"""
Fetches business/POI data for Anguilla from OpenStreetMap via the
Overpass API -- free, no key, community-maintained map data.

Categories pulled span restaurants/bars/cafes, accommodation, shops,
services (banks/pharmacies/clinics), and transport (car rental, fuel,
ferries) -- grouped into broader "layer_group" buckets so the map can
offer toggle-able layers by category (Restaurants, Accommodation,
Shopping, Services, Transport) rather than one single blob.

Run: python scripts/fetch_anguilla_businesses.py
Requires DATABASE_URL env var (falls back to local sqlite for dev).
"""
import os
import sys
import time
from datetime import datetime

import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from models import Base, AnguillaBusiness  # noqa: E402

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///plentyfish_dev.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

engine = create_engine(DATABASE_URL)
Session = sessionmaker(bind=engine)

UA = "plentyfish.ai Anguilla map (contact: noel@plentyfish.ai)"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
RETRY_DELAYS = (5, 20)
MAX_RETRY_DELAY = 60

# Anguilla bounding box (south, west, north, east) -- the island plus a
# small margin, not the wider Anguilla Bank.
BBOX = "18.15,-63.20,18.30,-62.95"

AMENITY_TAGS = ("restaurant|bar|cafe|pub|bank|pharmacy|fuel|clinic|"
                "car_rental|ferry_terminal|place_of_worship|fast_food")
SHOP_TAGS = "supermarket|convenience|clothes|gift|jewelry|art"
TOURISM_TAGS = "hotel|guest_house|gallery"

QUERY = f"""
[out:json][timeout:60];
(
  node["amenity"~"{AMENITY_TAGS}"]({BBOX});
  node["shop"~"{SHOP_TAGS}"]({BBOX});
  node["tourism"~"{TOURISM_TAGS}"]({BBOX});
);
out body;
"""

# Maps raw OSM category -> broader layer_group used for map toggle layers.
LAYER_GROUPS = {
    "restaurant": "Restaurants", "fast_food": "Restaurants",
    "bar": "Restaurants", "pub": "Restaurants", "cafe": "Restaurants",
    "hotel": "Accommodation", "guest_house": "Accommodation",
    "supermarket": "Shopping", "convenience": "Shopping",
    "clothes": "Shopping", "gift": "Shopping", "jewelry": "Shopping",
    "art": "Shopping", "gallery": "Shopping",
    "bank": "Services", "pharmacy": "Services", "clinic": "Services",
    "place_of_worship": "Services",
    "fuel": "Transport", "car_rental": "Transport", "ferry_terminal": "Transport",
}


def fetch_overpass_elements():
    """Retry transient upstream failures before touching the local snapshot."""
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            response = requests.post(
                OVERPASS_URL, data={"data": QUERY},
                headers={"User-Agent": UA}, timeout=90,
            )
            response.raise_for_status()
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
            status = exc.response.status_code if exc.response is not None else None
            if attempt == len(RETRY_DELAYS) or (
                isinstance(exc, requests.HTTPError) and status not in RETRYABLE_STATUS
            ):
                raise
            delay = RETRY_DELAYS[attempt]
            retry_after = exc.response.headers.get("Retry-After") if exc.response is not None else None
            if retry_after:
                # Do not retry sooner than requested, or wait indefinitely in a cron job.
                if not retry_after.isascii() or not retry_after.isdecimal() or len(retry_after) > 3:
                    raise
                delay = max(delay, int(retry_after))
                if delay > MAX_RETRY_DELAY:
                    raise
            print(f"[retry] Overpass request failed ({exc}); retrying in {delay}s", flush=True)
            time.sleep(delay)
            continue

        payload = response.json()
        elements = payload.get("elements") if isinstance(payload, dict) else None
        if not isinstance(elements, list) or not elements or payload.get("remark"):
            raise ValueError("Overpass returned an empty, incomplete, or invalid result")
        if any(
            not isinstance(el, dict)
            or not isinstance(el.get("id"), int)
            or not isinstance(el.get("lat"), (int, float))
            or not isinstance(el.get("lon"), (int, float))
            or not isinstance(el.get("tags", {}), dict)
            for el in elements
        ):
            raise ValueError("Overpass returned invalid map locations")
        return elements


def run():
    try:
        elements = fetch_overpass_elements()
    except (requests.RequestException, ValueError) as exc:
        print(f"[error] Overpass fetch failed; existing map data preserved: {exc}", flush=True)
        raise

    Base.metadata.create_all(engine)
    session = Session()

    seen_osm_ids = set()
    new_count = 0
    for el in elements:
        tags = el.get("tags", {})
        name = tags.get("name")
        category = (tags.get("amenity") or tags.get("shop") or tags.get("tourism") or "other")
        layer_group = LAYER_GROUPS.get(category, "Other")
        osm_id = f"node/{el['id']}"
        lat, lon = el.get("lat"), el.get("lon")
        if lat is None or lon is None:
            continue
        seen_osm_ids.add(osm_id)

        row = session.query(AnguillaBusiness).filter_by(osm_id=osm_id).first()
        if row:
            row.name = name
            row.category = category
            row.layer_group = layer_group
            row.latitude = lat
            row.longitude = lon
            row.fetched_at = datetime.utcnow()
        else:
            session.add(AnguillaBusiness(
                osm_id=osm_id, name=name, category=category, layer_group=layer_group,
                latitude=lat, longitude=lon, fetched_at=datetime.utcnow(),
            ))
            new_count += 1

    # Remove entries no longer present in OSM (closed businesses, edits, etc.)
    removed = 0
    for row in session.query(AnguillaBusiness).all():
        if row.osm_id not in seen_osm_ids:
            session.delete(row)
            removed += 1

    session.commit()
    session.close()
    print(f"[done] {len(elements)} POIs fetched, {new_count} new, {removed} removed")


if __name__ == "__main__":
    run()
