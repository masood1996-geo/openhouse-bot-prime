"""Expose crawler for Deutsche Wohnen (now part of Vonovia group)"""
import re
import hashlib
from bs4 import BeautifulSoup, Tag
from openhouse.logging import logger
from openhouse.abstract_crawler import Crawler


class DeutscheWohnen(Crawler):
    """Implementation of Crawler interface for Deutsche Wohnen"""

    URL_PATTERN = re.compile(r'https://www\.deutsche-wohnen\.com')

    def __init__(self, config):
        super().__init__(config)
        self.config = config

    def get_results(self, search_url, max_pages=None):
        """Use headless Chrome for Deutsche Wohnen (JS-rendered)."""
        from openhouse.chrome_wrapper import get_chrome_driver
        driver = None
        try:
            driver = get_chrome_driver(driver_arguments=None)
            soup = self.get_soup_from_url(search_url, driver=driver)
            return self.extract_data(soup)
        except Exception as e:
            logger.warning(
                "DeutscheWohnen: Headless crawl failed (%s)",
                type(e).__name__,
            )
            raise
        finally:
            if driver:
                driver.quit()

    def extract_data(self, raw_data: BeautifulSoup):
        entries = []
        listings = raw_data.find_all(
            "div", class_=re.compile(r'result|listing|property|immo|card|teaser', re.I)
        )
        if not listings:
            listings = raw_data.find_all("article")
        if not listings:
            listings = raw_data.find_all("a", href=re.compile(r'/mieten/|/wohnung|/expose'))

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
                url = 'https://www.deutsche-wohnen.com' + url
            seen_urls.add(url)

            text = listing.get_text(separator=' ', strip=True)
            title = ''
            title_el = listing.find(re.compile(r'h[2-5]'))
            if title_el:
                title = title_el.get_text(strip=True)
            if not title:
                title = 'Deutsche Wohnen Listing'

            rooms = ''
            m = re.search(r'(\d+(?:[,\.]\d+)?)\s*(?:Zimmer|Zi|Rooms)', text, re.I)
            if m:
                rooms = m.group(1)

            size = ''
            m = re.search(r'([\d,\.]+)\s*m²', text)
            if m:
                size = m.group(1) + ' m²'

            price = ''
            m = re.search(r'([\d,\.]+)\s*€', text)
            if m:
                price = m.group(1) + ' €'

            address = ''
            addr_el = listing.find(class_=re.compile(r'address|location|street', re.I))
            if addr_el:
                address = addr_el.get_text(strip=True)

            image = None
            img_tag = listing.find('img')
            if img_tag:
                image = img_tag.get('src') or img_tag.get('data-src', '')
                if image and not image.startswith('http'):
                    image = 'https://www.deutsche-wohnen.com' + image

            if not price and not size and not rooms:
                continue

            ad_id = url.rstrip('/').split('/')[-1] or url
            processed_id = int(hashlib.sha256(ad_id.encode('utf-8')).hexdigest(), 16) % 10**16
            entries.append({
                'id': processed_id, 'image': image, 'url': url,
                'title': title, 'rooms': rooms, 'price': price,
                'size': size, 'address': address, 'crawler': self.get_name(),
            })

        logger.debug('DeutscheWohnen: Number of entries found: %d', len(entries))
        return entries
