"""Offline tests for the improved CooperativeCrawler heuristics."""
import unittest

from bs4 import BeautifulSoup

from openhouse.crawler.cooperative import CooperativeCrawler
from test.utils.config import StringConfig


TABLE_PAGE = """
<html><body>
<table>
  <tr><th>Objekt</th><th>Zimmer</th><th>Fläche</th><th>Miete</th></tr>
  <tr>
    <td><a href="/wohnung/123">Wohnung Lichtenberg</a></td>
    <td>2 Zimmer</td><td>55 m²</td><td>450 €</td>
  </tr>
  <tr>
    <td><a href="/wohnung/456">Wohnung Marzahn</a></td>
    <td>3 Zimmer</td><td>72 m²</td><td>610 €</td>
  </tr>
</table>
</body></html>
"""

PDF_PAGE = """
<html><body>
<h1>Unsere Genossenschaft</h1>
<p>Hier finden Sie unsere aktuellen Angebote:</p>
<a href="/files/Wohnungsangebote.pdf">Aktuelle Wohnungsangebote (PDF)</a>
</body></html>
"""


class CooperativeCrawlerTest(unittest.TestCase):

    def setUp(self):
        self.crawler = CooperativeCrawler(StringConfig(string="urls: []"))

    def test_parses_table_rows(self):
        soup = BeautifulSoup(TABLE_PAGE, "lxml")
        entries = self.crawler.extract_data(soup, base_url="https://coop.example/")
        self.assertEqual(len(entries), 2)
        urls = {e["url"] for e in entries}
        self.assertIn("https://coop.example/wohnung/123", urls)
        first = next(e for e in entries if e["url"].endswith("/123"))
        self.assertEqual(first["rooms"], "2")
        self.assertIn("55", first["size"])
        self.assertIn("450", first["price"])

    def test_pdf_fallback(self):
        soup = BeautifulSoup(PDF_PAGE, "lxml")
        entries = self.crawler.extract_data(soup, base_url="https://coop.example/")
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]["url"].endswith("Wohnungsangebote.pdf"))


if __name__ == "__main__":
    unittest.main()
