"""Module with implementations of standard expose filters"""
import re
from abc import ABC, ABCMeta
from typing import List, Any

from openhouse.logging import logger


class AbstractFilter(ABC):
    """Abstract base class for filters"""

    def is_interesting(self, _expose) -> bool:
        """Return True if an expose should be included in the output, False otherwise"""
        return True


class ExposeHelper:
    """Helper functions for extracting data from expose text"""

    @staticmethod
    def _get_number(expose, field_name):
        """Extract the first numeric value from a listing field."""
        if not isinstance(expose, dict):
            return None
        value = expose.get(field_name)
        if value in (None, ""):
            return None
        number_match = re.search(r'\d+([\.,]\d+)?', str(value))
        if number_match is None:
            return None
        number = number_match[0]
        if field_name == 'price':
            number = number.replace(".", "")
        return float(number.replace(",", "."))

    @staticmethod
    def get_price(expose):
        """Extracts the price from a price text"""
        return ExposeHelper._get_number(expose, 'price')

    @staticmethod
    def get_size(expose):
        """Extracts the size from a size text"""
        return ExposeHelper._get_number(expose, 'size')

    @staticmethod
    def get_rooms(expose):
        """Extracts the number of rooms from a room text"""
        return ExposeHelper._get_number(expose, 'rooms')


class AlreadySeenFilter(AbstractFilter):
    """Filter exposes that have already been processed"""

    def __init__(self, id_watch):
        self.id_watch = id_watch

    def is_interesting(self, expose):
        """Returns true if an expose should be kept in the pipeline"""
        claim = getattr(self.id_watch, "claim_processed", None)
        if callable(claim):
            return bool(claim(expose["id"]))
        if not self.id_watch.is_processed(expose['id']):
            self.id_watch.mark_processed(expose['id'])
            return True
        return False


class ContentHashDedupFilter(AbstractFilter):
    """Reject duplicate listings discovered by different crawlers.

    Many Berlin listings are syndicated to several portals at once (the
    same flat appears on ImmoScout, Immowelt, Kleinanzeigen, and
    inberlinwohnen). Without a cross-crawler dedup step we notify the
    user 3-4 times for the same apartment.

    The fingerprint is built from normalized address + rooms + size +
    price; if those fields are all empty we fall back to the URL so we
    never collapse genuinely different entries. State is process-local
    (a Python set) so it survives a single hunt cycle but resets
    between runs — which is intentional: ``AlreadySeenFilter`` already
    handles cross-run dedup via SQLite.
    """

    def __init__(self):
        self._seen: set = set()

    def is_interesting(self, expose):
        try:
            from openhouse.json_helpers import fingerprint_listing
        except Exception:
            return True
        fingerprint = fingerprint_listing(expose if isinstance(expose, dict) else {})
        if not fingerprint:
            return True
        if fingerprint in self._seen:
            return False
        self._seen.add(fingerprint)
        return True


class MaxPriceFilter(AbstractFilter):
    """Exclude exposes above a given price"""

    def __init__(self, max_price):
        self.max_price = max_price

    def is_interesting(self, expose):
        """True if expose is below the max price"""
        price = ExposeHelper.get_price(expose)
        if price is None:
            return True
        return price <= self.max_price


class MinPriceFilter(AbstractFilter):
    """Exclude exposes below a given price"""

    def __init__(self, min_price):
        self.min_price = min_price

    def is_interesting(self, expose):
        """True if expose is above the min price"""
        price = ExposeHelper.get_price(expose)
        if price is None:
            return True
        return price >= self.min_price


class MaxSizeFilter(AbstractFilter):
    """Exclude exposes above a given size"""

    def __init__(self, max_size):
        self.max_size = max_size

    def is_interesting(self, expose):
        """True if expose is below the max size"""
        size = ExposeHelper.get_size(expose)
        if size is None:
            return True
        return size <= self.max_size


class MinSizeFilter(AbstractFilter):
    """Exclude exposes below a given size"""

    def __init__(self, min_size):
        self.min_size = min_size

    def is_interesting(self, expose):
        """True if expose is above the min size"""
        size = ExposeHelper.get_size(expose)
        if size is None:
            return True
        return size >= self.min_size


class MaxRoomsFilter(AbstractFilter):
    """Exclude exposes above a given number of rooms"""

    def __init__(self, max_rooms):
        self.max_rooms = max_rooms

    def is_interesting(self, expose):
        """True if expose is below the max number of rooms"""
        rooms = ExposeHelper.get_rooms(expose)
        if rooms is None:
            return True
        return rooms <= self.max_rooms


class MinRoomsFilter(AbstractFilter):
    """Exclude exposes below a given number of rooms"""

    def __init__(self, min_rooms):
        self.min_rooms = min_rooms

    def is_interesting(self, expose):
        """True if expose is above the min number of rooms"""
        rooms = ExposeHelper.get_rooms(expose)
        if rooms is None:
            return True
        return rooms >= self.min_rooms


class TitleFilter(AbstractFilter):
    """Exclude exposes whose titles match the provided terms"""

    def __init__(self, filtered_titles):
        self.filtered_titles = filtered_titles

    def is_interesting(self, expose):
        """True unless title matches the filtered titles"""
        combined_excludes = "(" + ")|(".join(self.filtered_titles) + ")"
        found_objects = re.search(
            combined_excludes, expose.get('title', ''), re.IGNORECASE)
        # send all non matching regex patterns
        if not found_objects:
            return True
        return False


class ExcludeSwapsFilter(AbstractFilter):
    """Exclude apartment swaps based on title/address containing swap-related keywords"""

    SWAP_PATTERNS = re.compile(
        r'tausch|wohnungstausch|tauschangebot|tauschwohnung|'
        r'wohnung\s*tausch|swap|exchange|'
        r'suche.*biete|biete.*suche|mietrabatt|studenten|nachmieter|'
        r'ringtausch|gegen\s*tausch|im\s*tausch',
        re.IGNORECASE
    )

    def __init__(self, exclude_swaps_flag: bool):
        self.exclude_swaps_flag = exclude_swaps_flag

    def is_interesting(self, expose):
        if not self.exclude_swaps_flag:
            return True
        title = expose.get('title', '')
        address = expose.get('address', '')
        combined = f"{title} {address}"
        return not bool(self.SWAP_PATTERNS.search(combined))


class CityFilter(AbstractFilter):
    """Reject listings that don't mention the target city in address or URL.

    Uses word-bounded matching (``\\bberlin\\b``) so a Munich listing
    on "Berliner Straße" or a "Berliner Bank" reference does not get
    falsely accepted. Falls back to the Berlin Ortsteil whitelist only
    when no city string is present *and* no other German city is
    mentioned in the address.
    """

    # Other German metropolitan areas — if their name shows up in an
    # address, the listing is definitely NOT Berlin no matter what other
    # signals appear.
    OTHER_GERMAN_CITIES = re.compile(
        r"\b("
        r"hamburg|münchen|munich|köln|cologne|frankfurt|stuttgart|"
        r"düsseldorf|dortmund|essen|leipzig|dresden|hannover|nürnberg|"
        r"nuernberg|bremen|duisburg|bochum|wuppertal|bielefeld|bonn|"
        r"münster|muenster|karlsruhe|mannheim|augsburg|wiesbaden|"
        r"mönchengladbach|moenchengladbach|gelsenkirchen|braunschweig|"
        r"chemnitz|kiel|aachen|halle|magdeburg|freiburg|krefeld|"
        r"lübeck|luebeck|oberhausen|erfurt|mainz|rostock|kassel|"
        r"hagen|saarbrücken|saarbruecken|potsdam"
        r")\b",
        re.IGNORECASE,
    )

    def __init__(self, target_city: str):
        self.city_lower = target_city.lower().strip()
        # Build pattern with common German address abbreviations
        city_variants = [self.city_lower]
        if self.city_lower == "munich":
            city_variants.append("münchen")
        elif self.city_lower == "münchen":
            city_variants.append("munich")
        elif self.city_lower == "cologne":
            city_variants.append("köln")
        elif self.city_lower == "köln":
            city_variants.append("cologne")
        # Word-bounded so "berlin" matches but "berliner" does not.
        self.city_pattern = re.compile(
            r"\b(?:" + '|'.join(re.escape(v) for v in city_variants) + r")\b",
            re.IGNORECASE,
        )

    def is_interesting(self, expose):
        address = expose.get('address', '')
        url = expose.get('url', '')
        title = expose.get('title', '')
        combined = f"{address} {url} {title}".lower()

        # Hard reject: any other major German city named in the listing.
        # This catches the case where a Berlin search URL surfaces a
        # cross-listed Hamburg/Köln/München unit.
        if self.city_lower == "berlin" and self.OTHER_GERMAN_CITIES.search(combined):
            return False

        # Direct city match — done.
        if self.city_pattern.search(combined):
            return True

        # No city in text — fall back to Berlin Ortsteil whitelist.
        # Requires the address field to be non-empty, otherwise we have
        # no signal to evaluate and would let cross-city listings slip
        # through (this used to be the silent hole that produced
        # spurious notifications for non-Berlin units).
        if self.city_lower == "berlin" and address:
            from openhouse.filter import DistrictFilter
            for district in DistrictFilter.BERLIN_DISTRICTS:
                # Word-bounded so "buch" doesn't match "buchholz",
                # "tegel" doesn't match "Tegelweg in Hamburg" etc.
                if re.search(r"\b" + re.escape(district) + r"\b", combined):
                    return True

        # If we get here, either the listing has an address with no
        # Berlin signal or the address is empty entirely. Reject — it
        # is safer to drop a potentially-Berlin listing than to spam
        # the user with cross-city ones.
        return False


class PPSFilter(AbstractFilter):
    """Exclude exposes above a given price per square"""

    def __init__(self, max_pps):
        self.max_pps = max_pps

    def is_interesting(self, expose):
        """True if price per square is below max price per square"""
        size = ExposeHelper.get_size(expose)
        price = ExposeHelper.get_price(expose)
        if size is None or price is None:
            return True
        pps = price / size
        return pps <= self.max_pps


class QualityGateFilter(AbstractFilter):
    """
    Reject garbage listings: empty titles, navigation items, press releases,
    corporate pages, and other non-apartment content that crawlers accidentally pick up.
    Always active — runs as the first filter in the chain.
    """

    # Patterns that indicate corporate/non-listing content
    GARBAGE_PATTERNS = re.compile(
        r'^(?:Gewobag|WBM|HOWOGE|Gesobau|degewo|Stadt und Land)\s',
        re.IGNORECASE
    )

    NON_LISTING_KEYWORDS = re.compile(
        r'(?:Onlinemagazin|Wohnberechtigungsschein\s*beantragen|Grundsteuer|'
        r'SEPA|Lastschrift|Machbarkeitsstudie|Glasfaserausbau|'
        r'Denkmalschutz|Wettbewerb|Siegerentwürfe|Schlüsselübergabe|'
        r'Spielfläche|Zahlungsverkehr|digitales Magazin|Pressemitteilung|'
        r'Mieterbeiratswahl|Ratgeber|Sprechzeiten|Rufnummer|Service-Center|'
        r'Quartier-Strom|Innovation|Digitalisierung|Startups|'
        r'Geschäftsführer|Kredit von|Berufs- und Ausbildung|'
        r'Wir bauen für|Städtisch Grün|offenen Denkmals|'
        r'Sport- und Spielfläche|Neue Regelungen|StarCraft|Podcast|'
        r'Satzung|Mitgliedschaft|Genossenschaftsanteile|Geschäftsbericht|'
        r'Vertreterversammlung|Beitrittserklärung|Jahresabschluss|'
        r'Spareinlagen|Kündigungsfrist|Nutzungsgebühr|Warteliste|'
        r'Bewerbungsformular|Datenschutzerklärung|Impressum|'
        r'Cookie|Newsletter|Stellenangebot|Karriere|Jobs|'
        # Service / non-apartment ads (Kleinanzeigen junk)
        r'Umzug|Umzugsservice|Möbeltaxi|Möbeltransport|Möbelspedition|'
        r'Entrümpel|Sperrmüll|Entrümpelung|Haushaltsauflösung|'
        r'Lagercontainer|Seecontainer|\bContainer\b|Lagerbox|'
        r'Reinigungsservice|Reinigungsfirma|Putzhilfe|Gebäudereinigung|'
        r'Handwerker|Renovierungsarbeiten|Malerarbeiten|Elektroinstallation|'
        r'Transporter|Kleintransporter|Anhänger\s*zu\s*vermieten|'
        r'Umzugskartons|Umzugshelfer|Umzugsunternehmen|'
        r'Grundstück zu verkaufen|Grundstück\s*\d|Baugrundstück|'
        r'Gewerbeimmobilie|Bürofläche|Lagerfläche|Werkstatt zu mieten|'
        r'Garage\s*(?:zu\s*vermieten|mieten|kaufen|\d)|Stellplatz\s*(?:zu|\d)|'
        r'Parkplatz\s*(?:zu|mieten|\d))',
        re.IGNORECASE
    )

    def is_interesting(self, expose):
        title = expose.get('title', '').strip()
        url = expose.get('url', '')

        # Reject empty or very short titles (< 5 chars)
        if len(title) < 5:
            return False

        # Reject if title is just a company name
        if self.GARBAGE_PATTERNS.match(title):
            return False

        # Reject corporate/PR content
        if self.NON_LISTING_KEYWORDS.search(title):
            return False

        # Reject if no URL at all
        if not url:
            return False

        return True


class WBSFilter(AbstractFilter):
    """Filter listings based on WBS (Wohnberechtigungsschein) requirement.
    When exclude_wbs=True, reject listings that require WBS.
    When exclude_wbs=False (include only WBS), reject listings that don't mention WBS.
    """

    WBS_PATTERN = re.compile(
        r'WBS|Wohnberechtigungsschein|§\s*\d+\s*Schein|Paragraf|'
        r'mit\s+Berechtigungsschein|WBS\s*erforderlich',
        re.IGNORECASE
    )

    def __init__(self, mode: str):
        # mode: 'exclude' = reject WBS listings, 'only' = only WBS listings
        self.mode = mode

    def is_interesting(self, expose):
        title = expose.get('title', '')
        address = expose.get('address', '')
        combined = f"{title} {address}"
        has_wbs = bool(self.WBS_PATTERN.search(combined))

        if self.mode == 'exclude':
            return not has_wbs
        elif self.mode == 'only':
            return has_wbs
        return True


class DistrictFilter(AbstractFilter):
    """Filter listings by preferred Berlin districts (Bezirke).
    Only passes listings whose address/title mentions one of the preferred districts.
    """

    # All 12 Berlin Bezirke + a comprehensive list of Ortsteile.
    # Listings from cooperatives often only mention an Ortsteil
    # (e.g. "Mariendorf", "Lübars") with no "Berlin" suffix, so the
    # CityFilter relies on this set to avoid dropping valid matches.
    BERLIN_DISTRICTS = {
        # Bezirke
        'mitte', 'friedrichshain', 'kreuzberg', 'pankow', 'prenzlauer berg',
        'charlottenburg', 'wilmersdorf', 'spandau', 'steglitz', 'zehlendorf',
        'tempelhof', 'schöneberg', 'neukölln', 'treptow', 'köpenick',
        'marzahn', 'hellersdorf', 'lichtenberg', 'reinickendorf',
        # Inner-city Ortsteile
        'wedding', 'moabit', 'tiergarten', 'gesundbrunnen', 'hansaviertel',
        'friedrichshagen', 'adlershof', 'karlshorst', 'rummelsburg',
        'weißensee', 'hohenschönhausen', 'alt-hohenschönhausen',
        'neu-hohenschönhausen', 'karow', 'buch', 'französisch buchholz',
        'niederschönhausen', 'blankenburg', 'blankenfelde', 'rosenthal',
        'wilhelmsruh',
        # Tempelhof / Schöneberg / Neukölln / Steglitz Ortsteile
        'mariendorf', 'marienfelde', 'lichtenrade', 'britz', 'buckow',
        'rudow', 'gropiusstadt', 'lankwitz', 'lichterfelde',
        'lichterfelde-ost', 'lichterfelde-west', 'friedenau',
        # Reinickendorf / Pankow / Spandau Ortsteile
        'lübars', 'frohnau', 'hermsdorf', 'wittenau', 'tegel',
        'borsigwalde', 'heiligensee', 'konradshöhe', 'waidmannslust',
        'märkisches viertel', 'staaken', 'kladow', 'gatow', 'haselhorst',
        'siemensstadt', 'wilhelmstadt', 'falkenhagener feld',
        'hakenfelde',
        # Treptow-Köpenick / Marzahn-Hellersdorf / Lichtenberg Ortsteile
        'altglienicke', 'baumschulenweg', 'bohnsdorf', 'grünau',
        'müggelheim', 'rahnsdorf', 'schmöckwitz', 'plänterwald',
        'oberschöneweide', 'niederschöneweide', 'johannisthal',
        'kaulsdorf', 'mahlsdorf', 'biesdorf', 'falkenberg', 'malchow',
        'wartenberg', 'fennpfuhl', 'friedrichsfelde', 'alt-treptow',
    }

    def __init__(self, preferred_districts: list):
        self.preferred = [d.lower().strip() for d in preferred_districts if d]

    def is_interesting(self, expose):
        if not self.preferred:
            return True
        address = expose.get('address', '').lower()
        title = expose.get('title', '').lower()
        url = expose.get('url', '').lower()
        combined = f"{address} {title} {url}"

        return any(district in combined for district in self.preferred)


class FilterBuilder:
    """Construct a filter chain"""
    filters: List[AbstractFilter]

    def __init__(self):
        self.filters = []

    def _append_filter_if_not_empty(self, filter_class: ABCMeta, filter_config: Any):
        """Appends a filter to the list if its configuration is set"""
        if not filter_config:
            return
        self.filters.append(filter_class(filter_config))

    def read_config(self, config):
        """Adds filters from a config dictionary"""
        self._append_filter_if_not_empty(TitleFilter, config.excluded_titles())
        self._append_filter_if_not_empty(MinPriceFilter, config.min_price())
        self._append_filter_if_not_empty(MaxPriceFilter, config.max_price())
        self._append_filter_if_not_empty(MinSizeFilter, config.min_size())
        self._append_filter_if_not_empty(MaxSizeFilter, config.max_size())
        self._append_filter_if_not_empty(MinRoomsFilter, config.min_rooms())
        self._append_filter_if_not_empty(MaxRoomsFilter, config.max_rooms())
        self._append_filter_if_not_empty(
            PPSFilter, config.max_price_per_square())
        
        if config.exclude_swaps():
            self.filters.append(ExcludeSwapsFilter(True))

        # City filter — reject listings from other cities
        target_city = config.target_city()
        if target_city:
            self.filters.append(CityFilter(target_city))

        # WBS filter
        wbs_mode = None
        if hasattr(config, '_get_filter_config'):
            wbs_mode = config._get_filter_config('wbs_filter')
        elif hasattr(config, 'get'):
            filters_cfg = config.get('filters', {}) or {}
            wbs_mode = filters_cfg.get('wbs_filter')
        if wbs_mode and wbs_mode in ('exclude', 'only'):
            self.filters.append(WBSFilter(wbs_mode))

        # District filter
        preferred_districts = None
        if hasattr(config, '_get_filter_config'):
            preferred_districts = config._get_filter_config('preferred_districts')
        elif hasattr(config, 'get'):
            filters_cfg = config.get('filters', {}) or {}
            preferred_districts = filters_cfg.get('preferred_districts')
        if preferred_districts and isinstance(preferred_districts, list):
            self.filters.append(DistrictFilter(preferred_districts))

        # Quality gate — always active, rejects garbage listings
        self.filters.insert(0, QualityGateFilter())

        return self

    def filter_already_seen(self, id_watch):
        """Filter exposes that have already been seen"""
        self.filters.append(ContentHashDedupFilter())
        # Persist the ID only after content dedup accepts the listing.
        self.filters.append(AlreadySeenFilter(id_watch))
        return self

    def build(self):
        """Return the compiled filter"""
        return Filter(self.filters)


class Filter:
    """Abstract filter object"""

    filters: List[AbstractFilter]

    def __init__(self, filters: List[AbstractFilter]):
        self.filters = filters

    def is_interesting_expose(self, expose):
        """Apply all filters to this expose"""
        for filter_ in self.filters:
            try:
                if not filter_.is_interesting(expose):
                    return False
            except Exception as exc:
                logger.warning(
                    "Filter %s failed for expose id=%s title=%r: %s",
                    type(filter_).__name__,
                    expose.get("id") if isinstance(expose, dict) else None,
                    expose.get("title") if isinstance(expose, dict) else expose,
                    exc,
                    exc_info=True,
                )
                return False
        return True

    def filter(self, exposes):
        """Apply all filters to every expose in the list"""
        return filter(self.is_interesting_expose, exposes)

    @staticmethod
    def builder():
        """Return a new filter builder"""
        return FilterBuilder()
