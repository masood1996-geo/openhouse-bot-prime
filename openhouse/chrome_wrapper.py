"""Chrome needs some special handling to work out where the correct
binary is, to attach the correct selenium chromedriver, and to set
the correct version number"""
import re
import subprocess
from typing import List
from sys import platform
import undetected_chromedriver as uc

from openhouse.logging import logger
from openhouse.exceptions import ChromeNotFound

CHROME_VERSION_REGEXP = re.compile(r'.* (\d+\.\d+\.\d+\.\d+)( .*)?')
WINDOWS_CHROME_REG_PATH = r'HKEY_CURRENT_USER\Software\Google\Chrome\BLBeacon'
WINDOWS_CHROME_REG_REGEXP = re.compile(r'\s*version\s*REG_SZ\s*(\d+)\..*')
CHROME_BINARY_NAMES = ['google-chrome', 'chromium', 'chrome', 'chromium-browser',
                       '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']

def get_command_output(args) -> List[str]:
    """Run a command and return stdout"""
    try:
        with subprocess.Popen(args,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    universal_newlines=True) as process:
            if process.stdout is None:
                return []
            return process.stdout.readlines()
    except FileNotFoundError:
        return []

def get_chrome_version() -> int:
    """Determine the correct name for the chrome binary"""
    for binary_name in CHROME_BINARY_NAMES:
        try:
            version_output = get_command_output([binary_name, '--version'])
            if not version_output:
                continue
            match = CHROME_VERSION_REGEXP.match(version_output[0])
            if match is None:
                continue
            return int(match.group(1).split('.')[0])
        except FileNotFoundError:
            pass
    try:
        # on Windows, Chrome doesn't respond to --version, but we can find
        # the version in the registry
        output = get_command_output(
            ['reg', 'query', WINDOWS_CHROME_REG_PATH, '/v', 'version']
        )
        version_matches = (WINDOWS_CHROME_REG_REGEXP.match(l) for l in output)
        version_matches = [m for m in version_matches if m is not None]
        if version_matches:
            return int(version_matches[0].group(1))
    except FileNotFoundError:
        pass
    raise ChromeNotFound()

def get_chrome_driver(driver_arguments):
    """Configure Chrome WebDriver with resilient startup and CDP commands."""
    import time as _time

    logger.info('Initializing Chrome WebDriver for crawler...')

    def _build_options():
        chrome_options = uc.ChromeOptions()  # pylint: disable=no-member
        # Stability flags — prevent crashes in headless/CI environments
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--disable-extensions")
        chrome_options.add_argument("--window-size=1920,1080")
        if platform == "darwin":
            chrome_options.add_argument("--headless")
        if driver_arguments is not None:
            for driver_argument in driver_arguments:
                chrome_options.add_argument(driver_argument)
        chrome_options.set_capability('goog:loggingPrefs', {'performance': 'ALL'})
        return chrome_options

    # Attempt 1: with detected Chrome version
    driver = None
    try:
        chrome_version = get_chrome_version()
        logger.info('Detected Chrome version: %d', chrome_version)
        driver = uc.Chrome(  # pylint: disable=no-member
            version_main=chrome_version, options=_build_options()
        )
    except Exception as e1:
        logger.warning('Chrome driver attempt 1 (version %s) failed: %s',
                       chrome_version if 'chrome_version' in dir() else '?', e1)
        # Attempt 2: let undetected_chromedriver auto-detect version
        try:
            logger.info('Retrying Chrome driver without version pinning...')
            driver = uc.Chrome(options=_build_options())  # pylint: disable=no-member
        except Exception as e2:
            logger.error('Chrome driver attempt 2 (auto-detect) also failed: %s', e2)
            raise

    # Give Chrome a moment to stabilize before sending CDP commands
    _time.sleep(1)

    # CDP commands are best-effort — don't crash the whole crawl if they fail
    try:
        driver.execute_cdp_cmd(
            "Network.setUserAgentOverride",
            {
                "userAgent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                )
            },
        )
    except Exception as e:
        logger.warning('CDP setUserAgentOverride failed (non-fatal): %s', e)

    try:
        driver.execute_cdp_cmd('Network.setBlockedURLs',
            {"urls": ["https://api.geetest.com/get.*"]})
        driver.execute_cdp_cmd('Network.enable', {})
    except Exception as e:
        logger.warning('CDP Network commands failed (non-fatal): %s', e)

    return driver
