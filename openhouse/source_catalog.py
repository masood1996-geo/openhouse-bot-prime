"""Curated apartment source catalogs.

The Berlin catalog keeps normal crawl seeds separate from community feeds.
Authenticated social groups are excluded; public swap boards and Telegram web
archives are only included when the caller opts into the ``community`` scope.
"""
from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class BerlinSource:
    """A web source that can be used as a crawl seed.

    ``poll_interval`` is the minimum number of seconds the Hunter should
    wait between visits to this URL. It defaults to 0 so existing
    behavior is preserved; callers that respect tiered polling can read
    it and skip the URL when it is too recent.
    """

    name: str
    url: str
    category: str
    priority: str = "medium"
    friction: str = "normal"
    mode: str = "listing"
    poll_interval: int = 0


BERLIN_SOURCES = [
    # Existing high-signal sources and native crawler targets.
    BerlinSource("InBerlinWohnen", "https://inberlinwohnen.de/wohnungsfinder/", "municipal", "core"),
    BerlinSource("Gewobag", "https://www.gewobag.de/fuer-mietinteressentinnen/mietangebote/wohnung/", "municipal", "core"),
    BerlinSource("HOWOGE", "https://www.howoge.de/immobiliensuche/wohnungssuche.html", "municipal", "core"),
    BerlinSource("WBM", "https://www.wbm.de/wohnungen-berlin/angebote/", "municipal", "core"),
    BerlinSource("STADT UND LAND", "https://www.stadtundland.de/wohnungssuche", "municipal", "core"),
    BerlinSource("GESOBAU", "https://www.gesobau.de/mieten/wohnungssuche/", "municipal", "core"),
    BerlinSource("Degewo", "https://immosuche.degewo.de/", "municipal", "core"),
    BerlinSource(
        "Vonovia",
        "https://www.vonovia.de/zuhause-finden/immobilien?rentType=miete&city=Berlin&immoType=wohnung",
        "corporate",
        "core",
    ),
    BerlinSource("Deutsche Wohnen", "https://www.deutsche-wohnen.com/mieten/wohnungssuche", "corporate", "core"),
    BerlinSource("Berlinovo", "https://www.berlinovo.de/en/apartment", "corporate", "core"),
    BerlinSource("WGLi", "https://www.wgli.de/wohnungssuche/", "cooperative", "core"),
    # BBG only runs an application-interest form ("Mein Wohnungswunsch"); it
    # publishes no public vacancy list, so it is marked intake-only and skipped.
    BerlinSource("BBG", "https://www.bbg-eg.de/wohnen/mein-wohnungswunsch/", "cooperative", "core", mode="intake"),
    BerlinSource("1892", "https://www.1892.de/wohnen/wohnungsangebote/", "cooperative", "core"),
    BerlinSource("Charlotte 1907", "https://www.charlotte1907.de/wohnungssuche/", "cooperative", "core"),
    BerlinSource("Wunderflats", "https://www.wunderflats.com/en/furnished-apartments/berlin", "furnished", "core", "browser"),
    BerlinSource("HousingAnywhere", "https://www.housinganywhere.com/s/Berlin--Germany", "furnished", "core", "browser"),

    # General portals and aggregators from the Berlin research files.
    BerlinSource("meinestadt", "https://www.meinestadt.de/de/immobilien/10178-berlin/mietwohnungen", "portal", "high"),
    BerlinSource("Wohnungsboerse", "https://www.wohnungsboerse.net/berlin/mietwohnungen", "portal", "high"),
    BerlinSource("Immobilien.de", "https://www.immobilien.de/mieten/wohnung/berlin/", "portal", "high"),
    BerlinSource("Rentola", "https://rentola.de/mieten/wohnung/berlin", "portal", "high"),
    BerlinSource("Immobilo", "https://www.immobilo.de/mieten/wohnung/berlin", "portal", "high"),
    BerlinSource("Immosuchmaschine", "https://www.immosuchmaschine.de/b/berlin/wohnung-mieten", "portal", "high"),
    BerlinSource(
        "Properstar",
        "https://www.properstar.de/search?placeId=ChIJPZZuaP9NqEcR8dW1xwFRwRA&pt=Apartment&tt=Rent",
        "portal",
        "medium",
    ),
    BerlinSource(
        "Immopool",
        "https://www.immopool.de/ASP/Start.asp?Art=Immobilie&ExURL=%2FASP%2FImmoSelDirekt.asp%3FGrpO%3D2%26GeoSL%3D004011000000000000&Ort=Berlin&PoolNr=2&Typ=Wohnung&lang=de",
        "portal",
        "medium",
    ),
    BerlinSource("JustImmobilien", "https://www.justimmobilien.de/immobilien/mietwohnung/berlin", "portal", "medium"),
    BerlinSource("Wohnungsmarkt24", "https://www.wohnungsmarkt24.de/berlin/mietwohnungen", "portal", "medium"),
    BerlinSource("Markt.de", "https://www.markt.de/berlin/immobilien/", "portal", "medium"),
    BerlinSource("KIP Berlin", "https://www.kip.net/berlin/mieten/wohnungen/1", "portal", "medium"),
    BerlinSource("Wohnungssuche Berlin", "https://www.wohnungssuche-berlin.net", "portal", "medium"),
    BerlinSource("Quoka", "https://www.quoka.de/immobilien/berlin/wohnungen-mieten", "portal", "low"),
    BerlinSource("Kalaydo", "https://www.kalaydo.de/immobilien/wohnungen/berlin/", "portal", "low"),
    BerlinSource("Trovit", "https://immobilien.trovit.de/mieten-nachmieter-gesucht-berlin", "portal", "low"),

    # WBS and public-information surfaces that often expose listing links.
    BerlinSource("WBS Wohnung", "https://cms.wbs-wohnung.de/berlin", "wbs", "high"),
    BerlinSource("meinestadt WBS", "https://www.meinestadt.de/berlin/immobilien/wohnberechtigungsschein", "wbs", "medium"),
    BerlinSource("Berlin.de Wohnen", "https://www.berlin.de/wohnen/", "wbs", "medium"),

    # Furnished, expat, and medium-term platforms.
    BerlinSource("Spotahome", "https://www.spotahome.com/s/berlin", "furnished", "high", "browser"),
    BerlinSource("Nestpick", "https://www.nestpick.com/berlin/", "furnished", "high", "browser"),
    BerlinSource("TheHomeLike / Spacest", "https://www.thehomelike.com/furnished-apartments/berlin/", "furnished", "high", "browser"),
    BerlinSource("Blueground", "https://www.theblueground.com/furnished-apartments-berlin-de", "furnished", "high", "browser"),
    BerlinSource("Spacest", "https://spacest.com/rent-listings/germany/berlin/apartments", "furnished", "high", "browser"),
    BerlinSource("Farawayhome", "https://www.farawayhome.com/en/berlin/furnished-apartments", "furnished", "medium"),
    BerlinSource("Urban Ground", "https://urbanground.de/de-DE/wohnung-mieten-berlin", "furnished", "medium", "browser"),
    BerlinSource("Habyt", "https://www.habyt.com/room/germany/berlin", "furnished", "medium", "browser"),
    BerlinSource("coming home", "https://www.coming-home.com/en/living/berlin", "furnished", "medium"),
    BerlinSource("HomeCompany", "https://www.homecompany.de/en/agenturen/berlin/", "furnished", "medium"),
    BerlinSource("Urban Base", "https://urban-base.eu/en/berlin/", "furnished", "medium"),
    BerlinSource("Zimmerei", "https://zimmerei.apartments/en/rent-apartment-berlin/", "furnished", "medium"),
    BerlinSource("Home in Berlin", "https://home-in-berlin.de/en/", "furnished", "medium"),
    BerlinSource("Uniplaces", "https://www.uniplaces.com/accommodation/berlin", "furnished", "medium", "browser"),
    BerlinSource("Flatio", "https://www.flatio.com/furnished-apartments-for-rent-berlin", "furnished", "medium", "browser"),
    BerlinSource("tempoFLAT", "https://www.tempoflat.de/furnished-apartments/berlin/", "furnished", "low"),
    BerlinSource("Crocodilian", "https://crocodilian.de/rent-apartments-berlin/", "furnished", "low"),
    BerlinSource("Berlinisflat", "https://berlinisflat.com/for-tenants", "furnished", "low"),
    BerlinSource("Amicie", "https://www.amicie.com/berlin", "furnished", "low"),
    BerlinSource("Roomster", "https://www.roomster.com/search?location=Berlin,%20Germany", "furnished", "low", "browser"),
    BerlinSource("Arbio", "https://app.arbio.com/?guests_count=1&city=Berlin&country=Germany", "furnished", "low", "browser"),

    # Student, shared-flat, and coliving sources.
    BerlinSource("Die WG Boerse", "https://www.die-wg-boerse.de/wg-in-berlin.html", "shared", "medium"),
    BerlinSource("Studentendorf", "https://www.studentendorf.berlin/de/wg-zimmer/", "student", "medium"),
    BerlinSource("Studierendenwerk", "https://www.stw.berlin/wohnen/wohnheimbewerbung/", "student", "medium", mode="intake"),
    BerlinSource("Neon Wood Berlin", "https://neonwood.com/student-housing-berlin/", "student", "medium", "browser"),
    BerlinSource("THE FIZZ Berlin", "https://www.the-fizz.com/studentenwohnheim/berlin-city/", "student", "medium", "browser"),
    BerlinSource("Yugo Berlin", "https://yugo.com/de-de/global/germany/berlin/studyo-tierpark/rooms", "student", "medium", "browser"),
    BerlinSource(
        "TU Berlin Housing Platform",
        "https://www.tu.berlin/en/international/getting-started-at-tu-berlin/housing/housing-platform",
        "student",
        "low",
    ),
    BerlinSource("RB Wohnungen", "https://www.rb-wohnungen.de/", "accessible", "low"),
    BerlinSource("Expatrio Accommodation", "https://www.expatrio.com/accommodation", "student", "low", "browser"),
    BerlinSource("Studenten WG", "https://www.studenten-wg.de/wg-zimmer/berlin", "student", "low"),
    BerlinSource("MyWohnheim", "https://www.mywohnheim.de/berlin", "student", "low"),
    BerlinSource("Heyroom", "https://www.heyroom.app", "shared", "low", "browser"),

    # Cooperatives and housing associations. Many have low volume, but low volume
    # is exactly where quick, polite polling can beat the crowded portals.
    BerlinSource("Neues Berlin", "https://www.neues-berlin.de/wohnen/wohnungsangebote", "cooperative", "high"),
    BerlinSource("Koepenick Nord", "https://www.koepenick-nord.de/wohnungsangebote.html", "cooperative", "high"),
    BerlinSource("EVM Berlin", "https://www.evmberlin.de/wohnungssuche/", "cooperative", "medium", mode="intake"),
    BerlinSource("BWV Berlin", "https://www.bwv-berlin.de/angebote/", "cooperative", "high"),
    BerlinSource("BG IDEAL", "https://bg-ideal.de/bg-wohnen/mietangebote/", "cooperative", "medium"),
    BerlinSource("Treptow Nord", "https://www.wbg-treptow-nord.de/wohnungsangebote/", "cooperative", "high"),
    BerlinSource("BWV zu Koepenick", "https://www.bwv-zk.de/wohnen-bauen/vermietungsangebote.html", "cooperative", "medium"),
    BerlinSource("EWG Pankow", "https://www.ewg-pankow.de/wohnen/", "cooperative", "medium"),
    BerlinSource("WG Wuhletal", "https://www.wg-wuhletal.de/wohnungsangebote/", "cooperative", "medium"),
    BerlinSource("Wohnungsbau-Verein Neukoelln", "https://www.wbv-neukoelln.de/aus-den-wohnanlagen-details/freie-wohnungen-mit-wbs-in-mariendorf-2.html", "cooperative", "medium"),
    BerlinSource("GEWIWO", "https://www.gewiwo.de/wohnen/", "cooperative", "medium", mode="intake"),
    BerlinSource("Berolina", "https://www.wbgberolina.de", "cooperative", "medium"),
    BerlinSource("Solidaritaet", "https://www.wg-solidaritaet.de", "cooperative", "medium"),
    BerlinSource("DPF", "https://www.dpfonline.de", "cooperative", "medium"),
    BerlinSource("WBG Friedrichshain", "https://www.wbg-friedrichshain.de/", "cooperative", "medium"),
    BerlinSource("Pankower Wohnen", "https://www.pankow-wohnen.de/", "cooperative", "medium"),
    BerlinSource("GBH Hellersdorf", "https://www.gbh-hellersdorf.de/wohnen/wohnungssuche/", "cooperative", "medium"),
    BerlinSource("GSG Berlin", "https://www.gsg-berlin.de/wohnungssuche/", "cooperative", "medium"),
    BerlinSource("Eintracht 1902", "https://www.eintracht-1902.de/wohnungsangebote/", "cooperative", "medium"),
    BerlinSource("Familienheim", "https://www.familienheim-eg.de/wohnungsangebote", "cooperative", "medium"),
    BerlinSource("Koepenicker WG", "https://www.koepenicker-wg.de/", "cooperative", "low"),
    BerlinSource("Gruene Mitte", "https://www.wbg-gruene-mitte.de/", "cooperative", "low"),
    BerlinSource("Kaufmannsgenossenschaft", "https://www.kg-berlin.de/wohnen/", "cooperative", "low"),
    BerlinSource("Volksheim", "https://www.volksheim-eg.de/", "cooperative", "low"),
    BerlinSource("Spandauer WG", "https://www.swg-spandau.de/", "cooperative", "low"),
    BerlinSource("Lusatia", "https://www.lusatia-eg.de/", "cooperative", "low"),
    BerlinSource("Charlottenburger Bauverein", "https://www.cbv-berlin.de/", "cooperative", "low"),
    BerlinSource("SG Blankenfelde", "https://www.sg-blankenfelde.de/", "cooperative", "low"),
    BerlinSource("BauGen Berlin", "https://www.baugen-berlin.de/", "cooperative", "low"),
    BerlinSource("Berliner Siedlungsgenossenschaft", "https://www.bsg-eg.de/", "cooperative", "low"),
    BerlinSource("VORWAERTS", "https://www.wg-vorwaerts.de/leben-und-wohnen/wohnungsangebote/", "cooperative", "low"),
    BerlinSource("WG Weissensee", "https://wg-weissensee.de/rund-ums-wohnen/wohnungsangebote/", "cooperative", "low"),
    BerlinSource("WBG Amtsfeld", "https://www.wbg-amtsfeld.de/wohnungsangebote/", "cooperative", "medium"),
    BerlinSource("Nord Ost 77", "https://nordost77.de/wohnungsangebote/", "cooperative", "medium"),
    BerlinSource("FriedrichsHeim", "https://www.friedrichsheim-eg.de/wohnungsangebote/", "cooperative", "medium"),
    BerlinSource("WG Merkur", "https://wg-merkur.de/interessenten/", "cooperative", "low", mode="intake"),
    BerlinSource("Neues Wohnen Hellersdorf", "https://www.neues-wohnen-hellersdorf.de/freie-wohnungen/", "cooperative", "low"),
    BerlinSource("Vaterlaendischer Bauverein", "https://www.vbveg.de/wohnungs-gewerbe-angebote.html", "cooperative", "low"),
    BerlinSource("Vaterland", "https://www.bg-vaterland.de/index.php?id=31", "cooperative", "low"),
    BerlinSource("Freie Scholle", "https://www.freiescholle.de/service/wohnungsangebote/", "cooperative", "low"),
    BerlinSource("Maerkische Scholle", "https://www.maerkische-scholle.de/wohnungsangebote.html", "cooperative", "low"),

    # Private landlords and corporate inventory.
    BerlinSource("Berliner Wohnen", "https://www.berliner-wohnen.de/", "corporate", "high"),
    BerlinSource("LEG", "https://www.leg-wohnen.de/wohnen/wohnungssuche?ort=Berlin", "corporate", "high"),
    BerlinSource("Akelius", "https://www.akelius.com/de/germany/berlin/apartments/", "corporate", "medium", "browser"),
    BerlinSource("TAG", "https://www.tag-ag.com/wohnungssuche/", "corporate", "medium"),
    BerlinSource("Grand City Property", "https://www.grandcityproperty.de/wohnungssuche?stadt=Berlin", "corporate", "medium", "browser"),
    BerlinSource("BUWOG", "https://www.buwog.com/de/mietobjekte?location=Berlin", "corporate", "medium", "browser"),
    BerlinSource("ADO", "https://www.ado-immobilien.de/wohnung-mieten/berlin", "corporate", "low"),
    BerlinSource("CONWERT", "https://www.conwert.at/immobilien/suche/1/1/0/Berlin", "corporate", "low"),

    # Community and swap inventory. These are useful in Berlin, but noisy enough
    # to require explicit opt-in via the community source scope.
    BerlinSource("Tauschwohnung.com", "https://www.tauschwohnung.com/berlin", "swap", "community", "browser"),
    BerlinSource("Wohnungsswap.de", "https://www.wohnungsswap.de/i/berlin", "swap", "community", "browser"),
    BerlinSource("immomessengerberlin", "https://t.me/s/immomessengerberlin", "telegram", "community", "feed"),
    BerlinSource("Hot Wohnung Berlin", "https://t.me/s/hot_wohnung_berlin", "telegram", "community", "feed"),
    BerlinSource("r/BerlinFlats", "https://www.reddit.com/r/BerlinFlats/", "social", "community", "feed"),

    # Agent and broker inventory, kept for expanded discovery only.
    BerlinSource("AltoVita", "https://www.altovita.com/corporate-housing/berlin", "agent", "low"),
    BerlinSource("Engel Volkers", "https://www.engelvoelkers.com/de/de/immobilien/res/mieten/wohnung/berlin", "agent", "low"),
    BerlinSource("REMAX", "https://www.remax.de/de/immobilien/wohnung/miete/berlin", "agent", "low"),
    BerlinSource("Century 21", "https://century21.de/immobilien/berlin-wohnung-mieten", "agent", "low"),
    BerlinSource("ZIEGERT", "https://ziegert-immobilien.com/de/immobiliensuche/", "agent", "low"),

    # Sources surfaced by the May 2026 research docs but missing from the
    # previous catalog. Many of these only publish a handful of units, so
    # they are tagged with longer poll intervals when known.
    BerlinSource(
        "Heimstaden",
        "https://www.heimstaden.com/de/wohnungssuche/",
        "corporate",
        "medium",
        "browser",
        poll_interval=1800,
    ),
    BerlinSource(
        "Sonder Berlin",
        "https://www.sonder.com/destinations/berlin",
        "furnished",
        "low",
        "browser",
        poll_interval=3600,
    ),
    BerlinSource(
        "Zeus Living Berlin",
        "https://www.zeusliving.com/berlin",
        "furnished",
        "low",
        "browser",
        poll_interval=3600,
    ),
    BerlinSource(
        "Wohnist",
        "https://wohnist.de/berlin",
        "portal",
        "low",
        poll_interval=900,
    ),
    BerlinSource(
        "Joul",
        "https://www.joul.com/berlin",
        "portal",
        "low",
        poll_interval=1800,
    ),
    BerlinSource(
        "LAF Wohnungssuche",
        "https://www.berlin.de/laf/wohnen/wohnungssuche/",
        "wbs",
        "medium",
        poll_interval=3600,
    ),
    BerlinSource(
        "Studierendenwerk Wohnen",
        "https://www.studierendenwerk-berlin.de/wohnen/",
        "student",
        "medium",
        mode="intake",
        poll_interval=3600,
    ),
    BerlinSource(
        "NGB Living",
        "https://ngb-living.de/flats/",
        "furnished",
        "low",
        poll_interval=1800,
    ),
    BerlinSource(
        "Mieten in Berlin (Telegram)",
        "https://t.me/s/WohnenInBerlinMiete",
        "telegram",
        "community",
        "feed",
        poll_interval=900,
    ),
    BerlinSource(
        "Immobilien in Berlin (Telegram)",
        "https://t.me/s/immobilienberlin",
        "telegram",
        "community",
        "feed",
        poll_interval=900,
    ),
    BerlinSource(
        "r/BerlinHousing",
        "https://www.reddit.com/r/BerlinHousing/new/.rss",
        "social",
        "community",
        "feed",
        poll_interval=900,
    ),
    BerlinSource(
        "Wohnberechtigungsschein berlin.de",
        "https://www.berlin.de/wohnen/wohnungssuche/",
        "wbs",
        "medium",
        poll_interval=3600,
    ),
]


_SCOPE_PRIORITIES = {
    "core": {"core"},
    "priority": {"core", "high", "medium"},
    "expanded": {"core", "high", "medium", "low"},
    "community": {"core", "high", "medium", "low", "community"},
}


def berlin_sources(scope: str = "priority") -> List[BerlinSource]:
    """Return curated Berlin sources for a crawl scope.

    core: only native/stable sources that were already seeded before this catalog
    priority: core plus higher-value sources from the research docs
    expanded: everything crawlable, including low-volume and broker pages
    community: expanded plus public swap boards, Telegram archives, and Reddit
    """
    allowed_priorities = _SCOPE_PRIORITIES.get((scope or "priority").lower())
    if allowed_priorities is None:
        allowed_priorities = _SCOPE_PRIORITIES["priority"]
    return [source for source in BERLIN_SOURCES if source.priority in allowed_priorities]


# Source modes that never expose a public vacancy list to scrape: pure
# application-interest forms and enrollment-gated student housing
# (Studierendenwerk/Studentenwerk). They are kept in the catalog for reference
# but excluded from the crawl URL list so we don't waste cycles / spam 404s.
_NON_LISTING_MODES = {"intake"}


def berlin_source_urls(scope: str = "priority") -> List[str]:
    """Return deduplicated Berlin source URLs for the requested scope.

    Intake-only / enrollment-gated sources (``mode="intake"``) are skipped:
    they publish no public listings, so crawling them only produces 404s.
    """
    urls = []
    seen = set()
    for source in berlin_sources(scope):
        if source.mode in _NON_LISTING_MODES:
            continue
        if source.url not in seen:
            seen.add(source.url)
            urls.append(source.url)
    return urls


def source_stats(scope: str = "priority") -> Dict[str, object]:
    """Return small stats for discovery logging and tests."""
    categories: Dict[str, int] = {}
    for source in berlin_sources(scope):
        categories[source.category] = categories.get(source.category, 0) + 1
    return {"total": len(berlin_sources(scope)), "categories": categories}
