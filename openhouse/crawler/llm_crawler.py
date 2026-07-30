"""Universal LLM-Powered Crawler for unknown websites

Enhanced with:
- Structured JSON output mode (response_format param)
- Multi-pass extraction for long pages (>10K chars)
- HTML-to-markdown preprocessing for better token efficiency
- Schema validation with retry on failure
- Strict configured-model usage; no hidden fallback model calls
- Improved few-shot prompt engineering
"""
import json
import re
import hashlib
from urllib.parse import urljoin, urlparse
from typing import List, Optional
from bs4 import BeautifulSoup
import openai

from openhouse.abstract_crawler import Crawler
from openhouse.logging import logger
from openhouse.learning_memory import LearningMemory

# Maximum text length per LLM pass
MAX_CHUNK_SIZE = 10000
# Minimum listings threshold to skip second pass
MIN_LISTINGS_FIRST_PASS = 2

LISTING_KEYWORDS = re.compile(
    r"\b("
    r"wohnung|mietwohnung|wohnungsangebot|apartment|flat|rent|rental|"
    r"miete|warmmiete|kaltmiete|zimmer|rooms?|wohnflaeche|wohnflache|expose"
    r")\b",
    re.IGNORECASE,
)
NEGATIVE_LISTING_KEYWORDS = re.compile(
    r"\b("
    r"cookie|datenschutz|impressum|agb|privacy|newsletter|login|"
    r"registrieren|karriere|kontakt|navigation|footer|suchauftrag|finanzierung"
    r")\b",
    re.IGNORECASE,
)
CANDIDATE_ATTR_PATTERN = re.compile(
    r"angebot|wohnung|apartment|listing|property|expose|estate|immo|"
    r"object|objekt|result|card|flat|rental|miet",
    re.IGNORECASE,
)
LISTING_LINK_PATTERN = re.compile(
    r"wohnung|miet|rent|apartment|angebot|expose|object|objekt|"
    r"immobilien|wohnungsangebote",
    re.IGNORECASE,
)
PRICE_PATTERN = re.compile(
    r"(?:(?:warm|kalt|netto|gesamt)?\s*(?:miete|rent|preis|price)\s*:?\s*)?"
    r"(?:\d[\d.,\s]{1,12}\s*(?:\u20ac|eur|euro)|(?:\u20ac|eur|euro)\s*\d[\d.,\s]{1,12})",
    re.IGNORECASE,
)
SIZE_PATTERN = re.compile(
    r"\d{1,4}(?:[,.]\d{1,2})?\s*(?:m2|m\u00b2|qm|sq\.?\s?m)",
    re.IGNORECASE,
)
ROOMS_PATTERN = re.compile(
    r"\d+(?:[,.]\d+)?\s*(?:zimmer|zi\.?|rooms?|room|raum|raeume)",
    re.IGNORECASE,
)
ADDRESS_PATTERN = re.compile(
    r"(?:\d{5}\s+Berlin|[\w.-]+\s*(?:stra(?:ss|\u00df)e|str\.?|weg|"
    r"allee|damm|platz|ufer|ring|chaussee)\s*\d{0,4}\w?)",
    re.IGNORECASE,
)
WBS_REQUIREMENT_PATTERN = re.compile(
    r"\bWBS(?:\s*(?:\d{2,3}|I{1,3}|IV|V))?\b|Wohnberechtigungsschein",
    re.IGNORECASE,
)

# Few-shot example for the extraction prompt
FEW_SHOT_EXAMPLE = """[
  {
    "title": "2-Zimmer-Wohnung in Kreuzberg",
    "rooms": "2",
    "size": "55 m²",
    "price": "650 €",
    "address": "Bergmannstraße 42, 10961 Berlin",
    "url": "https://example.com/expose/12345",
    "image": "https://example.com/images/12345.jpg"
  }
]"""


class LlmUniversalCrawler(Crawler):
    """Fallback agent taking unknown URLs and parsing DOM using an LLM API"""

    # Matches absolutely everything - relies on being evaluated LAST in the pipeline
    URL_PATTERN = re.compile(r'.*')

    def __init__(self, config):
        super().__init__(config)
        self.api_key = config.ai_api_key()
        self.model = self._normalize_model(config.ai_model())
        self.provider = config.ai_provider()

        # Determine the correct base URL for openai library
        _base_urls = {
            "openrouter": "https://openrouter.ai/api/v1",
            "blackbox":   "https://api.blackbox.ai",
            "kilo":       "https://api.kilo.ai/api/gateway",
        }
        base_url = _base_urls.get(self.provider)

        try:
            self.client = openai.OpenAI(
                base_url=base_url,
                api_key=self.api_key
            )
            self.llm_ready = True
        except Exception as e:
            logger.warning(
                "Failed to initialize LLM client (%s)",
                type(e).__name__,
            )
            self.llm_ready = False
        self.memory = LearningMemory.from_config(config)

    @staticmethod
    def _normalize_model(model: Optional[str]) -> Optional[str]:
        if not model:
            return model
        return str(model).strip()

    @staticmethod
    def _site_key(url: str) -> str:
        parsed = urlparse(url)
        return (parsed.netloc or parsed.path or url).replace("www.", "").lower()

    def is_compatible(self, url: str) -> bool:
        if not self.llm_ready or not self.api_key:
            return False

        # Isolate responsibility: If any other native crawler natively supports this URL,
        # we refuse to execute to save tokens.
        for searcher in self.config.searchers():
            if searcher is self or getattr(searcher, "IS_FALLBACK", False):
                continue
            if hasattr(searcher, 'URL_PATTERN') and re.search(searcher.URL_PATTERN, url):
                if getattr(searcher.URL_PATTERN, "pattern", "") == '.*':
                    continue
                return False

        # If no one claimed the URL natively, LLM Agent takes over!
        return True

    def crawl(self, url, max_pages=None, force: bool = False):
        """Override crawl() because the parent uses re.search(URL_PATTERN) which matches
        everything with '.*'. We need to use is_compatible() to check if we should
        actually handle this URL."""
        if not force and not self.is_compatible(url):
            return []
        try:
            return self.get_results(url, max_pages)
        except Exception as e:
            self.memory.record_failure(
                self._site_key(url),
                url=url,
                crawler=self.get_name(),
                error=e,
                failure_class="llm_crawler_crash",
            )
            logger.warning(
                "LLM Crawler failed on %s (%s)",
                url,
                type(e).__name__,
            )
            raise

    def crawl_force(self, url, max_pages=None):
        """Run the fallback even when a native crawler claimed the URL."""
        return self.crawl(url, max_pages=max_pages, force=True)

    def get_results(self, search_url, max_pages=None, driver=None):
        logger.info(f"LLM Crawler booting headless sequence for: {search_url}")
        site_key = self._site_key(search_url)

        # Override to enforce Selenium for Javascript rendering and anti-bot bypassing.
        from openhouse.chrome_wrapper import get_chrome_driver
        _driver = None
        raw_data = None
        try:
            _driver = get_chrome_driver(driver_arguments=None)
            raw_data = self.get_soup_from_url(search_url, driver=_driver)
        except Exception as e:
            logger.warning(
                "LLM Crawler headless engine failed (%s)",
                type(e).__name__,
            )
        finally:
            if _driver:
                _driver.quit()

        if raw_data is None:
            try:
                logger.info("LLM Crawler falling back to plain HTTP fetch for: %s", search_url)
                raw_data = self.get_soup_from_url(search_url)
            except Exception as e:
                logger.warning(
                    "LLM Crawler could not fetch %s (%s)",
                    search_url,
                    type(e).__name__,
                )
                raise

        heuristic_entries = self._extract_heuristic_entries(raw_data, base_url=search_url)
        entries = heuristic_entries
        extraction_prompt = "Heuristic DOM listing-card extraction"

        if len(entries) < MIN_LISTINGS_FIRST_PASS and getattr(self, "llm_ready", False) and self.api_key:
            llm_entries = self.extract_data(raw_data, base_url=search_url)
            if llm_entries:
                entries = self._dedupe_pipeline_entries(heuristic_entries + llm_entries)
                extraction_prompt = (
                    "Heuristic DOM listing-card extraction plus LLM JSON normalization"
                    if heuristic_entries else
                    "HTML text extraction with LLM JSON normalization"
                )

        if entries:
            discovered_urls = [e.get("url", "") for e in entries if e.get("url")]
            if discovered_urls:
                self.memory.save_discovered_urls(site_key, discovered_urls)
            self.memory.save_strategy(
                site_key=site_key,
                task_description="Universal rental listing extraction",
                extraction_prompt=extraction_prompt,
                results_count=len(entries),
                url=search_url,
                crawler=self.get_name(),
            )
        else:
            self.memory.record_failure(
                site_key,
                url=search_url,
                crawler=self.get_name(),
                error="No listings extracted",
                failure_class="empty_result",
            )
        return entries

    @staticmethod
    def _first_match(pattern: re.Pattern, text: str) -> str:
        match = pattern.search(text or "")
        return match.group(0).strip(" ,;:") if match else ""

    @staticmethod
    def _clean_text(text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip()

    @staticmethod
    def _dedupe_pipeline_entries(entries: list) -> list:
        seen = set()
        deduped = []
        for entry in entries:
            key = entry.get("url") or entry.get("title") or entry.get("id")
            if key and key not in seen:
                seen.add(key)
                deduped.append(entry)
        return deduped

    def _is_heuristic_candidate(self, tag) -> bool:
        if tag.name in {"article", "li"}:
            return True
        attr_text = " ".join(
            self._clean_text(" ".join(tag.get(attr, [])) if isinstance(tag.get(attr), list) else str(tag.get(attr, "")))
            for attr in ("class", "id", "data-testid", "data-test", "itemtype", "role")
        )
        if CANDIDATE_ATTR_PATTERN.search(attr_text):
            return True
        href = str(tag.get("href", ""))
        return tag.name == "a" and bool(href) and bool(LISTING_LINK_PATTERN.search(href))

    def _candidate_url(self, tag, base_url: str) -> str:
        links = []
        if tag.name == "a" and tag.get("href"):
            links.append(tag)
        links.extend(tag.find_all("a", href=True))

        for link in links:
            href = str(link.get("href", "")).strip()
            link_text = self._clean_text(link.get_text(" ", strip=True))
            if href.startswith(("mailto:", "tel:", "javascript:")):
                continue
            if LISTING_LINK_PATTERN.search(href) or LISTING_KEYWORDS.search(link_text):
                return urljoin(base_url, href)

        if links:
            href = str(links[0].get("href", "")).strip()
            if href and not href.startswith(("mailto:", "tel:", "javascript:")):
                return urljoin(base_url, href)
        return ""

    def _candidate_image(self, tag, base_url: str) -> Optional[str]:
        img = tag.find("img")
        if not img:
            return None
        src = img.get("src") or img.get("data-src") or img.get("data-original")
        return urljoin(base_url, str(src)) if src else None

    def _candidate_title(self, tag, text: str) -> str:
        for heading in tag.find_all(["h1", "h2", "h3", "h4", "h5"]):
            title = self._clean_text(heading.get_text(" ", strip=True))
            if len(title) >= 5:
                return title[:160]

        for attr in ("title", "aria-label"):
            title = self._clean_text(str(tag.get(attr, "")))
            if len(title) >= 5:
                return title[:160]

        link = tag if tag.name == "a" else tag.find("a")
        if link:
            title = self._clean_text(link.get_text(" ", strip=True))
            if len(title) >= 5:
                return title[:160]

        for line in re.split(r"[|\n\r]+", text):
            title = self._clean_text(line)
            if len(title) >= 5 and not PRICE_PATTERN.fullmatch(title):
                return title[:160]
        return text[:160]

    def _entry_from_candidate(self, tag, base_url: str) -> Optional[dict]:
        text = self._clean_text(tag.get_text(" ", strip=True))
        if len(text) < 20 or len(text) > 2500:
            return None

        price = self._first_match(PRICE_PATTERN, text)
        size = self._first_match(SIZE_PATTERN, text)
        rooms = self._first_match(ROOMS_PATTERN, text)
        url = self._candidate_url(tag, base_url)
        if not (price or size or (rooms and url)):
            return None

        has_listing_language = bool(LISTING_KEYWORDS.search(text))
        if NEGATIVE_LISTING_KEYWORDS.search(text) and not (url and has_listing_language and (price or size)):
            return None

        evidence = sum(bool(value) for value in (price, size, rooms, url))
        evidence += 1 if has_listing_language else 0
        evidence += 1 if tag.name in {"article", "li"} else 0
        if evidence < 3:
            return None

        title = self._candidate_title(tag, text)
        wbs = self._first_match(WBS_REQUIREMENT_PATTERN, text)
        if wbs and wbs.lower() not in title.lower():
            title = f"{title} [{wbs}]"
        address = self._first_match(ADDRESS_PATTERN, text)
        return {
            "title": title,
            "rooms": rooms,
            "size": size,
            "price": price,
            "address": address,
            "url": url,
            "image": self._candidate_image(tag, base_url),
        }

    def _extract_heuristic_entries(self, raw_data: BeautifulSoup, base_url: str = "") -> list:
        """Extract obvious listing cards from static HTML before calling an LLM."""
        raw_entries = []
        seen_text = set()

        for tag in raw_data.find_all(True):
            if tag.name in {"html", "body", "main", "script", "style", "nav", "footer", "header"}:
                continue
            if not self._is_heuristic_candidate(tag):
                continue

            text_key = self._clean_text(tag.get_text(" ", strip=True))[:300]
            if not text_key or text_key in seen_text:
                continue
            seen_text.add(text_key)

            entry = self._entry_from_candidate(tag, base_url)
            if entry:
                raw_entries.append(entry)

        normalized = self._normalize_entries(raw_entries, base_url=base_url)
        if normalized:
            logger.info("LLM Crawler heuristic extracted %d listings before LLM", len(normalized))
        return normalized

    def _extract_script_context(self, raw_data: BeautifulSoup) -> List[str]:
        """Keep useful embedded JSON before script tags are removed."""
        contexts = []
        interesting = re.compile(
            r'price|rent|miete|wohnung|apartment|listing|address|rooms|zimmer',
            re.IGNORECASE,
        )
        for script in raw_data.find_all("script"):
            script_type = str(script.get("type", ""))
            script_id = str(script.get("id", ""))
            text = script.string or script.get_text(" ", strip=True)
            if not text or len(text) < 50:
                continue
            if (
                script_type == "application/ld+json"
                or script_id in {"__NEXT_DATA__", "__NUXT_DATA__"}
                or interesting.search(text)
            ):
                compact = re.sub(r"\s+", " ", text).strip()
                contexts.append(f"Embedded data: {compact[:3000]}")
            if len(contexts) >= 5:
                break
        return contexts

    def _strip_html(self, raw_data: BeautifulSoup, base_url: str = "") -> str:
        """Strip useless elements and convert to clean text with structural hints."""
        script_context = self._extract_script_context(raw_data)

        # Remove noise elements
        for element in raw_data(['script', 'style', 'nav', 'footer', 'header',
                                  'meta', 'svg', 'iframe', 'noscript']):
            element.decompose()

        # Convert to markdown-like text for better LLM understanding
        parts = list(script_context)
        for tag in raw_data.find_all(True):
            tag_name = tag.name
            text = tag.get_text(strip=True)
            if not text:
                text = ""

            # Preserve structural hierarchy for the LLM
            if tag_name in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
                level = int(tag_name[1])
                parts.append(f"\n{'#' * level} {text}")
            elif tag_name == 'a' and tag.get('href'):
                href = tag.get('href', '')
                if href.startswith(('http', '/', './', '../')):
                    absolute_href = urljoin(base_url, href)
                    parts.append(f"[{text or absolute_href}]({absolute_href})")
            elif tag_name == 'img':
                src = tag.get('src') or tag.get('data-src') or tag.get('data-original')
                alt = tag.get('alt') or tag.get('title') or ''
                if src:
                    parts.append(f"Image: {alt} {urljoin(base_url, src)}".strip())
            elif tag_name in ('input', 'select', 'button'):
                label = (
                    tag.get('aria-label') or tag.get('placeholder') or
                    tag.get('name') or tag.get('id') or text
                )
                if label:
                    parts.append(f"Form control: {tag_name} {label}")
            elif tag_name in ('li',):
                parts.append(f"- {text}")
            elif tag_name in ('td', 'th'):
                parts.append(f"| {text} ")
            elif tag_name in ('p', 'div', 'section', 'article') and len(text) > 10:
                # Only include substantial text blocks — skip tiny fragments
                if not any(text in p for p in parts[-5:] if isinstance(p, str)):
                    parts.append(text)

        result = '\n'.join(parts)
        # Deduplicate repeated lines
        seen = set()
        deduped = []
        for line in result.split('\n'):
            stripped = line.strip()
            if stripped and stripped not in seen:
                seen.add(stripped)
                deduped.append(line)

        return '\n'.join(deduped)

    def _build_prompt(
            self,
            text: str,
            is_continuation: bool = False,
            base_url: str = "",
            replay_hint: Optional[str] = None,
            failure_hint: Optional[str] = None,
            discovered_urls: Optional[List[str]] = None) -> str:
        """Build the extraction prompt with few-shot examples."""
        learned_context = ""
        if base_url:
            learned_context += f"Base URL for resolving links: {base_url}\n\n"
        if replay_hint:
            learned_context += f"{replay_hint}\n\n"
        if failure_hint:
            learned_context += f"{failure_hint}\n\n"
        if discovered_urls:
            learned_context += "Previously useful/detail URLs from this domain:\n"
            for url in discovered_urls[:10]:
                learned_context += f"- {url}\n"
            learned_context += "\n"
        if is_continuation:
            return f"""Continue extracting apartment rental listings from the following page content.
This is a CONTINUATION of the same page — do NOT repeat listings you already found.

Output a valid JSON array of objects with the exact keys: title, rooms, size, price, address, url, image.
Return ONLY the raw JSON array. Start with '[' and end with ']'.

{learned_context}
Website text (continued):
{text}"""

        return f"""You are an expert data extraction agent. Extract all apartment rental listings from the following website text.

Output a valid JSON array of objects. Each object MUST have these exact keys:
- title: string (listing title or description)
- rooms: string (e.g. "2")
- size: string (e.g. "55 m²")
- price: string (e.g. "650 €")
- address: string (street address if available)
- url: string (absolute URL to the listing detail page)
- image: string (absolute URL to the primary image, or null)

EXAMPLE OUTPUT:
{FEW_SHOT_EXAMPLE}

RULES:
- Return ONLY the raw JSON array. No markdown, no explanation.
- Start your response with '[' and end with ']'.
- If a field is not found, use an empty string "".
- Only include actual apartment listings, not navigation items or company info.
- Prefer warm rent (Warmmiete) over cold rent (Kaltmiete) for price.
- Use the base URL to convert relative listing links into absolute URLs.
- If a WBS/Wohnberechtigungsschein requirement or WBS tier appears, include it in the title.
- If previous attempts failed, actively try a different extraction route.

{learned_context}
Website text:
{text}"""

    def _call_llm(self, prompt: str, model: Optional[str] = None) -> str:
        """Call the LLM API and return the raw response text."""
        use_model = self._normalize_model(model or self.model)
        if not use_model:
            raise ValueError("No AI model configured for LLM crawler")

        kwargs = {
            "model": use_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
        }

        # Use structured JSON output if supported
        try:
            kwargs["response_format"] = {"type": "json_object"}
        except Exception:
            pass  # Some providers don't support response_format

        try:
            response = self.client.chat.completions.create(**kwargs)  # type: ignore
        except Exception as first_error:
            kwargs.pop("response_format", None)
            try:
                response = self.client.chat.completions.create(**kwargs)  # type: ignore
            except Exception:
                raise first_error
        return str(response.choices[0].message.content).strip()

    def _parse_llm_response(self, result_text: str) -> list:
        """Parse the LLM response, handling common formatting issues."""
        # Clean up potential markdown formatting
        for prefix in ["```json", "```"]:
            if result_text.startswith(prefix):
                result_text = result_text[len(prefix):]
        if result_text.endswith("```"):
            result_text = result_text[:-3]
        result_text = result_text.strip()

        # Handle JSON object wrapper (some models wrap array in an object)
        try:
            parsed = json.loads(result_text)
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict):
                # Find the first array value in the dict
                for v in parsed.values():
                    if isinstance(v, list):
                        return v
                return []
        except json.JSONDecodeError:
            pass

        # Try to find a JSON array in the text
        match = re.search(r'\[[\s\S]*\]', result_text)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        return []

    def _validate_entries(self, entries: list, base_url: str = "") -> list:
        """Validate extracted entries against a minimal schema."""
        valid = []
        for e in entries:
            if not isinstance(e, dict):
                continue
            # Must have at least title or url
            title = e.get("title", "")
            url = e.get("url", "")
            if not title and not url:
                continue
            # Must not be obviously garbage
            if title and len(str(title)) < 3:
                continue
            if e.get("url"):
                e["url"] = urljoin(base_url, str(e.get("url")))
            if e.get("image"):
                e["image"] = urljoin(base_url, str(e.get("image")))
            valid.append(e)
        return valid

    def _normalize_entries(self, entries: list, base_url: str = "") -> list:
        """Normalize extracted entries to the pipeline schema."""
        seen_urls = set()
        deduped = []
        for e in self._validate_entries(entries, base_url=base_url):
            url_key = e.get("url", "") or e.get("title", "")
            if url_key and url_key not in seen_urls:
                seen_urls.add(url_key)
                deduped.append(e)

        valid_entries = []
        for e in deduped:
            ad_id = e.get("url", e.get("title", ""))
            processed_id = int(
                hashlib.sha256(ad_id.encode('utf-8')).hexdigest(), 16
            ) % 10**16

            valid_entries.append({
                "id": processed_id,
                "title": e.get("title", ""),
                "rooms": str(e.get("rooms", "")),
                "size": str(e.get("size", "")),
                "price": str(e.get("price", "")),
                "address": e.get("address", ""),
                "url": e.get("url", ""),
                "image": e.get("image", None),
                "crawler": "LLM_Crawler"
            })
        return valid_entries

    def extract_data(self, raw_data: BeautifulSoup, base_url: str = ""):
        # Convert HTML to clean structured text
        text = self._strip_html(raw_data, base_url=base_url)
        if not text or len(text) < 50:
            logger.warning("LLM Crawler: Page text too short (%d chars), skipping", len(text))
            return []

        logger.info(f"LLM Crawler: Extracted {len(text)} chars of structured text")
        site_key = self._site_key(base_url) if base_url else ""
        replay_hint = self.memory.generate_replay_prompt(site_key) if site_key else None
        failure_hint = self.memory.generate_failure_prompt(site_key) if site_key else None
        discovered_urls = self.memory.get_discovered_urls(site_key) if site_key else []

        # Multi-pass extraction for long pages
        all_entries = []
        last_error = None
        chunks = []
        if len(text) > MAX_CHUNK_SIZE:
            # Split into chunks at paragraph boundaries
            chunk_start = 0
            while chunk_start < len(text):
                chunk_end = min(chunk_start + MAX_CHUNK_SIZE, len(text))
                # Try to break at a newline
                if chunk_end < len(text):
                    newline_pos = text.rfind('\n', chunk_start + MAX_CHUNK_SIZE // 2, chunk_end)
                    if newline_pos > chunk_start:
                        chunk_end = newline_pos
                chunks.append(text[chunk_start:chunk_end])
                chunk_start = chunk_end
        else:
            chunks = [text]

        logger.info(f"LLM Crawler: Processing {len(chunks)} chunk(s)")

        for i, chunk in enumerate(chunks):
            is_continuation = i > 0
            prompt = self._build_prompt(
                chunk,
                is_continuation=is_continuation,
                base_url=base_url,
                replay_hint=replay_hint if i == 0 else None,
                failure_hint=failure_hint if i == 0 else None,
                discovered_urls=discovered_urls if i == 0 else None,
            )

            try:
                logger.info(
                    f"Sending chunk {i+1}/{len(chunks)} to {self.model} "
                    f"({len(chunk)} chars)..."
                )
                result_text = self._call_llm(prompt)
                entries = self._parse_llm_response(result_text)
                valid = self._validate_entries(entries, base_url=base_url)

                if valid:
                    all_entries.extend(valid)
                    logger.info(f"LLM Crawler: Chunk {i+1} yielded {len(valid)} listings")
                elif i == 0:
                    logger.info("LLM Crawler: configured model returned no listings; fallback models are disabled")

            except json.JSONDecodeError as error:
                last_error = error
                logger.warning(
                    "LLM Crawler: Failed to decode JSON from chunk %d", i + 1
                )
            except Exception as e:
                last_error = e
                logger.warning(
                    "LLM extraction failed on chunk %d (%s)",
                    i + 1,
                    type(e).__name__,
                )

            # If first pass found enough, skip remaining chunks for efficiency
            if i == 0 and len(all_entries) >= MIN_LISTINGS_FIRST_PASS and len(chunks) > 2:
                logger.info(
                    "LLM Crawler: First pass found %d listings, "
                    "skipping remaining %d chunks",
                    len(all_entries), len(chunks) - 1
                )
                break

        if not all_entries and last_error is not None:
            raise last_error

        valid_entries = self._normalize_entries(all_entries, base_url=base_url)

        logger.info(f"LLM Crawler discovered {len(valid_entries)} listings!")
        return valid_entries
