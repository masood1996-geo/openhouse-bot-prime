import os, sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
from openhouse.crawler.kleinanzeigen import Kleinanzeigen
from openhouse.config import Config

config = Config('.openhouse.yaml')
config.config['use_proxies'] = False
c = Kleinanzeigen(config)
res = c.crawl('https://www.kleinanzeigen.de/s-berlin/wohnung-mieten/c203')

print(f'Total: {len(res)}')
for r in res:
    print(r['address'], '|', r['title'][:30])
