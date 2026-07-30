"""Expose crawler for inberlinwohnen.de — Berlin's official aggregate housing portal.

This is the single most valuable Berlin source: it aggregates ALL listings from
the 6 municipal housing companies (degewo, Gewobag, HOWOGE, Gesobau, WBM,
Stadt und Land) via a WordPress JSON API endpoint.
"""
import re
import json
import hashlib
from urllib.parse import urlparse
import requests

from openhouse.abstract_crawler import Crawler
from openhouse.logging import logger


class InBerlinWohnen(Crawler):
    """Implementation of Crawler interface for inberlinwohnen.de"""

    URL_PATTERN = re.compile(r'https://inberlinwohnen\.de')

    HEADERS = {
        **Crawler.HEADERS,
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    # The WP flavor API that serves structured listing data
    API_URL = (
        "https://inberlinwohnen.de/wp-content/themes/flavor/flavor-developer/"
        "flavor/flavor-developer.php"
    )

    # Mapping of company IDs/slugs returned by the API
    COMPANY_NAMES = {
        "degewo": "degewo",
        "gewobag": "Gewobag",
        "howoge": "HOWOGE",
        "gesobau": "Gesobau",
        "wbm": "WBM",
        "stadt-und-land": "Stadt und Land",
        "stadtundland": "Stadt und Land",
        "berlinovo": "berlinovo",
    }

    def __init__(self, config):
        super().__init__(config)
        self.config = config

    def get_results(self, search_url, max_pages=None):
        """Fetch aggregate Berlin municipal listings.

        The legacy ``flavor-developer.php`` JSON API has been retired (it now
        404s). The wohnungsfinder page renders every municipal listing
        server-side, so we try the API first (in case it returns) and always
        fall back to parsing the rendered HTML when it yields nothing.
        """
        logger.info("InBerlinWohnen: Fetching aggregate Berlin listings...")
        try:
            listings = self._fetch_api_listings()
            if listings:
                return listings
        except Exception as e:
            logger.warning(
                "InBerlinWohnen: API fetch failed (%s)",
                type(e).__name__,
            )
        soup = self.get_page(search_url)
        entries = self.extract_data(soup)
        logger.info("InBerlinWohnen: Found %d listings via HTML", len(entries))
        return entries

    def _fetch_api_listings(self):
        """Fetch listings from the inberlinwohnen.de JSON API."""
        entries = []
        try:
            # The API accepts POST with form data for filtering
            payload = {
                "action": "flavor_developer",
                "type": "search",
                "q": "",
            }
            headers = {
                **self.HEADERS,
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": "https://inberlinwohnen.de/wohnungsfinder/",
            }

            resp = requests.post(
                self.API_URL,
                data=payload,
                headers=headers,
                timeout=30,
            )

            if resp.status_code != 200:
                raise requests.RequestException(f"API returned {resp.status_code}")

            data = resp.json()

            # The API returns listings in various formats depending on version
            listings = []
            if isinstance(data, list):
                listings = data
            elif isinstance(data, dict):
                # May be nested under 'data', 'results', 'items', etc.
                for key in ("data", "results", "items", "flats", "listings"):
                    if key in data and isinstance(data[key], list):
                        listings = data[key]
                        break
                if not listings and "searchresults" in str(data).lower():
                    # Try to find any array in the response
                    for v in data.values():
                        if isinstance(v, list) and len(v) > 0:
                            listings = v
                            break

            for item in listings:
                entry = self._parse_api_listing(item)
                if entry:
                    entries.append(entry)

        except json.JSONDecodeError:
            logger.warning("InBerlinWohnen: API returned non-JSON response")
        except requests.RequestException as e:
            logger.warning(
                "InBerlinWohnen: Request failed (%s)",
                type(e).__name__,
            )

        logger.info("InBerlinWohnen: Found %d listings via API", len(entries))
        return entries

    def _parse_api_listing(self, item):
        """Parse a single listing from the API response."""
        if not isinstance(item, dict):
            return None

        # Try multiple possible field names
        title = (
            item.get("title") or item.get("headline") or
            item.get("name") or item.get("bezeichnung") or ""
        )
        address = (
            item.get("address") or item.get("strasse") or
            item.get("street") or item.get("adresse") or ""
        )
        city = item.get("city") or item.get("stadt") or item.get("ort") or ""
        if city and address and city not in address:
            address = f"{address}, {city}"

        # Rooms
        rooms = str(
            item.get("rooms") or item.get("zimmer") or
            item.get("anzahl_zimmer") or ""
        )

        # Size
        size_val = item.get("size") or item.get("flaeche") or item.get("wohnflaeche") or ""
        size = f"{size_val} m²" if size_val and "m²" not in str(size_val) else str(size_val)

        # Price
        price_val = (
            item.get("price") or item.get("rent") or
            item.get("miete") or item.get("warmmiete") or
            item.get("kaltmiete") or item.get("gesamtmiete") or ""
        )
        price = f"{price_val} €" if price_val and "€" not in str(price_val) else str(price_val)

        # URL
        url = item.get("url") or item.get("link") or item.get("href") or ""
        if url and not url.startswith("http"):
            url = "https://inberlinwohnen.de" + url

        # Company
        company = item.get("company") or item.get("vermieter") or item.get("anbieter") or ""
        company_name = self.COMPANY_NAMES.get(
            str(company).lower().replace(" ", "-"), str(company)
        )
        if company_name and title:
            title = f"[{company_name}] {title}"

        # WBS status
        wbs = item.get("wbs") or item.get("wbs_required") or item.get("wohnberechtigungsschein")
        if wbs and str(wbs).lower() not in ("false", "0", "no", "nein", ""):
            title = f"[WBS] {title}"

        # Image
        image = item.get("image") or item.get("bild") or item.get("thumbnail") or None
        if image and not str(image).startswith("http"):
            image = "https://inberlinwohnen.de" + str(image)

        # Skip entries without enough info
        if not title and not url:
            return None

        # Generate unique ID
        id_source = url or f"{title}-{address}"
        processed_id = int(
            hashlib.sha256(id_source.encode("utf-8")).hexdigest(), 16
        ) % 10**16

        return {
            "id": processed_id,
            "title": title.strip(),
            "rooms": rooms,
            "size": size,
            "price": price,
            "address": address.strip(),
            "url": url,
            "image": image,
            "crawler": self.get_name(),
        }

    # Hosts of the seven Landeseigene companies whose detail pages the
    # wohnungsfinder links out to. Each rendered listing card contains one
    # such outbound link plus labeled fields (Adresse / Zimmeranzahl /
    # Wohnfläche / Kaltmiete).
    _DETAIL_HOST = re.compile(
        r"(?:wbm\.de|stadtundland\.de|gewobag\.de|howoge\.de|"
        r"gesobau\.de|degewo\.de|berlinovo\.de)",
        re.IGNORECASE,
    )

    def extract_data(self, raw_data):
        """Parse the server-rendered wohnungsfinder listing cards.

        Each listing is rendered as a card containing labeled fields
        ("Adresse / Zimmeranzahl / Wohnfläche / Kaltmiete") and an outbound
        link to the owning company's detail page. We isolate the *minimal*
        element that carries "Zimmeranzahl" so footer/company-logo links that
        share a common ancestor with the first listing are not mistaken for
        real listings.
        """
        from bs4 import Tag

        if raw_data is None:
            return []

        # A listing card is the *minimal* container that carries both the
        # labeled fields ("Zimmeranzahl") AND an outbound company detail link.
        # Selecting on both avoids (a) the details sub-block, which has the
        # fields but no link, and (b) footer/company-logo links, which have a
        # link but no fields.
        def _is_card(el):
            if el.name not in ("div", "article", "li"):
                return False
            if "Zimmeranzahl" not in el.get_text():
                return False
            return any(
                self._DETAIL_HOST.search(str(a.get("href", "")))
                for a in el.find_all("a", href=True)
            )

        candidates = [e for e in raw_data.find_all(["div", "article", "li"]) if _is_card(e)]
        cards = [
            e for e in candidates
            if not any(child is not e and _is_card(child)
                       for child in e.find_all(["div", "article", "li"]))
        ]

        entries = []
        seen_urls = set()
        seen_fp = set()

        for card in cards:
            # Prefer a company detail link that has a real path (not a bare
            # homepage / company-logo link).
            url = ""
            for a in card.find_all("a", href=True):
                href = str(a.get("href", "")).strip()
                if not href.startswith("http") or not self._DETAIL_HOST.search(href):
                    continue
                path = urlparse(href).path.strip("/")
                if path and path.lower() != "de":
                    url = href
                    break
            if not url or url in seen_urls:
                continue

            text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
            rooms_match = re.search(
                r"Zimmeranzahl[:\s]*([\d]+(?:[,\.]\d+)?)", text
            ) or re.search(r"([\d]+(?:[,\.]\d+)?)\s*(?:Zimmer|Zi\.?)", text)
            size_match = re.search(
                r"Wohnfl\w*che[:\s]*([\d.,]+)\s*m", text
            ) or re.search(r"([\d.,]+)\s*m²", text)
            # Kaltmiete is what these companies advertise; fall back to any €.
            price_match = re.search(
                r"Kaltmiete[:\s]*([\d.,]+)\s*(?:€|EUR)", text
            ) or re.search(r"(?:Warmmiete|Gesamtmiete|Miete)[:\s]*([\d.,]+)\s*(?:€|EUR)", text) \
                or re.search(r"([\d.,]+)\s*€", text)
            addr_match = re.search(r"Adresse[:\s]*(.+?)\s*Zimmeranzahl", text)

            # A real listing card needs at least rooms or size or price.
            if not (rooms_match or size_match or price_match):
                continue

            company = self._DETAIL_HOST.search(url).group(0).replace(".de", "")
            company = self.COMPANY_NAMES.get(company, company.capitalize())
            address = addr_match.group(1).strip(" ,") if addr_match else ""
            rooms = rooms_match.group(1) if rooms_match else ""
            size = (size_match.group(1) + " m²") if size_match else ""
            price = (price_match.group(1) + " €") if price_match else ""

            title_bits = [b for b in (
                f"{rooms} Zi" if rooms else "",
                size,
                address,
            ) if b]
            title = f"[{company}] " + ", ".join(title_bits) if title_bits else f"[{company}] Wohnungsangebot"

            image = None
            img_tag = card.find("img")
            if img_tag:
                image = img_tag.get("src") or img_tag.get("data-src", "")
                if image and not str(image).startswith("http"):
                    image = "https://inberlinwohnen.de" + image

            entry = {
                "id": int(hashlib.sha256(url.encode("utf-8")).hexdigest(), 16) % 10**16,
                "image": image,
                "url": url,
                "title": title,
                "rooms": rooms,
                "price": price,
                "size": size,
                "address": address,
                "crawler": self.get_name(),
            }

            # Collapse the same physical apartment that several companies may
            # reference (same address/rooms/size/price).
            try:
                from openhouse.json_helpers import fingerprint_listing
                fp = fingerprint_listing(entry)
            except Exception:
                fp = ""
            if fp and fp in seen_fp:
                continue
            if fp:
                seen_fp.add(fp)
            seen_urls.add(url)
            entries.append(entry)

        logger.debug("InBerlinWohnen: Number of entries found: %d", len(entries))
        return entries
