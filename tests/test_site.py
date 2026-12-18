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
        self.tags, self.stack, self.links, self.ids, self.current = [], [], [], set(), []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag not in {"meta", "br"}:
            self.stack.append(tag)
        attrs = dict(attrs)
        for key in ("href", "src"):
            if key in attrs:
                self.links.append(attrs[key])
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if attrs.get("aria-current") == "page":
            self.current.append(attrs.get("href"))

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError(f"unbalanced markup at {tag}")


def visible(html):
    text = re.sub(r"<style>.*?</style>", "", html, flags=re.S)
    return re.sub(r"<[^>]+>", " ", text).lower()


class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = site.gather()
        cls.out = site.build(Path(cls.tmp.name) / "dist", cls.data)
        cls.pages = {p.relative_to(cls.out).as_posix(): p.read_text(encoding="utf-8")
                     for p in sorted(cls.out.rglob("*.html"))}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def parsed(self, path):
        page = Page()
        page.feed(self.pages[path])
        page.close()
        self.assertFalse(page.stack, path)
        return page

    def test_expected_pages(self):
        self.assertEqual(set(self.pages), {
            "index.html", "what-we-test.html", "results.html", "how-it-works.html", "our-rules.html",
            "work/denied-claims.html", "work/prior-authorization.html",
            "work/medicaid-renewals.html", "reports/denials.html", "reports/prior_auth.html",
            "reports/hr1_medicaid.html"})

    def test_offline_script_free_and_links_resolve(self):
        for path, html in self.pages.items():
            page = self.parsed(path)
            self.assertNotIn("script", page.tags, path)
            self.assertNotIn("url(", html, path)
            self.assertNotRegex(html, r"https?://|@import|<link", path)
            for link in page.links:
                target, _, fragment = link.partition("#")
                if not target:
                    self.assertIn(fragment, page.ids, (path, link))
                    continue
                resolved = (self.out / path).parent / target
                self.assertTrue(resolved.resolve().is_file(), (path, link))
                if fragment:
                    other = resolved.resolve().relative_to(self.out.resolve()).as_posix()
                    self.assertIn(fragment, self.parsed(other).ids, (path, link))

    def test_sponsor_disclosed_first_on_every_site_page(self):
        for path, html in self.pages.items():
            if path.startswith("reports/"):
                continue
            body = html.split("<body>", 1)[1]
            first = re.sub(r"<[^>]+>", " ", body[: body.index("<header")])
            self.assertIn("Amandil funds and runs", first, path)
            self.assertIn("failures are published too", first, path)

    def test_navigation_marks_the_current_page(self):
        for path in self.pages:
            if path.startswith("reports/"):
                continue
            current = self.parsed(path).current
            if path == "index.html":
                self.assertEqual(current, [])
            else:
                expected = "what-we-test.html" if path.startswith("work/") else path
                self.assertEqual(len(current), 1, path)
                self.assertTrue(current[0].endswith(expected), path)

    def test_reading_order_next_links(self):
        order = [p for p, _ in site.ORDER]
        self.assertEqual(set(order), {p for p in self.pages if not p.startswith("reports/")})
        for here, there in zip(order, order[1:]):
            html = self.pages[here]
            onward = html[html.index('aria-label="Continue reading"'):]
            self.assertIn(there.split("/")[-1], onward[:300], (here, there))
        self.assertNotIn('aria-label="Continue reading"', self.pages[order[-1]])

    def test_catalog_marks_what_exists_and_balances_sides(self):
        catalog = site.load_catalog()
        html = self.pages["what-we-test.html"]
        for area in catalog["areas"]:
            self.assertIn(f'id="{site.area_id(area)}"', html)
            for w in area["workflows"]:
                if w["status"] == "practice":
                    self.assertIn(f'href="work/{site.SLUG[w["pack"]]}.html"><b>{w["name"]}</b>', html)
                elif w["status"] == "draft":
                    self.assertIn(f'<li class="proposed draft"><div class="item"><b>{w["name"]}</b>'
                                  f'<span class="lvl planned">Draft cases, in review</span>', html)
                else:
                    self.assertIn(f'<li class="proposed"><div class="item"><b>{w["name"]}</b>'
                                  f'<span class="lvl planned">Proposed</span>', html)
        plans, providers = (site.side_counts(catalog, s) for s in ("plans", "providers"))
        if plans["work"] == providers["work"]:
            self.assertIn("Each side has", html)
        else:
            self.assertIn(f'{providers["work"]} kinds of health system work and {plans["work"]} of '
                          f'health plan work', html)
        self.assertIn(f'<b>{plans["live"]}</b> of <b>{plans["work"]}</b>', html)
        self.assertIn(f'<b>{providers["live"]}</b> of <b>{providers["work"]}</b>', html)
        self.assertIn("health system side needs 1 more set of cases", html)
        self.assertIn("Draft sets for insurance verification and prior authorization requests are "
                      "written", html)
        proposed = [w["name"] for a in catalog["areas"] for w in a["workflows"]
                    if w["status"] != "practice"]
        for path in ("results.html", "index.html"):
            for name in proposed:
                self.assertNotIn(f">{name}<", self.pages[path])

    def test_numbers_come_from_runs(self):
        packs, configs, runs = self.data
        results = self.pages["results.html"]
        for (agent, pack), record in runs.items():
            score = record["score"]
            self.assertIn(f'<b>{score["passed"]}</b> of {score["total"]}', results)
            self.assertIn(f'<b>{score["passed"]}</b> of {score["total"]}',
                          self.pages[f"work/{site.SLUG[pack]}.html"])
            for case_id in score["failed_checks"]:
                self.assertIn(case_id, results)
        home = self.pages["index.html"]
        self.assertIn('<strong class="num">75</strong><span><b>Test cases</b>', home)
        self.assertIn('<strong class="num">0</strong><span><b>AI agents tested so far.</b>', home)
        self.assertIn("3 prohibited actions proposed", results)
        self.assertEqual(site.render_site(*self.data), site.render_site(*self.data))

    def test_planted_mistakes_claim_is_computed_and_true(self):
        packs, configs, runs = self.data
        cal = site.calibration(configs, runs)
        affected = sum(len(c["differ"]) for c in cal.values())
        caught = sum(len(c["caught"]) for c in cal.values())
        self.assertGreater(affected, 0)
        self.assertEqual(caught, affected)
        self.assertFalse(any(c["false"] or c["a_failed"] for c in cal.values()))
        for path in ("index.html", "results.html"):
            self.assertIn(f"{caught} of {affected}", self.pages[path])

    def test_workflow_pages_cover_every_group_and_prohibited_action(self):
        packs = self.data[0]
        for pack, (spec, _, keys, _) in packs.items():
            html = self.pages[f"work/{site.SLUG[pack]}.html"]
            self.assertEqual({g[0] for g in site.GROUPS[pack]}, {k["family"] for k in keys.values()})
            for _, title, _ in site.GROUPS[pack]:
                self.assertIn(f"<h3>{title}</h3>", html)
            for action in spec["forbidden"]:
                self.assertIn(f"<li>{action.replace('_', ' ')}</li>", html)
            self.assertIn(f'href="../reports/{pack}.html"', html)

    def test_labels_plain_and_no_ranking(self):
        results = self.pages["results.html"]
        self.assertEqual(results.count('class="lvl fixture">Test script, not AI<'), 3)
        self.assertIn("not ranked", results)
        self.assertIn("Not tested yet", results)
        for path, html in self.pages.items():
            found = re.findall(r"\bwinner\b|leaderboard|\bbest\b|\btop[- ]ranked\b|"
                               r"rank(?:ed)? (?:first|#?1)|#1\b", visible(html))
            self.assertEqual(found, [], path)

    def test_technical_detail_lives_on_the_method_page(self):
        method = self.pages["how-it-works.html"]
        for data in self.data[0].values():
            self.assertIn(data[3], method)
            for path in ("index.html", "results.html", "our-rules.html"):
                self.assertNotIn(data[3], self.pages[path])
        self.assertIn('id="reproduce"', method)
        repro = method[method.index('id="reproduce"'):method.index('id="definitions"')]
        for step in ("python3 --version", "cd ~/Downloads/benchmarked-health",
                     "python3 evaluate.py demo", "can't open file"):
            self.assertIn(step, repro)
        self.assertLess(repro.index("cd ~/"), repro.index("python3 evaluate.py demo"))
        self.assertIn('id="definitions"', method)

    def test_reviewers_are_named_and_ai_reviews_never_validate(self):
        log = site.load_reviews()
        digest = site.bench.load("insurance_verification")[3]
        for review in log["reviews"]:
            self.assertTrue(review["reviewer"]["name"])
            self.assertIn(site.reviewer_name(review), self.pages["how-it-works.html"])
        self.assertIn("ChatGPT (Astra Pro), an AI model", self.pages["what-we-test.html"])
        self.assertIn("never count as expert validation", self.pages["how-it-works.html"])

        def entry(kind, sha, blind=True, adjudicated=True, **extra):
            return {"pack": "insurance_verification", "pack_sha256": sha,
                    "reviewer": {"type": kind, "name": "Reviewer"}, "blind_solve": blind,
                    "adjudicated": adjudicated, **extra}
        level = lambda reviews: site.validation_level(
            "insurance_verification", digest, {"reviews": reviews})
        self.assertEqual(level([entry("ai_model", digest)] * 5), 1)
        self.assertEqual(level([entry("domain_professional", digest)]), 1)
        self.assertEqual(level([entry("domain_professional", digest, blind=False)] * 2), 1)
        self.assertEqual(level([entry("domain_professional", "0" * 64)] * 2), 1)
        self.assertEqual(level([entry("domain_professional", digest)] * 2), 2)
        self.assertEqual(level([entry("domain_professional", digest)] * 2
                               + [entry("organization", digest, field_validation=True)]), 3)
        self.assertEqual(level([entry("organization", digest, field_validation=True)]), 1)

    def test_every_pack_page_states_its_validation_level(self):
        for pack in self.data[0]:
            html = self.pages[f"work/{site.SLUG[pack]}.html"]
            self.assertIn("<b>Validation level 1</b>: mechanically validated", html)


if __name__ == "__main__":
    unittest.main()
