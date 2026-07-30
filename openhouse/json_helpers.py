"""Shared helpers for JSON-flavored apartment-listing sources.

Many real-estate sites either:
  - publish ``<script type="application/ld+json">`` Schema.org blobs
    (RealEstateListing / Apartment / Residence / Offer),
  - inline a Next.js/Nuxt state blob via ``__NEXT_DATA__`` / ``__NUXT_DATA__``,
  - serve a public JSON API endpoint that returns the same listings the
    HTML uses, or
  - embed ``window.__INITIAL_STATE__`` style globals.

This module centralizes that extraction so every native crawler can use
the same path before falling back to CSS/heuristic parsing. It is
deliberately defensive: any malformed input must return an empty list,
never raise.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable, List, Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from openhouse.logging import logger


_PRICE_RE = re.compile(r"([\d.,]+)\s*(?:€|EUR|euro)", re.IGNORECASE)
_SIZE_RE = re.compile(r"([\d.,]+)\s*(?:m²|m2|qm|sqm)", re.IGNORECASE)
_ROOMS_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:zimmer|zi\.?|rooms?|raum)", re.IGNORECASE
)
_LISTING_LD_TYPES = {
    "apartment",
    "residence",
    "house",
    "singlefamilyresidence",
    "realestatelisting",
    "rentaction",
    "accommodation",
    "lodgingbusiness",
    "product",
}
_RECURSE_LIMIT = 6


def _as_text(value: Any) -> str:
    """Coerce anything (list, dict, scalar) into a short text snippet."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " ".join(_as_text(v) for v in value if v not in (None, ""))
    if isinstance(value, dict):
        # Pick the first useful textual field; do not recurse forever.
        for key in ("name", "title", "value", "@value", "text", "description"):
            if key in value:
                return _as_text(value[key])
        return ""
    return str(value).strip()


def _coerce_id(*candidates: Any) -> int:
    """Build a stable integer id from any non-empty candidate string."""
    for candidate in candidates:
        text = _as_text(candidate)
        if text:
            return int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16) % 10**16
    return int(hashlib.sha256(b"unknown").hexdigest(), 16) % 10**16


def _addr_from_node(node: Any) -> str:
    """Format an address block into a single string."""
    if isinstance(node, str):
        return node.strip()
    if not isinstance(node, dict):
        return _as_text(node)
    parts: List[str] = []
    for key in ("streetAddress", "addressLine1", "addressLine2"):
        if node.get(key):
            parts.append(_as_text(node.get(key)))
    locality = node.get("addressLocality") or node.get("addressRegion") or ""
    postal = node.get("postalCode") or ""
    if postal or locality:
        parts.append(_as_text(f"{postal} {locality}").strip())
    return ", ".join(p for p in parts if p)


def _price_from_node(node: Any) -> str:
    """Format an Offer / PriceSpecification block into a "€ NNN" string."""
    if isinstance(node, (int, float)):
        return f"{node} €"
    if isinstance(node, str):
        return node.strip()
    if not isinstance(node, dict):
        return ""
    # Schema.org offers may nest priceSpecification or use price + priceCurrency.
    if "priceSpecification" in node:
        return _price_from_node(node.get("priceSpecification"))
    price = node.get("price") or node.get("lowPrice") or node.get("highPrice")
    currency = node.get("priceCurrency") or node.get("currency") or "€"
    if price in (None, ""):
        return ""
    suffix = currency if currency in ("€", "EUR") else currency
    return f"{price} {suffix}".replace(" EUR", " €").strip()


def _size_from_node(node: Any) -> str:
    """Format floorSize / size into "55 m²"."""
    if isinstance(node, (int, float)):
        return f"{node} m²"
    if isinstance(node, str):
        return node.strip()
    if not isinstance(node, dict):
        return ""
    value = node.get("value") or node.get("@value")
    unit = node.get("unitText") or node.get("unitCode") or "m²"
    if value in (None, ""):
        return ""
    return f"{value} {unit}".strip()


def _iter_ld_nodes(payload: Any, depth: int = 0) -> Iterable[dict]:
    """Walk arbitrarily-nested JSON-LD payloads and yield every dict node.

    Some sites wrap listings in ``@graph`` or under ``itemListElement``;
    a couple use plain arrays. We recurse a few levels but stop early to
    keep parsing predictable.
    """
    if depth > _RECURSE_LIMIT:
        return
    if isinstance(payload, list):
        for item in payload:
            yield from _iter_ld_nodes(item, depth + 1)
        return
    if not isinstance(payload, dict):
        return
    yield payload
    for key in ("@graph", "itemListElement", "mainEntity", "hasPart", "items"):
        if key in payload:
            yield from _iter_ld_nodes(payload[key], depth + 1)


def _is_listing_type(node: dict) -> bool:
    raw_type = node.get("@type") or node.get("type") or ""
    if isinstance(raw_type, list):
        candidates = [str(t).lower() for t in raw_type]
    else:
        candidates = [str(raw_type).lower()]
    return any(t in _LISTING_LD_TYPES for t in candidates)


def _normalize_ld_listing(node: dict, base_url: str = "") -> Optional[dict]:
    """Turn one Schema.org-flavored dict into a pipeline-shaped entry.

    Returns None for nodes that don't carry enough rental data to act on.
    """
    title = (
        node.get("name")
        or node.get("title")
        or node.get("headline")
        or node.get("description")
        or ""
    )
    url = node.get("url") or node.get("@id") or ""
    if isinstance(url, dict):
        url = url.get("@id") or url.get("url") or ""
    if url and base_url and not str(url).startswith("http"):
        url = urljoin(base_url, str(url))

    address = _addr_from_node(node.get("address"))
    price = _price_from_node(node.get("offers") or node.get("priceSpecification"))
    size = _size_from_node(node.get("floorSize") or node.get("size"))
    rooms = node.get("numberOfRooms") or node.get("numberOfBedrooms") or ""
    if isinstance(rooms, dict):
        rooms = rooms.get("value") or rooms.get("@value") or ""
    image = node.get("image") or ""
    if isinstance(image, list):
        image = next((str(i) for i in image if i), "")
    if isinstance(image, dict):
        image = image.get("url") or image.get("@id") or ""
    if image and base_url and not str(image).startswith("http"):
        image = urljoin(base_url, str(image))

    title_text = _as_text(title)[:200]
    url_text = _as_text(url)
    # Need at least a title or url, plus *some* listing-shaped field.
    if not (title_text or url_text):
        return None
    if not (price or size or rooms or address):
        return None

    return {
        "id": _coerce_id(url_text, title_text, address),
        "title": title_text,
        "rooms": _as_text(rooms),
        "size": _as_text(size),
        "price": _as_text(price),
        "address": _as_text(address),
        "url": url_text,
        "image": _as_text(image) or None,
        "crawler": "JSONLD",
    }


def extract_jsonld_listings(
    soup: BeautifulSoup,
    base_url: str = "",
) -> List[dict]:
    """Extract listing entries from every ``<script type="application/ld+json">`` block."""
    if soup is None:
        return []
    entries: List[dict] = []
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text(strip=True)
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            # Some sites concatenate multiple JSON objects.
            try:
                payload = json.loads(raw.strip().rstrip(",").join(["[", "]"]))
            except Exception:
                continue
        for node in _iter_ld_nodes(payload):
            if not _is_listing_type(node):
                continue
            entry = _normalize_ld_listing(node, base_url=base_url)
            if entry:
                entries.append(entry)
    if entries:
        logger.info("JSON-LD: extracted %d listings from %s", len(entries), base_url[:80])
    return entries


def extract_next_data_listings(
    soup: BeautifulSoup,
    base_url: str = "",
) -> List[dict]:
    """Extract listings from ``__NEXT_DATA__`` / ``__NUXT_DATA__`` blobs.

    We do not try to understand each site's exact shape; we walk the
    whole tree and look for any dict that has the listing-shape signals
    (a URL plus at least one of price/size/rooms).
    """
    if soup is None:
        return []
    blobs: List[Any] = []
    for script_id in ("__NEXT_DATA__", "__NUXT_DATA__"):
        node = soup.find("script", id=script_id)
        if not isinstance(node, Tag):
            continue
        raw = node.string or node.get_text(strip=True)
        if not raw:
            continue
        try:
            blobs.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    # Also look at inline ``window.__INITIAL_STATE__`` assignments.
    for script in soup.find_all("script"):
        text = script.string or ""
        match = re.search(
            r"window\.__(?:INITIAL_STATE|APP_STATE|DATA)__\s*=\s*({.+?});",
            text,
            re.DOTALL,
        )
        if not match:
            continue
        try:
            blobs.append(json.loads(match.group(1)))
        except json.JSONDecodeError:
            continue

    entries: List[dict] = []
    seen_keys = set()
    for blob in blobs:
        for node in _walk_dicts(blob):
            entry = _maybe_listing_from_blob(node, base_url=base_url)
            if not entry:
                continue
            dedup_key = entry.get("url") or entry.get("title")
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            entries.append(entry)
    if entries:
        logger.info(
            "NEXT/INITIAL_STATE: extracted %d listings from %s",
            len(entries),
            base_url[:80],
        )
    return entries


def _walk_dicts(payload: Any, depth: int = 0) -> Iterable[dict]:
    if depth > 12:
        return
    if isinstance(payload, dict):
        yield payload
        for value in payload.values():
            yield from _walk_dicts(value, depth + 1)
    elif isinstance(payload, list):
        for item in payload:
            yield from _walk_dicts(item, depth + 1)


_LISTING_KEY_HINTS = (
    "rooms",
    "numberofrooms",
    "zimmer",
    "size",
    "wohnflaeche",
    "wohnflache",
    "flaeche",
    "sqm",
    "warmmiete",
    "kaltmiete",
    "grossmiete",
    "totalrent",
    "rent",
    "price",
    "miete",
)


def _maybe_listing_from_blob(node: dict, base_url: str = "") -> Optional[dict]:
    if not isinstance(node, dict):
        return None
    keys_lower = {str(k).lower() for k in node.keys()}
    # Need at least one URL-ish key and one listing-shape key.
    if not any(k in keys_lower for k in ("url", "link", "href", "permalink")):
        return None
    if not any(k in keys_lower for k in _LISTING_KEY_HINTS):
        return None

    url = node.get("url") or node.get("link") or node.get("href") or node.get("permalink") or ""
    if isinstance(url, dict):
        url = url.get("url") or url.get("href") or ""
    if url and base_url and not str(url).startswith("http"):
        url = urljoin(base_url, str(url))

    title = node.get("title") or node.get("name") or node.get("headline") or node.get("subject") or ""
    address = (
        node.get("address")
        or node.get("street")
        or node.get("location")
        or node.get("strasse")
        or node.get("adresse")
        or ""
    )
    if isinstance(address, dict):
        address = _addr_from_node(address)

    price = (
        node.get("warmmiete")
        or node.get("totalrent")
        or node.get("price")
        or node.get("rent")
        or node.get("miete")
        or node.get("kaltmiete")
        or ""
    )
    size = (
        node.get("size")
        or node.get("wohnflaeche")
        or node.get("wohnflache")
        or node.get("flaeche")
        or node.get("sqm")
        or ""
    )
    rooms = (
        node.get("rooms")
        or node.get("numberOfRooms")
        or node.get("zimmer")
        or node.get("anzahl_zimmer")
        or ""
    )

    title_text = _as_text(title)[:200]
    url_text = _as_text(url)
    price_text = _as_text(price)
    size_text = _as_text(size)
    if not (url_text or title_text):
        return None
    if not (price_text or size_text or _as_text(rooms)):
        return None

    if price_text and not _PRICE_RE.search(price_text) and price_text.replace(".", "", 1).isdigit():
        price_text = f"{price_text} €"
    if size_text and not _SIZE_RE.search(size_text) and size_text.replace(".", "", 1).isdigit():
        size_text = f"{size_text} m²"

    image = node.get("image") or node.get("thumbnail") or node.get("photo")
    if isinstance(image, list) and image:
        image = image[0]
    if isinstance(image, dict):
        image = image.get("url") or image.get("href") or ""
    if image and base_url and not str(image).startswith("http"):
        image = urljoin(base_url, str(image))

    return {
        "id": _coerce_id(url_text, title_text, address),
        "title": title_text or "Listing",
        "rooms": _as_text(rooms),
        "size": size_text,
        "price": price_text,
        "address": _as_text(address),
        "url": url_text,
        "image": _as_text(image) or None,
        "crawler": "JSONBlob",
    }


def normalize_api_listings(
    items: Iterable[Any],
    base_url: str = "",
    crawler_name: str = "JSONAPI",
) -> List[dict]:
    """Normalize a list of dicts returned by a REST/JSON API into pipeline entries.

    Maps common German/English field aliases (Miete/Warmmiete, Wohnfläche,
    etc.) into the standard ``title / rooms / size / price / address /
    url / image`` schema.
    """
    entries: List[dict] = []
    seen = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        entry = _maybe_listing_from_blob(item, base_url=base_url)
        if not entry:
            entry = _from_api_aliases(item, base_url=base_url)
        if not entry:
            continue
        entry["crawler"] = crawler_name
        key = entry.get("url") or entry.get("title")
        if key in seen:
            continue
        seen.add(key)
        entries.append(entry)
    return entries


def _from_api_aliases(item: dict, base_url: str = "") -> Optional[dict]:
    """Last-resort mapping for API payloads that don't carry obvious shape signals."""
    if not isinstance(item, dict):
        return None
    title = (
        item.get("title")
        or item.get("name")
        or item.get("headline")
        or item.get("bezeichnung")
        or ""
    )
    url = item.get("url") or item.get("link") or item.get("href") or ""
    if isinstance(url, dict):
        url = url.get("url") or ""
    if url and base_url and not str(url).startswith("http"):
        url = urljoin(base_url, str(url))
    address = (
        item.get("address")
        or item.get("strasse")
        or item.get("street")
        or item.get("adresse")
        or ""
    )
    if isinstance(address, dict):
        address = _addr_from_node(address)
    city = item.get("city") or item.get("stadt") or item.get("ort") or ""
    if city and address and city not in str(address):
        address = f"{address}, {city}"
    rooms = (
        item.get("rooms")
        or item.get("zimmer")
        or item.get("anzahl_zimmer")
        or ""
    )
    size_val = (
        item.get("size")
        or item.get("flaeche")
        or item.get("wohnflaeche")
        or item.get("wohnflache")
        or ""
    )
    size = f"{size_val} m²" if size_val and "m²" not in str(size_val) else _as_text(size_val)
    price_val = (
        item.get("price")
        or item.get("rent")
        or item.get("miete")
        or item.get("warmmiete")
        or item.get("kaltmiete")
        or item.get("gesamtmiete")
        or ""
    )
    price = f"{price_val} €" if price_val and "€" not in str(price_val) else _as_text(price_val)
    image = item.get("image") or item.get("bild") or item.get("thumbnail") or None
    if isinstance(image, list) and image:
        image = image[0]
    if image and base_url and not str(image).startswith("http"):
        image = urljoin(base_url, str(image))

    title_text = _as_text(title)
    url_text = _as_text(url)
    if not (title_text or url_text):
        return None
    if not (price or size or rooms):
        return None
    return {
        "id": _coerce_id(url_text, title_text, address),
        "title": title_text or "Listing",
        "rooms": _as_text(rooms),
        "size": size,
        "price": price,
        "address": _as_text(address),
        "url": url_text,
        "image": _as_text(image) or None,
        "crawler": "JSONAPI",
    }


_BARE_NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)")


def _parse_first_number(value: str) -> str:
    """Pull the first number out of a string and normalize the decimal."""
    match = _BARE_NUMBER.search(value or "")
    return match.group(1).replace(",", ".") if match else ""


def fingerprint_listing(entry: dict) -> str:
    """Deterministic fingerprint used for cross-crawler dedup.

    Normalizes address (or title when address is missing), rooms, size,
    and price into a stable hash. A bare ``"2"`` and ``"2 Zimmer"``
    produce the same fingerprint so syndicated copies collapse without
    merging unrelated no-address listings that only share numeric fields.
    """
    if not isinstance(entry, dict):
        return ""
    address = re.sub(r"\s+", " ", str(entry.get("address", "")).strip().lower())
    address = address.replace("strasse", "str").replace("straße", "str").replace("str.", "str")
    title = re.sub(r"\s+", " ", str(entry.get("title", "")).strip().lower())
    rooms = (
        _parse_first_number(str(entry.get("rooms", "")))
        or _parse_first_number(str(entry.get("title", "")))
    )
    size = (
        _parse_first_number(str(entry.get("size", "")))
        or (_SIZE_RE.search(str(entry.get("title", ""))).group(1)
            if _SIZE_RE.search(str(entry.get("title", ""))) else "")
    )
    price = (
        _parse_first_number(str(entry.get("price", "")))
        or (_PRICE_RE.search(str(entry.get("title", ""))).group(1)
            if _PRICE_RE.search(str(entry.get("title", ""))) else "")
    )
    identity = address or (f"title:{title}" if title else "")
    if not identity:
        url = str(entry.get("url", "")).strip()
        identity = f"url:{url}" if url else ""
    parts = [identity, rooms, size, price]
    if not any(parts):
        return ""
    canonical = "|".join(parts)
    return "content:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def same_origin(url: str, base_url: str) -> bool:
    """Return True if both URLs share the same hostname."""
    try:
        return urlparse(url).netloc.replace("www.", "") == urlparse(base_url).netloc.replace("www.", "")
    except Exception:
        return False
