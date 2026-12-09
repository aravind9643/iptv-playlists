"""Unit tests for the playlist tools. Run:  python -m unittest discover -s tests -v

No network access: TV guide and logo data are faked.
"""
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "common"))
import m3u  # noqa: E402
import epg  # noqa: E402


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


organize = load("tools/bhoomtv/organize-playlist.py", "organize")
check = load("tools/common/check-streams.py", "check")
RULES_PATH = os.path.join(ROOT, "tools", "bhoomtv", "rules.json")


class M3UTest(unittest.TestCase):
    def test_round_trip(self):
        entries = [m3u.Entry("Zee Telugu HD (1)", "http://a/1.m3u8", {"tvg-name": "Zee Telugu HD", "group-title": "Telugu | Entertainment"}),
                   m3u.Entry("NTV", "http://b/2.m3u8", {"tvg-id": "NTVTelugu.in", "tvg-name": "NTV", "group-title": "Telugu | News"})]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.m3u")
            m3u.write(p, entries, {"url-tvg": "http://guide"}, ["Built test"])
            header, back = m3u.read(p)
            text = open(p, encoding="utf-8").read()
        self.assertEqual(header, {"url-tvg": "http://guide"})
        self.assertIn("# Built test", text)
        self.assertEqual([(e.title, e.url, e.group) for e in back], [(e.title, e.url, e.group) for e in entries])
        self.assertEqual(back[1].attrs["tvg-id"], "NTVTelugu.in")

    def test_quotes_in_names_do_not_break_lines(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.m3u")
            m3u.write(p, [m3u.Entry('A "B"', "http://u", {"tvg-name": 'A "B"'})])
            self.assertEqual(m3u.read(p)[1][0].name, "A 'B'")

    def test_norm(self):
        self.assertEqual(m3u.norm("Food & Health (2) [Geo]"), "foodandhealth")
        self.assertEqual(m3u.norm("CN HD+"), "cnhdplus")

    def test_stats(self):
        es = [m3u.Entry("a (1)", "u1", {"tvg-name": "a", "group-title": "g"}), m3u.Entry("a (2)", "u2", {"tvg-name": "a", "group-title": "g"})]
        self.assertEqual(m3u.stats(es), {"streams": 2, "channels": 1, "groups": 1})


class EPGTest(unittest.TestCase):
    def setUp(self):
        guide = {"ZEETELUGU.in": ["ZEE TELUGU"], "STARMAA.in": ["STAR MAA"], "NTVTelugu.in": ["NTV Telugu"], "ETV.in": ["ETV"]}
        self.index = [epg.build_index(guide)]

    def test_suffix_and_prefix_variants(self):
        self.assertEqual(epg.match("Zee Telugu HD", self.index), "ZEETELUGU.in")
        self.assertEqual(epg.match("Maa TV HD", self.index), "STARMAA.in")       # "STAR MAA" -> "maa"
        self.assertEqual(epg.match("NTV Telugu", self.index), "NTVTelugu.in")
        self.assertIsNone(epg.match("Some Local Channel", self.index))

    def test_manual_id_wins(self):
        self.assertEqual(epg.match("ETV Music", self.index, {"ETV Music": "ETVAbhiruchi.in"}), "ETVAbhiruchi.in")


class OrganizeTest(unittest.TestCase):
    def entry(self, title, group, name=None):
        return m3u.Entry(title, "http://x", {"tvg-name": name or title.split(" (")[0], "group-title": group})

    def test_real_name_uses_stream_label(self):
        e = self.entry("Tollywood Max (Zee Telugu HD - Stream 2)", "Telugu TV", "Tollywood Max")
        self.assertEqual(organize.real_name(e), ("Zee Telugu HD", False))

    def test_real_name_geo_and_backup_numbers(self):
        self.assertEqual(organize.real_name(self.entry("ETV Beats (ETV Beats - Geo Locked)", "Telugu TV", "ETV Beats")), ("ETV Beats", True))
        self.assertEqual(organize.real_name(self.entry("NTV (2)", "Telugu | News", "NTV")), ("NTV", False))

    def test_classify_site_categories(self):
        self.assertEqual(organize.classify("TV9 Telugu", self.entry("TV9 Telugu", "Telugu News")), ("Telugu", "News"))
        self.assertEqual(organize.classify("Maa Movies HD", self.entry("Maa Movies HD", "Telugu TV")), ("Telugu", "Movies"))
        self.assertEqual(organize.classify("Gemini Music", self.entry("Gemini Music", "Music")), ("Telugu", "Music"))

    def test_classify_keeps_already_organized_groups(self):
        self.assertEqual(organize.classify("X", self.entry("X", "Tamil | Devotional")), ("Tamil", "Devotional"))


class CheckerTest(unittest.TestCase):
    def test_renumber_after_removal(self):
        es = [m3u.Entry("NTV (2)", "u2", {"tvg-name": "NTV", "group-title": "g"}),
              m3u.Entry("NTV (3) [Geo]", "u3", {"tvg-name": "NTV", "group-title": "g"}),
              m3u.Entry("Solo (4)", "u4", {"tvg-name": "Solo", "group-title": "g"})]
        check.renumber(es)
        self.assertEqual([e.title for e in es], ["NTV (1)", "NTV (2) [Geo]", "Solo"])


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.rules = json.load(open(RULES_PATH, encoding="utf-8"))

    def test_regexes_compile_and_languages_known(self):
        langs = set(self.rules["languages"])
        for key in ("language_keywords", "genre_keywords"):
            for value, rx in self.rules[key]:
                re.compile(rx, re.I)
        for lang, _ in self.rules["language_keywords"]:
            self.assertIn(lang, langs)
        for cat, (lang, genre) in self.rules["site_categories"].items():
            self.assertTrue(lang is None or lang in langs, cat)
            self.assertTrue(genre is None or genre in self.rules["genres"], cat)

    def test_builder_has_current_rules(self):
        src = open(os.path.join(ROOT, "tools", "bhoomtv", "playlist-builder.user.js"), encoding="utf-8").read()
        embedded = json.loads(re.search(r"const RULES = (\{.*\});", src).group(1))
        expected = {k: v for k, v in self.rules.items() if not k.startswith("_")}
        expected["epg"] = {k: v for k, v in expected["epg"].items() if not k.startswith("_")}
        self.assertEqual(embedded, expected, "run: python tools/bhoomtv/sync-builder-rules.py")


class ReportsAndSite(unittest.TestCase):
    def test_changes_and_coverage(self):
        sys.path.insert(0, os.path.join(ROOT, "tools", "bhoomtv"))
        import reports
        with tempfile.TemporaryDirectory() as d:
            old, reports.OUT = reports.OUT, d
            try:
                added, gone = reports.changes({"A", "B"}, {"B", "C"})
                self.assertEqual((added, gone), (["C"], ["A"]))
                es = [m3u.Entry("X", "http://x", {"tvg-id": "X.in", "group-title": "Telugu | News"}),
                      m3u.Entry("Y", "http://y", {"group-title": "Telugu | News"})]
                self.assertEqual(reports.epg_coverage(es), (1, 2))
                reports.history(es, 3)
                reports.history(es, 0)
                rows = [l for l in open(os.path.join(d, "history.md"), encoding="utf-8") if l.startswith("| 2")]
                self.assertEqual(len(rows), 2)
            finally:
                reports.OUT = old

    def test_site_short_names_are_unique(self):
        spec = importlib.util.spec_from_file_location("build_site", os.path.join(ROOT, "tools", "build-site.py"))
        site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(site)
        names = [n for n, _ in site.collect()]
        self.assertEqual(len(names), len(set(names)))
        if names:                                    # no playlists in a fresh clone (they are built, not committed)
            self.assertIn("all.m3u", names)


class IptvOrgAndSpelling(unittest.TestCase):
    def test_clean_name(self):
        import iptv_org
        self.assertEqual(iptv_org.clean_name("6 TV Telugu (576p) [Not 24/7]"), ("6 TV Telugu", False))
        self.assertEqual(iptv_org.clean_name("Zee News (1080p) [Geo-blocked]"), ("Zee News", True))

    def test_spelling_variants_meet(self):
        a, b = set(epg._variants("Mahaa Bhakti")), set(epg._variants("Mahaa Bhakthi"))
        self.assertTrue(a & b)
        self.assertNotIn("news", epg._variants("Star News"))      # generic leftovers are never used


class NumbersAndHide(unittest.TestCase):
    def test_numbers_are_stable_and_per_language(self):
        spec = importlib.util.spec_from_file_location("upd", os.path.join(ROOT, "tools", "bhoomtv", "update-playlists.py"))
        upd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(upd)
        with tempfile.TemporaryDirectory() as d:
            upd.NUMBERS = os.path.join(d, "n.json")
            es = [m3u.Entry("A", "u1", {"tvg-name": "A", "group-title": "Telugu"}),
                  m3u.Entry("B", "u2", {"tvg-name": "B", "group-title": "Tamil"})]
            first = [e.attrs["tvg-chno"] for e in upd.number_channels(es)]
            self.assertEqual(first[0], "1001")
            es2 = [m3u.Entry("C", "u3", {"tvg-name": "C", "group-title": "Telugu"})] + es
            again = {e.name: e.attrs["tvg-chno"] for e in upd.number_channels(es2)}
            self.assertEqual((again["A"], again["B"]), tuple(first))
            self.assertEqual(again["C"], "1002")


if __name__ == "__main__":
    unittest.main()
