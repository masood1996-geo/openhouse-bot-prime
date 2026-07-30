"""Offline test for the rebuilt InBerlinWohnen HTML parser.

The legacy ``flavor-developer.php`` JSON API was retired; the wohnungsfinder
now renders municipal listings server-side. This fixture mirrors that DOM.
"""
import unittest

from bs4 import BeautifulSoup

from openhouse.crawler.inberlinwohnen import InBerlinWohnen
from test.utils.config import StringConfig


RENDERED_PAGE = """
<html><body>
  <div class="results">
    <div class="md:flex pb-6">
      <img src="/img/images/apartments/a.webp" alt="Wohnungsbild" />
      <div class="details">
        <span>Adresse: Dörpfeldstraße 53, 12489, Treptow-Köpenick</span>
        <span>Zimmeranzahl: 2,0</span>
        <span>Wohnfläche: 71,02 m²</span>
        <span>Kaltmiete: 551,83 €</span>
      </div>
      <a href="https://stadtundland.de/wohnungssuche/1001/7827/00034">Zum Exposé</a>
    </div>
    <div class="md:flex pb-6">
      <img src="/img/images/apartments/b.webp" alt="Wohnungsbild" />
      <div class="details">
        <span>Adresse: Daumstraße 64, 13599, Spandau</span>
        <span>Zimmeranzahl: 4,0</span>
        <span>Wohnfläche: 87,50 m²</span>
        <span>Kaltmiete: 831,25 €</span>
      </div>
      <a href="https://www.gewobag.de/fuer-mietinteressentinnen/mietangebote/wohnung/expose/9">Zum Exposé</a>
    </div>
  </div>
  <footer>
    <a href="https://www.wbm.de/">WBM</a>
    <a href="https://www.howoge.de/">HOWOGE</a>
  </footer>
</body></html>
"""


class InBerlinWohnenTest(unittest.TestCase):

    def setUp(self):
        self.crawler = InBerlinWohnen(StringConfig(string="urls: []"))

    def test_parses_rendered_cards(self):
        soup = BeautifulSoup(RENDERED_PAGE, "lxml")
        entries = self.crawler.extract_data(soup)
        # Two real cards; the footer company-logo links must NOT become listings.
        self.assertEqual(len(entries), 2)
        by_company = {e["title"].split("]")[0].lstrip("["): e for e in entries}
        self.assertIn("Stadt und Land", by_company)
        self.assertIn("Gewobag", by_company)
        sul = by_company["Stadt und Land"]
        self.assertEqual(sul["rooms"], "2,0")
        self.assertIn("71,02", sul["size"])
        self.assertIn("551,83", sul["price"])
        self.assertIn("Dörpfeldstraße", sul["address"])
        self.assertTrue(sul["url"].startswith("https://stadtundland.de/"))

    def test_no_footer_false_positives(self):
        soup = BeautifulSoup(RENDERED_PAGE, "lxml")
        entries = self.crawler.extract_data(soup)
        urls = {e["url"] for e in entries}
        self.assertNotIn("https://www.wbm.de/", urls)
        self.assertNotIn("https://www.howoge.de/", urls)


if __name__ == "__main__":
    unittest.main()
