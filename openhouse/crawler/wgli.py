"""Expose crawler for WGLi (Wohnungsgenossenschaft Lichtenberg eG)

One of Berlin's largest housing cooperatives with ~10,000 units,
primarily in Lichtenberg, Marzahn-Hellersdorf, and surrounding areas.
"""
import re
import hashlib
from bs4 import BeautifulSoup, Tag
from openhouse.logging import logger
from openhouse.abstract_crawler import Crawler


class WGLi(Crawler):
    """Implementation of Crawler interface for WGLi"""

    URL_PATTERN = re.compile(r'https://www\.wgli\.de')

    def __init__(self, config):
        super().__init__(config)
        self.config = config

    def extract_data(self, raw_data: BeautifulSoup):
        """Extracts all exposes from WGLi listing page"""
        entries = []

        # WGLi uses various listing card structures
        listings = raw_data.find_all(
            "div", class_=re.compile(
                r'wohnung|listing|immo|result|angebot|teaser|card', re.I
            )
        )
        if not listings:
            listings = raw_data.find_all("article")
        if not listings:
            listings = raw_data.find_all(
                "a", href=re.compile(r'/wohnungsangebote/.*detail|/wohnung/')
            )

        seen_urls = set()
        for listing in listings:
            if not isinstance(listing, Tag):
                continue

            link = listing.find("a", href=True) if listing.name != 'a' else listing
            if not link:
                continue
            url = link.get('href', '')
            if not url or url in seen_urls:
                continue
            if not url.startswith('http'):
                url = 'https://www.wgli.de' + url
            seen_urls.add(url)

            text = listing.get_text(separator=' ', strip=True)

            title = ''
            title_el = listing.find(re.compile(r'h[2-5]'))
            if title_el:
                title = title_el.get_text(strip=True)
            if not title:
                # Try strong or span with class containing title
                title_el = listing.find(
                    class_=re.compile(r'title|headline|heading', re.I)
                )
                if title_el:
                    title = title_el.get_text(strip=True)
            if not title:
                title = 'WGLi Listing'

            rooms = ''
            rooms_match = re.search(
                r'(\d+(?:[,\.]\d+)?)\s*(?:Zimmer|Zi\.?|Raum|Räume)', text
            )
            if rooms_match:
                rooms = rooms_match.group(1)

            size = ''
            size_match = re.search(r'([\d,\.]+)\s*m²', text)
            if size_match:
                size = size_match.group(1) + ' m²'

            price = ''
            # Try Warmmiete/Kaltmiete first
            price_match = re.search(
                r'(?:Warmmiete|Kaltmiete|Miete|Nettokaltmiete)'
                r'[:\s]*([\d,\.]+)\s*€', text
            )
            if price_match:
                price = price_match.group(1) + ' €'
            else:
                price_match = re.search(r'([\d,\.]+)\s*€', text)
                if price_match:
                    price = price_match.group(1) + ' €'

            address = ''
            addr_el = listing.find(
                class_=re.compile(r'address|strasse|location|street|adresse', re.I)
            )
            if addr_el:
                address = addr_el.get_text(strip=True)
            if not address:
                # Try to find address pattern in text
                addr_match = re.search(
                    r'(\w+(?:straße|str\.|weg|platz|allee|damm|ring|ufer|zeile)'
                    r'\s*\d+[a-zA-Z]?(?:\s*,\s*\d{5}\s*\w+)?)',
                    text, re.IGNORECASE
                )
                if addr_match:
                    address = addr_match.group(1)

            image = None
            img_tag = listing.find('img')
            if img_tag:
                image = img_tag.get('src') or img_tag.get('data-src', '')
                if image and not image.startswith('http'):
                    image = 'https://www.wgli.de' + image

            # Skip listings without meaningful data
            if not price and not size and not rooms:
                continue

            ad_id = url.rstrip('/').split('/')[-1] or url
            processed_id = int(
                hashlib.sha256(ad_id.encode('utf-8')).hexdigest(), 16
            ) % 10**16

            entries.append({
                'id': processed_id,
                'image': image,
                'url': url,
                'title': title,
                'rooms': rooms,
                'price': price,
                'size': size,
                'address': address,
                'crawler': self.get_name(),
            })

        logger.debug('WGLi: Number of entries found: %d', len(entries))
        return entries
