"""Quick diagnostic: which crawler handles which URL?"""
import sys, re
sys.path.insert(0, '.')
from openhouse.config import Config

config = Config('bot_runtime_config.yaml')
config.init_searchers()

searchers = config.searchers()
urls = config.target_urls()

print("=== URL -> CRAWLER MAPPING ===\n")
for u in urls:
    matched = []
    for s in searchers:
        name = s.get_name()
        if name == "LlmUniversalCrawler":
            continue
        if re.search(s.URL_PATTERN, u):
            matched.append(name)
    if not matched:
        matched = ["** LLM_FALLBACK (no native crawler)"]
    print(f"  {u}")
    print(f"    -> {', '.join(matched)}\n")
