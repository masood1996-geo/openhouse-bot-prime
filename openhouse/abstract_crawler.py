"""Interface for webcrawlers. Crawler implementations should subclass this"""
from abc import ABC
import re
import time
from time import sleep
from typing import Optional, Any
import json

import backoff
import requests
# pylint: disable=unused-import
import requests_random_user_agent

from bs4 import BeautifulSoup

from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver import Chrome
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.wait import WebDriverWait

from openhouse import proxies
from openhouse.captcha.captcha_solver import CaptchaUnsolvableError
from openhouse.challenges import (
    ChallengeDisposition,
    ChallengeOutcome,
    ChallengeType,
    UnsupportedChallengeError,
    detect_challenge,
)
from openhouse.logging import logger
from openhouse.exceptions import ProxyException, SourceCooldownError
from openhouse.zyte_client import ZyteClient


class Crawler(ABC):
    """Defines the Crawler interface"""

    URL_PATTERN: re.Pattern

    # A stable, modern desktop-Chrome User-Agent. Several portals (meinestadt,
    # wohnungsmarkt24, …) return 403 to the random/empty UA that was used
    # previously, so we pin a realistic one. Individual crawlers may still
    # override HEADERS if a site needs something different.
    HEADERS = {
        'Connection': 'keep-alive',
        'Pragma': 'no-cache',
        'Cache-Control': 'no-cache',
        'Upgrade-Insecure-Requests': '1',
        'User-Agent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'
        ),
        'Accept': 'text/html,application/xhtml+xml,application/xml;'
                  'q=0.9,image/webp,image/apng,*/*;q=0.8,'
                  'application/signed-exchange;v=b3;q=0.9',
        'Sec-Fetch-Site': 'none',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-User': '?1',
        'Sec-Fetch-Dest': 'document',
        'Accept-Language': 'de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7',
    }

    # Process-wide registry of seeds that repeatedly fail to fetch (HTTP 4xx/5xx,
    # DNS, TLS, …). After ``_DEAD_THRESHOLD`` consecutive failures we stop
    # re-fetching the URL for ``_DEAD_COOLDOWN`` seconds instead of hammering a
    # dead page every single cycle (this was producing thousands of identical
    # 404 log lines). Shared across all crawler instances.
    _dead_urls: dict = {}
    _DEAD_THRESHOLD = 3
    _DEAD_COOLDOWN = 6 * 3600  # 6 hours

    @classmethod
    def _is_url_dead(cls, url: str) -> bool:
        """True if ``url`` failed too often recently and should be skipped."""
        record = cls._dead_urls.get(url)
        if not record:
            return False
        failures, last_ts = record
        if failures < cls._DEAD_THRESHOLD:
            return False
        return (time.time() - last_ts) < cls._DEAD_COOLDOWN

    @classmethod
    def _record_url_failure(cls, url: str) -> None:
        failures, _ = cls._dead_urls.get(url, (0, 0.0))
        failures += 1
        cls._dead_urls[url] = (failures, time.time())
        if failures == cls._DEAD_THRESHOLD:
            logger.warning(
                "Marking %s as dead after %d consecutive failures; "
                "skipping it for %d min.",
                url, failures, cls._DEAD_COOLDOWN // 60,
            )

    @classmethod
    def _clear_url_failure(cls, url: str) -> None:
        if url in cls._dead_urls:
            del cls._dead_urls[url]

    def __init__(self, config):
        self.config = config
        if config.captcha_enabled():
            self.captcha_solver = config.get_captcha_solver()

    def _zyte_client(self) -> Optional[ZyteClient]:
        if not getattr(self.config, "zyte_enabled", lambda: False)():
            return None
        api_key = getattr(self.config, "zyte_api_key", lambda: None)()
        if not api_key:
            return None
        return ZyteClient(
            api_key=api_key,
            browser_html=getattr(self.config, "zyte_browser_html", lambda: True)(),
            timeout=getattr(self.config, "zyte_timeout", lambda: 60)(),
            geolocation=getattr(self.config, "zyte_geolocation", lambda: None)(),
            ip_type=getattr(self.config, "zyte_ip_type", lambda: None)(),
            javascript=getattr(self.config, "zyte_javascript", lambda: None)(),
        )

    def get_soup_with_zyte(self, url: str) -> BeautifulSoup:
        """Fetch and parse a page through Zyte API."""
        client = self._zyte_client()
        if client is None:
            raise ProxyException("Zyte API is not configured")
        return client.fetch_soup(url)

    @staticmethod
    def _looks_blocked(response) -> bool:
        if response.status_code in (401, 403, 429, 503):
            return True
        if response.status_code >= 500:
            return True
        text = response.text[:5000].lower()
        markers = (
            "access denied",
            "awswaf-captcha",
            "g-recaptcha",
            "cf-challenge",
            "cloudflare",
            "captcha",
            "too many requests",
        )
        return any(marker in text for marker in markers)

    # pylint: disable=unused-argument
    def get_page(self, search_url, driver=None, page_no=None) -> BeautifulSoup:
        """Applies a page number to a formatted search URL and fetches the exposes at that page"""
        return self.get_soup_from_url(search_url, driver=driver)

    @backoff.on_exception(wait_gen=backoff.constant,
                          exception=TimeoutException,
                          max_tries=3)
    def get_soup_from_url(
            self,
            url: str,
            driver: Optional[Any] = None,
            checkbox: bool = False,
            afterlogin_string: Optional[str] = None) -> BeautifulSoup:
        """Creates a Soup object from the HTML at the provided URL"""

        zyte_client = self._zyte_client()
        if zyte_client is not None and not self.config.zyte_fallback_only():
            return zyte_client.fetch_soup(url)

        if self.config.use_proxy():
            try:
                return self.get_soup_with_proxy(url)
            except Exception:
                if zyte_client is not None:
                    logger.warning("Proxy fetch failed for %s; falling back to Zyte", url)
                    return zyte_client.fetch_soup(url)
                raise
        if driver is not None:
            driver.get(url)
            try:
                WebDriverWait(driver, 20).until(
                    lambda d: d.execute_script("return document.readyState")
                    in ("interactive", "complete")
                )
            except TimeoutException:
                logger.debug("Timed out waiting for document readiness on %s", url)
            try:
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                sleep(1)
                driver.execute_script("window.scrollTo(0, 0);")
            except Exception as exc:  # Best-effort lazy-load trigger.
                logger.debug(
                    "Unable to trigger page scroll on %s (%s)",
                    url,
                    type(exc).__name__,
                )
            challenge = detect_challenge(driver.page_source)
            if challenge is not None:
                try:
                    if challenge.challenge_type is ChallengeType.GEETEST:
                        self.resolve_geetest(driver)
                    elif challenge.challenge_type is ChallengeType.AWS_WAF:
                        self.resolve_awsawf(driver)
                    elif challenge.challenge_type is ChallengeType.RECAPTCHA:
                        self.resolve_recaptcha(
                            driver,
                            checkbox,
                            afterlogin_string or "",
                        )
                    elif (
                        challenge.disposition
                        is ChallengeDisposition.MANUAL_REVIEW
                    ):
                        raise UnsupportedChallengeError(challenge)
                except NotImplementedError as error:
                    raise UnsupportedChallengeError(challenge) from error
            return BeautifulSoup(driver.page_source, 'lxml')

        # Skip seeds that have repeatedly failed recently (dead domains, moved
        # pages) so we don't re-fetch and re-log them every cycle. Returns an
        # empty document so parsers simply yield no listings.
        if self._is_url_dead(url):
            logger.debug("Skipping known-dead URL %s (in cooldown)", url)
            raise SourceCooldownError

        try:
            resp = requests.get(url, headers=self.HEADERS, timeout=30)
        except requests.exceptions.RequestException:
            if zyte_client is not None:
                logger.warning("Direct fetch failed for %s; falling back to Zyte", url)
                return zyte_client.fetch_soup(url)
            self._record_url_failure(url)
            raise

        if resp.status_code not in (200, 405):
            self._record_url_failure(url)
            logger.warning(
                "Got HTTP %i for %s (%d bytes)",
                resp.status_code,
                url,
                len(resp.content or b""),
            )
        else:
            self._clear_url_failure(url)
        if zyte_client is not None and self._looks_blocked(resp):
            logger.info(
                "Direct fetch for %s looks blocked (HTTP %s); falling back to Zyte",
                url,
                resp.status_code,
            )
            return zyte_client.fetch_soup(url)

        if resp.status_code not in (200, 405):
            resp.raise_for_status()

        return BeautifulSoup(resp.content, 'lxml')

    def get_soup_with_proxy(self, url) -> BeautifulSoup:
        """Will try proxies until it's possible to crawl and return a soup"""
        resolved = False
        resp = None
        attempts = 0
        max_attempts = 50
        pool = proxies.ProxyPool(
            proxies.FreeProxyProvider(enabled=True),
            failure_threshold=1,
        )

        # Proxy use is explicit in configuration. Community endpoints are still
        # treated as experimental and removed after a transport-level failure.
        while not resolved and attempts < max_attempts:
            proxy = pool.next_proxy()
            if proxy is None:
                break
            attempts += 1
            try:
                resp = requests.get(
                    url,
                    headers=self.HEADERS,
                    proxies={"http": proxy, "https": proxy},
                    timeout=(20, 5),
                )
                pool.record_success(proxy)
                if resp.status_code != 200:
                    # The proxy reached the target; this is a target response, not
                    # evidence that the proxy itself is unhealthy.
                    resp.raise_for_status()
                resolved = True
            except requests.exceptions.HTTPError:
                raise
            except (
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
            ):
                pool.record_failure(proxy)
                logger.warning(
                    "Proxy transport failed for %s; removing it from rotation",
                    proxies.redact_proxy(proxy),
                )
            except requests.exceptions.RequestException:
                pool.record_failure(proxy)
                logger.warning(
                    "Proxy request failed for %s; removing it from rotation",
                    proxies.redact_proxy(proxy),
                )

        if not resolved or not resp:
            raise ProxyException(
                f"Unable to fetch {url} through proxies after {attempts} attempts")

        return BeautifulSoup(resp.content, 'lxml')

    def extract_data(self, raw_data):
        """Should be implemented in subclass"""
        raise NotImplementedError

    # pylint: disable=unused-argument
    def get_results(self, search_url, max_pages=None):
        """Loads the exposes from the site, starting at the provided URL"""
        logger.debug("Got search URL %s", search_url)

        # load first page
        soup = self.get_page(search_url)

        # get data from first page using the crawler's bespoke parser
        entries = self.extract_data(soup)

        # Generic structured-data fallback: many sites the bespoke CSS parser
        # misses still publish JSON-LD (Schema.org) or a Next.js/Nuxt state blob.
        # When the bespoke parser finds nothing, try those before giving up.
        # This is purely additive — it never overrides a successful parse.
        if not entries and soup is not None:
            try:
                from openhouse.json_helpers import (
                    extract_jsonld_listings,
                    extract_next_data_listings,
                )
                entries = (
                    extract_jsonld_listings(soup, base_url=search_url)
                    or extract_next_data_listings(soup, base_url=search_url)
                )
                for entry in entries:
                    entry.setdefault("crawler", self.get_name())
            except Exception as exc:  # never let the fallback break a crawl
                logger.debug("Structured-data fallback failed for %s: %s", search_url, exc)
                entries = entries or []

        logger.debug('Number of found entries: %d', len(entries))
        return entries

    def crawl(self, url, max_pages=None):
        """Load as many exposes as possible from the provided URL"""
        if re.search(self.URL_PATTERN, url):
            try:
                return self.get_results(url, max_pages)
            except requests.exceptions.ConnectionError:
                logger.warning(
                    "Connection to %s failed.", url.split('/')[2])
                raise
        return []

    def get_name(self):
        """Returns the name of this crawler"""
        return type(self).__name__

    def get_expose_details(self, expose):
        """Loads additional detalis for an expose. Should be implemented in the subclass"""
        return expose

    @backoff.on_exception(wait_gen=backoff.constant,
                          exception=CaptchaUnsolvableError,
                          max_tries=3)
    def resolve_geetest(self, driver):
        """Resolve GeeTest Captcha"""
        data = re.findall(
            "geetest_validate: obj.geetest_validate,\n.*?data: \"(.*)\"",
            driver.page_source
        )[0]
        result = re.findall(
            r"initGeetest\({(.*?)}", driver.page_source, re.DOTALL)

        geetest = re.findall("gt: \"(.*?)\"", result[0])[0]
        challenge = re.findall("challenge: \"(.*?)\"", result[0])[0]
        try:
            captcha_response = self.captcha_solver.solve_geetest(
                geetest,
                challenge,
                driver.current_url
            )
            script = (f'solvedCaptcha({{geetest_challenge: "{captcha_response.challenge}",'
                      f'geetest_seccode: "{captcha_response.sec_code}",'
                      f'geetest_validate: "{captcha_response.validate}",'
                      f'data: "{data}"}});')
            driver.execute_script(script)
            sleep(2)
        except CaptchaUnsolvableError:
            driver.refresh()
            raise
        except NotImplementedError as error:
            driver.refresh()
            raise UnsupportedChallengeError(
                detect_challenge(driver.page_source)
                or ChallengeOutcome(
                    ChallengeType.GEETEST,
                    ChallengeDisposition.PAUSE_SOURCE,
                )
            ) from error

    # pylint: disable=too-many-locals
    @backoff.on_exception(wait_gen=backoff.constant,
                        exception=CaptchaUnsolvableError,
                        max_tries=3)
    def resolve_awsawf(self, driver):
        """Resolve AWS WAF Captcha"""

        # Intercept background network traffic via log sniffing
        sleep(2)
        logs = [json.loads(lr["message"])["message"] for lr in driver.get_log("performance")]

        def log_filter(log_):
            return (
                # is an actual response
                log_["method"] == "Network.responseReceived"
                # and json
                and "json" in log_["params"]["response"]["mimeType"]
            )

        context = None
        iv = None
        for log in filter(log_filter, logs):
            request_id = log["params"]["requestId"]
            resp_url = log["params"]["response"]["url"]
            if "problem" in resp_url and "awswaf" in resp_url:
                response = driver.execute_cdp_cmd(
                    "Network.getResponseBody", {"requestId": request_id}
                )
                response_json = json.loads(response["body"])
                iv = response_json["state"]["iv"]
                context = response_json["state"]["payload"]
                sitekey = response_json["key"]
        if context is None or iv is None:
            raise CaptchaUnsolvableError("Unable to find captcha data in logs")

        sitekey = re.findall(
            r"apiKey: \"(.*?)\"", driver.page_source)[0]

        challenge = None
        challenge_matches = re.findall(r'src="([^"]*challenge\.js)"', driver.page_source)
        for match in challenge_matches:
            logger.debug("AWS WAF challenge script detected")
            challenge = match

        jsapi = None
        jsapi_matches = re.findall(r'src="([^"]*jsapi\.js)"', driver.page_source)
        for match in jsapi_matches:
            logger.debug("AWS WAF JS API script detected")
            jsapi = match

        if challenge is None or jsapi is None:
            raise CaptchaUnsolvableError("Unable to find challenge or JSApi value in page source")

        try:
            captcha = self.captcha_solver.solve_awswaf(
                sitekey,
                iv,
                context,
                challenge,
                jsapi,
                driver.current_url
            )
            old_cookie = driver.get_cookie('aws-waf-token')
            new_cookie = old_cookie
            new_cookie['value'] = captcha.token
            driver.delete_cookie('aws-waf-token')
            driver.add_cookie(new_cookie)
            sleep(1)
            driver.refresh()
        except CaptchaUnsolvableError:
            driver.refresh()
            raise
        except NotImplementedError as error:
            driver.refresh()
            raise UnsupportedChallengeError(
                detect_challenge(driver.page_source)
                or ChallengeOutcome(
                    ChallengeType.AWS_WAF,
                    ChallengeDisposition.PAUSE_SOURCE,
                )
            ) from error

    @backoff.on_exception(wait_gen=backoff.constant,
                          exception=CaptchaUnsolvableError,
                          max_tries=3)
    def resolve_recaptcha(self, driver, checkbox: bool, afterlogin_string: str = ""):
        """Resolve Captcha"""
        iframe_present = self._wait_for_iframe(driver)
        if checkbox is False and afterlogin_string == "" and iframe_present:
            google_site_key = driver \
                .find_element(By.CLASS_NAME, "g-recaptcha") \
                .get_attribute("data-sitekey")

            try:
                captcha_result = self.captcha_solver.solve_recaptcha(
                    google_site_key,
                    driver.current_url
                ).result

                driver.execute_script(
                    f'document.getElementById("g-recaptcha-response").innerHTML="{captcha_result}";'
                )

                #  Below function call can be different depending on the websites
                #  implementation. It is responsible for sending the promise that we
                #  get from recaptcha_answer. For now, if it breaks, it is required to
                #  reverse engineer it by hand. Not sure if there is a way to automate it.
                driver.execute_script(f'solvedCaptcha("{captcha_result}")')
                self._wait_until_iframe_disappears(driver)
            except CaptchaUnsolvableError:
                driver.refresh()
                raise
            except NotImplementedError as error:
                driver.refresh()
                raise UnsupportedChallengeError(
                    detect_challenge(driver.page_source)
                    or ChallengeOutcome(
                        ChallengeType.RECAPTCHA,
                        ChallengeDisposition.PAUSE_SOURCE,
                    )
                ) from error
        else:
            if checkbox:
                self._clickcaptcha(driver, checkbox)
            else:
                self._wait_for_captcha_resolution(
                    driver, checkbox, afterlogin_string)

    def _clickcaptcha(self, driver, checkbox: bool):
        driver.switch_to.frame(driver.find_element(By.TAG_NAME, "iframe"))
        recaptcha_checkbox = driver.find_element(By.CLASS_NAME,
            "recaptcha-checkbox-checkmark")
        recaptcha_checkbox.click()
        self._wait_for_captcha_resolution(driver, checkbox)
        driver.switch_to.default_content()

    def _wait_for_captcha_resolution(self, driver, checkbox: bool, afterlogin_string=""):
        if checkbox:
            try:
                WebDriverWait(driver, 120).until(
                    EC.visibility_of_element_located(
                        (By.CLASS_NAME, "recaptcha-checkbox-checked"))
                )
            except TimeoutException:
                logger.warning(
                    "Selenium.Timeoutexception when waiting for captcha to appear")
        else:
            xpath_string = f"//*[contains(text(), '{afterlogin_string}')]"
            try:
                WebDriverWait(driver, 120) \
                    .until(EC.visibility_of_element_located((By.XPATH, xpath_string)))
            except TimeoutException:
                logger.warning(
                    "Selenium.Timeoutexception when waiting for captcha to disappear")

    def _wait_for_iframe(self, driver: Chrome):
        """Wait for iFrame to appear"""
        try:
            iframe = WebDriverWait(driver, 10).until(EC.visibility_of_element_located(
                (By.CSS_SELECTOR, "iframe[src^='https://www.google.com/recaptcha/api2/anchor?']")))
            return iframe
        except NoSuchElementException:
            logger.info(
                "No iframe found, therefore no chaptcha verification necessary")
            return None
        except TimeoutException:
            logger.info(
                "Timeout waiting for iframe element - no captcha verification necessary?")
            return None

    def _wait_until_iframe_disappears(self, driver: Chrome):
        """Wait for iFrame to disappear"""
        try:
            WebDriverWait(driver, 10).until(EC.invisibility_of_element(
                (By.CSS_SELECTOR, "iframe[src^='https://www.google.com/recaptcha/api2/anchor?']")))
        except NoSuchElementException:
            logger.warning("Element not found")
