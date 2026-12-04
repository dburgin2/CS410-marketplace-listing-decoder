"""Web page tests. They use the three example listings, not the full corpus."""

import json
from http.server import HTTPServer
from pathlib import Path
import threading
import unittest
from urllib.parse import quote
from urllib.request import urlopen

import app
from search import SearchEngine


ROOT = Path(__file__).resolve().parents[1]


def listings():
    return [json.loads(line) for line in (ROOT / "examples/web_listings.jsonl").read_text().splitlines() if line.strip()]


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.Handler.engine = SearchEngine(listings())
        cls.httpd = HTTPServer(("127.0.0.1", 0), app.Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.thread.join(timeout=2)
        cls.httpd.server_close()

    def setUp(self):
        app.Handler.engine = SearchEngine(listings())

    def fetch(self, path):
        with urlopen(self.base + path) as response:
            self.assertEqual(response.status, 200)
            return response.read().decode()

    def test_home_has_form_and_no_results(self):
        page = self.fetch("/")
        self.assertIn('name="q"', page)
        self.assertIn(">Search</button>", page)
        self.assertNotIn('class="result"', page)
        self.assertNotIn("matches from", page)

    def test_search_shows_facts_and_evidence(self):
        query = quote("desk under $200 and less than 48 inches wide with a solid wood top")
        page = self.fetch("/?q=" + query)
        self.assertIn("Compact writing desk", page)
        self.assertIn("$149.99", page)
        self.assertIn('class="badge confirmed"', page)
        self.assertIn("2 matches from 3 candidate listings", page)
        self.assertIn("Why it matched", page)
        self.assertIn("Solid wood top", page)
        self.assertIn("Needs review:", page)

    def test_requirements_are_readable(self):
        query = quote("desk under $200 and less than 48 inches wide with a solid wood top")
        page = self.fetch("/?q=" + query)
        self.assertIn("Requirements: price under $200, width under 48 in, solid wood top", page)

    def test_mode_and_ranker_stay_selected(self):
        page = self.fetch("/?q=" + quote("desk under $100") + "&mode=bm25&ranker=lm")
        self.assertIn('<option value="bm25" selected>', page)
        self.assertIn('<option value="lm" selected>', page)
        self.assertIn('class="badge not_checked"', page)
        self.assertIn('value="desk under $100"', page)

    def test_parser_error_is_shown(self):
        page = self.fetch("/?q=" + quote("desk under 48"))
        self.assertIn("Dimensions need an axis and a unit; prices need $ or 'dollars'.", page)
        self.assertNotIn('class="result"', page)

    def test_example_query_link(self):
        page = self.fetch("/")
        self.assertIn("nightstand at least 24 inches wide", page)
        self.assertIn("q=nightstand+at+least+24+inches+wide", page)

    def test_title_is_escaped(self):
        app.Handler.engine = SearchEngine([{
            "url": "https://example.com/listings/odd",
            "title": "Desk <script>alert(1)</script>",
            "description": "Price: $40; 36 inches wide.",
        }])
        page = self.fetch("/?q=" + quote("desk under $100"))
        self.assertIn("Desk &lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertNotIn("<script>", page)


if __name__ == "__main__":
    unittest.main()
