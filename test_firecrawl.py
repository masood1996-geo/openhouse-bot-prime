"""Quick end-to-end test of FirecrawlCrawler pipeline."""
import os
from dotenv import load_dotenv
load_dotenv()

from openhouse.config import YamlConfig
from openhouse.crawler.firecrawl_crawler import FirecrawlCrawler

config = YamlConfig({'urls': []})
config.init_searchers()

crawler = FirecrawlCrawler(config)

# Debug checks
print(f"API key resolved: {bool(crawler._api_key)}")
print(f"Firecrawl enabled: {crawler._is_firecrawl_enabled()}")
print(f"Credit usage: {crawler.get_credit_usage()}")

url = 'https://inberlinwohnen.de/wohnungsfinder/'
print(f"\nCrawling: {url}")
results = crawler.get_results(url)

print(f"\n{'='*70}")
print(f"Found {len(results)} listings")
print(f"{'='*70}")
for i, r in enumerate(results[:10]):
    title = str(r.get('title', ''))[:55]
    price = str(r.get('price', 'N/A'))[:12]
    size = str(r.get('size', 'N/A'))[:10]
    rooms = str(r.get('rooms', '?'))[:4]
    addr = str(r.get('address', ''))[:30]
    print(f"  {i+1:2d}. {title:<55} | {rooms:>4} Zi | {size:>10} | {price}")

print(f"\nCredit usage: {crawler.get_credit_usage()}")
if results:
    print(f"Crawler tag: {results[0].get('crawler')}")
    print(f"Sample URL: {results[0].get('url', '')[:80]}")
