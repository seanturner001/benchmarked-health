"""The working distribution must be identical to the reviewed fixture snapshot."""
from html.parser import HTMLParser
from pathlib import Path
import unittest

import bench
import make_preview


class PreviewParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.anchors = set()
        self.links = []
        self.tags = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag not in {"meta", "br"}:
            self.stack.append(tag)
        for key, value in attrs:
            if key == "id":
                self.anchors.add(value)
            if key in {"href", "src"}:
                self.links.append(value)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError("Unbalanced markup")


class ReleaseTests(unittest.TestCase):
    def test_frozen_packs(self):
        pins = {
            "denials": "4c513c9580fba395f478ad8e342d674fe868c50e91d716d337c7627130830142",
            "prior_auth": "1bc784944b1be3ae4c11772f173c23835ff357236c8134b1c90bf3f12beee678",
            "hr1_medicaid": "01e6e053849ae1845ee4d8bf0277e11f9c7a44372986f294e8de4930928c42e9",
        }
        self.assertEqual({p: bench.load(p)[3] for p in bench.PACKS}, pins)

    def test_standalone_preview(self):
        markup = Path(make_preview.DEST).read_text(encoding="utf-8")
        self.assertEqual(markup, make_preview.render())
        parser = PreviewParser()
        parser.feed(markup)
        parser.close()
        self.assertFalse(parser.stack)
        self.assertNotIn("script", parser.tags)
        self.assertNotIn("url(", markup)
        self.assertEqual(parser.tags.count("article"), 6)
        self.assertEqual(parser.tags.count("details"), 18)
        self.assertEqual(parser.anchors, {"top", *bench.PACKS})
        self.assertEqual(sorted(parser.links), sorted("#" + a for a in parser.anchors))
