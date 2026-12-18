"""The site prototype is generated from verified runs, offline, disclosed and unranked."""
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

import bench

ROOT = Path(bench.__file__).resolve().parent
sys.path.insert(0, str(ROOT / "site"))
import build as site  # noqa: E402


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.stack, self.links, self.ids = [], [], [], set()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag not in {"meta", "br"}:
            self.stack.append(tag)
        for key, value in attrs:
            if key in ("href", "src"):
                self.links.append(value)
            if key == "id":
                self.ids.add(value)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError(f"unbalanced markup at {tag}")


class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = site.gather()
        cls.out = site.build(Path(cls.tmp.name) / "dist", cls.data)
        cls.html = (cls.out / "index.html").read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def parse(self, markup):
        page = Page()
        page.feed(markup)
        page.close()
        self.assertFalse(page.stack)
        return page

    def test_offline_and_script_free(self):
        pages = [self.out / "index.html", *sorted((self.out / "reports").glob("*.html"))]
        self.assertEqual(len(pages), 4)
        for path in pages:
            markup = path.read_text(encoding="utf-8")
            page = self.parse(markup)
            self.assertNotIn("script", page.tags)
            self.assertNotIn("url(", markup)
            self.assertNotRegex(markup, r"https?://|@import|<link")
            for link in page.links:
                if link.startswith("#"):
                    self.assertIn(link[1:], page.ids, (path.name, link))
                else:
                    self.assertTrue((path.parent / link).resolve().is_file(), (path.name, link))

    def test_sponsor_disclosed_first(self):
        body = self.html.split("<body>", 1)[1]
        first = re.sub(r"<[^>]+>", " ", body[: body.index("<header")])
        self.assertIn("Amandil funds and operates", first)
        self.assertIn("failures included", first)
        self.assertIn('id="conduct"', self.html)

    def test_figures_come_from_runs(self):
        packs, configs, runs = self.data
        for (agent, pack), record in runs.items():
            score = record["score"]
            self.assertIn(f'{score["passed"]} / {score["total"]}', self.html)
            for case_id in score["failed_checks"]:
                self.assertIn(case_id, self.html)
        self.assertIn('<strong class="num">75</strong><span>synthetic cases</span>', self.html)
        self.assertIn('<strong class="num">0</strong><span>AI model results</span>', self.html)
        self.assertIn("3 forbidden", self.html)
        self.assertEqual(site.render(*self.data), self.html)

    def test_evidence_levels_and_no_ranking(self):
        self.assertEqual(self.html.count('class="lvl fixture">FIXTURE<'), 3)
        text = re.sub(r"<[^>]+>", " ", re.sub(r"<style>.*?</style>", "", self.html, flags=re.S)).lower()
        found = re.findall(r"\bwinner\b|leaderboard|\bbest\b|\btop[- ]ranked\b|rank(?:ed)? (?:first|#?1)|#1\b", text)
        self.assertEqual(found, [])
        self.assertIn("are not ranked", self.html)
        self.assertIn("None yet", self.html)


if __name__ == "__main__":
    unittest.main()
