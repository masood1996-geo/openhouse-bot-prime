"""Quick end-to-end test: does the Kleinanzeigen crawler actually pick up
listings from the new URL via the same code path the bot uses?"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from openhouse.config import Config
from openhouse.crawler.kleinanzeigen import Kleinanzeigen

config = Config("bot_runtime_config.yaml")
config.init_searchers()

# Show all target URLs
urls = config.target_urls()
print(f"\n=== {len(urls)} target URLs in config ===")
ka_urls = [u for u in urls if "kleinanzeigen" in u]
print(f"Kleinanzeigen URLs: {ka_urls}")

# Find the Kleinanzeigen searcher
ka_crawler = None
for s in config.searchers():
    if s.get_name() == "Kleinanzeigen":
        ka_crawler = s
        break

if not ka_crawler:
    print("ERROR: No Kleinanzeigen searcher found!")
    sys.exit(1)

# Test each KA URL
for url in ka_urls:
    print(f"\n--- Testing: {url} ---")
    results = ka_crawler.crawl(url)
    print(f"Results: {len(results)}")
    berlin_results = [r for r in results if any(
        d in r.get('address', '').lower()
        for d in ['berlin', 'mitte', 'kreuzberg', 'neukölln', 'tempelhof',
                   'charlottenburg', 'schöneberg', 'friedrichshain',
                   'prenzlauer', 'pankow', 'wedding', 'moabit',
                   'steglitz', 'spandau', 'lichtenberg', 'treptow',
                   'köpenick', 'reinickendorf', 'marzahn', 'hellersdorf']
    )]
    print(f"Berlin results: {len(berlin_results)}")
    for r in berlin_results[:5]:
        title = r.get('title', '')[:50]
        addr = r.get('address', '')
        price = r.get('price', '')
        print(f"  {addr} | {price} | {title}")
