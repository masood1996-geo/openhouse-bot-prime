"""Learning Memory — Strategy caching with scoring for the self-learning web agent.

Stores successful action sequences per site so the agent can replay them
without needing the LLM on subsequent visits (fast path). Falls back to
LLM exploration when saved strategies fail (slow path).

Inspired by reinforcement learning principles:
- Successful strategies get score +1
- Failed strategies get score -1
- Strategies below threshold get deleted
- New strategies discovered by LLM exploration replace old ones
"""
import json
import os
import time
from typing import Dict, List, Optional
from openhouse.logging import logger

DEFAULT_MEMORY_FILE = os.environ.get(
    "OPENHOUSE_LEARNING_MEMORY_FILE",
    os.path.abspath(".openhouse_learning_memory.json"),
)
LEGACY_MEMORY_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "learning_memory.json",
)
MAX_RECENT_FAILURES = 10


class LearningMemory:
    """Persistent per-site strategy memory with scoring."""

    def __init__(self, memory_file: str = DEFAULT_MEMORY_FILE):
        self.memory_file = memory_file
        self.strategies: Dict[str, dict] = {}
        self._load()

    @classmethod
    def from_config(cls, config=None) -> "LearningMemory":
        """Create memory stored next to the runtime database when possible."""
        configured = None
        if config is not None:
            if hasattr(config, "get"):
                configured = config.get("learning_memory_file")
            if configured is None and hasattr(config, "_read_yaml_path"):
                configured = config._read_yaml_path("learning.memory_file", None)
            if configured is None and hasattr(config, "database_location"):
                try:
                    configured = os.path.join(
                        config.database_location(),
                        ".openhouse_learning_memory.json",
                    )
                except Exception:
                    configured = None
        return cls(configured or DEFAULT_MEMORY_FILE)

    def _load(self):
        """Load strategies from disk."""
        load_path = self.memory_file
        if not os.path.exists(load_path) and os.path.exists(LEGACY_MEMORY_FILE):
            load_path = LEGACY_MEMORY_FILE

        if os.path.exists(load_path):
            try:
                with open(load_path, 'r', encoding='utf-8') as f:
                    self.strategies = json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                logger.warning("Failed to load learning memory: %s", e)
                self.strategies = {}

    def _save(self):
        """Persist strategies to disk."""
        try:
            memory_dir = os.path.dirname(os.path.abspath(self.memory_file))
            if memory_dir:
                os.makedirs(memory_dir, exist_ok=True)
            with open(self.memory_file, 'w', encoding='utf-8') as f:
                json.dump(self.strategies, f, indent=2, ensure_ascii=False)
        except IOError as e:
            logger.error("Failed to save learning memory: %s", e)

    def get_strategy(self, site_key: str) -> Optional[dict]:
        """Get the best strategy for a site, if one exists with positive score."""
        strategy = self.strategies.get(site_key)
        if strategy and strategy.get('score', 0) > 0:
            return strategy
        return None

    def save_strategy(self, site_key: str, task_description: str,
                      extraction_prompt: str, results_count: int,
                      css_selectors: Optional[List[str]] = None,
                      navigation_steps: Optional[List[str]] = None,
                      url: Optional[str] = None,
                      crawler: Optional[str] = None):
        """Save a successful strategy for a site."""
        existing = self.strategies.get(site_key, {})
        old_score = existing.get('score', 0)

        updated = {
            'site_key': site_key,
            'task_description': task_description,
            'extraction_prompt': extraction_prompt,
            'css_selectors': css_selectors or [],
            'navigation_steps': navigation_steps or [],
            'successful_urls': existing.get('successful_urls', []),
            'discovered_urls': existing.get('discovered_urls', []),
            'results_count': results_count,
            'score': old_score + 1,
            'last_success': time.time(),
            'last_updated': time.time(),
            'total_successes': existing.get('total_successes', 0) + 1,
            'total_failures': existing.get('total_failures', 0),
            'consecutive_failures': 0,  # Reset on success
            'last_failure_time': existing.get('last_failure_time', 0),
            'recent_failures': existing.get('recent_failures', []),
            'last_crawler': crawler or existing.get('last_crawler'),
        }
        if url:
            successful_urls = [url] + [
                old for old in updated['successful_urls'] if old != url
            ]
            updated['successful_urls'] = successful_urls[:25]

        self.strategies[site_key] = updated
        self._save()
        logger.info("Strategy saved for '%s' (score: %d, results: %d)",
                    site_key, self.strategies[site_key]['score'], results_count)

    def record_failure(self, site_key: str, url: Optional[str] = None,
                       crawler: Optional[str] = None,
                       error: Optional[str] = None,
                       failure_class: Optional[str] = None,
                       prompt_digest: Optional[str] = None):
        """Record a strategy failure — demotes the score and tracks consecutive failures."""
        if site_key not in self.strategies:
            self.strategies[site_key] = {
                'site_key': site_key,
                'score': 0,
                'total_successes': 0,
                'total_failures': 0,
                'consecutive_failures': 0,
            }

        strategy = self.strategies[site_key]
        strategy['score'] = strategy.get('score', 0) - 1
        strategy['total_failures'] = strategy.get('total_failures', 0) + 1
        strategy['consecutive_failures'] = strategy.get('consecutive_failures', 0) + 1
        strategy['last_failure_time'] = time.time()
        strategy['last_updated'] = time.time()
        strategy['last_crawler'] = crawler or strategy.get('last_crawler')

        failure = {
            'time': time.time(),
            'url': url,
            'crawler': crawler,
            'error': str(error)[:500] if error else None,
            'failure_class': failure_class,
            'prompt_digest': prompt_digest,
        }
        recent = strategy.get('recent_failures', [])
        recent.insert(0, failure)
        strategy['recent_failures'] = recent[:MAX_RECENT_FAILURES]

        # Keep failure evidence. Only stale the replay plan when it keeps failing.
        if strategy['score'] < -3:
            logger.warning("Strategy for '%s' is stale after repeated failures.", site_key)
            strategy['score'] = -3
            strategy['stale_strategy'] = True
            strategy['css_selectors'] = []
            strategy['navigation_steps'] = []
            strategy['extraction_prompt'] = ''
        self._save()
        logger.info("Strategy failure recorded for '%s'", site_key)

    def get_all_sites(self) -> List[str]:
        """Get all tracked site keys."""
        return list(self.strategies.keys())

    def get_stats(self) -> dict:
        """Get summary statistics."""
        total = len(self.strategies)
        positive = sum(1 for s in self.strategies.values() if s.get('score', 0) > 0)
        return {
            'total_strategies': total,
            'positive_strategies': positive,
            'sites': {k: {
                'score': v.get('score', 0),
                'successes': v.get('total_successes', 0),
                'failures': v.get('total_failures', 0),
                'consecutive_failures': v.get('consecutive_failures', 0),
            } for k, v in self.strategies.items()}
        }

    def generate_replay_prompt(self, site_key: str) -> Optional[str]:
        """Generate a prompt for the LLM to replay a known strategy."""
        strategy = self.get_strategy(site_key)
        if not strategy:
            return None

        steps = strategy.get('navigation_steps', [])
        selectors = strategy.get('css_selectors', [])
        discovered_urls = strategy.get('discovered_urls', [])

        prompt = (
            f"I have visited this site before successfully. "
            f"Here is what worked last time:\n\n"
        )
        if steps:
            prompt += "Navigation steps that worked:\n"
            for i, step in enumerate(steps, 1):
                prompt += f"  {i}. {step}\n"
            prompt += "\n"
        if selectors:
            prompt += f"CSS selectors that contained listings: {', '.join(selectors)}\n\n"
        if discovered_urls:
            prompt += "Previously discovered listing page URLs:\n"
            for u in discovered_urls[:10]:  # Limit to 10 URLs
                prompt += f"  - {u}\n"
            prompt += "\nTry visiting these URLs directly for faster extraction.\n\n"

        prompt += (
            f"Last time I found {strategy.get('results_count', 0)} listings.\n"
            f"Try to follow the same approach first. "
            f"If the page layout has changed, adapt and find a new approach."
        )
        return prompt

    def generate_failure_prompt(self, site_key: str) -> Optional[str]:
        """Generate a concise hint from recent failures so retries can adapt."""
        strategy = self.strategies.get(site_key)
        if not strategy:
            return None

        failures = strategy.get('recent_failures', [])
        if not failures:
            return None

        prompt = "Recent attempts on this site failed. Use this to avoid repeating them:\n"
        for failure in failures[:5]:
            url = failure.get('url') or 'unknown URL'
            err = failure.get('error') or failure.get('failure_class') or 'no listings extracted'
            crawler = failure.get('crawler') or 'unknown crawler'
            prompt += f"- {crawler} on {url}: {err}\n"
        prompt += (
            "Try a different route: inspect visible listing cards, pagination, "
            "embedded JSON, canonical links, and detail-page links before giving up."
        )
        return prompt

    def save_discovered_urls(self, site_key: str, urls: List[str]):
        """Save discovered subpage URLs for a site (for deep crawl 1-shot searching)."""
        if site_key not in self.strategies:
            self.strategies[site_key] = {
                'site_key': site_key,
                'score': 0,
                'total_successes': 0,
                'total_failures': 0,
            }

        existing_urls = set(self.strategies[site_key].get('discovered_urls', []))
        existing_urls.update(urls)
        self.strategies[site_key]['discovered_urls'] = list(existing_urls)[:50]  # Cap at 50
        self.strategies[site_key]['last_updated'] = time.time()
        self._save()
        logger.info("Saved %d discovered URLs for '%s' (total: %d)",
                    len(urls), site_key, len(self.strategies[site_key]['discovered_urls']))

    def get_discovered_urls(self, site_key: str) -> List[str]:
        """Get previously discovered subpage URLs for a site."""
        strategy = self.strategies.get(site_key, {})
        return strategy.get('discovered_urls', [])
