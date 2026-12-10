import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path

from module_support import load_module


class PostersTests(unittest.TestCase):
    m = load_module("cinema")
    JPG = b"\xff\xd8\xff\xe0" + b"0" * 50

    def make(self, tmp, http):
        from apogeus.modsystem import ImageText
        cmds = {}

        class Api:
            data_dir = Path(tmp)

            def command(self, name, help):
                return lambda fn: cmds.setdefault(name, fn)

            def http(self, method, url, **kw):
                return http(url)

            def images(self, text, images):
                return ImageText(text, images)
        self.m.setup(Api())
        return cmds["poster"]

    def search(self, results):
        return lambda url: (200, json.dumps({"results": results}).encode()) if "search" in url else (200, self.JPG)

    def test_parse_args(self):
        self.assertEqual(self.m.parse_args("Матрица, 1999"), ("Матрица", "1999"))
        self.assertEqual(self.m.parse_args("Бойцовский клуб"), ("Бойцовский клуб", ""))
        self.assertEqual(self.m.parse_args("2001: Космическая одиссея, 1968"), ("2001: Космическая одиссея", "1968"))

    def test_pick_matches_year_and_skips_bad_paths(self):
        r = [{"media_type": "person", "poster_path": "/abcdef.jpg"},
             {"media_type": "movie", "release_date": "2003-05-01", "poster_path": "/abcdef.jpg"},
             {"media_type": "movie", "release_date": "1999-03-31", "poster_path": "/../evil.jpg"},
             {"media_type": "tv", "first_air_date": "1999-01-01", "poster_path": "/good_1.jpg"}]
        self.assertEqual(self.m.pick(r, "1999")["poster_path"], "/good_1.jpg")
        self.assertIsNone(self.m.pick(r, "2010"))

    def test_found_returns_image_and_tmp_file(self):
        with tempfile.TemporaryDirectory() as t:
            cmd = self.make(t, self.search([{"media_type": "movie", "release_date": "1999-03-31",
                                             "poster_path": "/matrix1.jpg"}]))
            out = cmd("Матрица, 1999")
            self.assertEqual(out.images[0][1], self.JPG)
            self.assertEqual(len(list((Path(t) / "tmp").iterdir())), 1)

    def make_card(self, tmp, http):
        from apogeus.modsystem import CardText
        cmds = {}

        class Api:
            data_dir = Path(tmp)

            def command(self, name, help):
                return lambda fn: cmds.setdefault(name, fn)

            def http(self, method, url, **kw):
                return http(url)

            def card(self, text, name, svg):
                return CardText(text, name, svg)
        self.m.setup(Api())
        return cmds["poster"]

    def test_collection_card_valid_svg_no_filenames_missing_poster_is_text(self):
        import xml.etree.ElementTree as ET
        from apogeus.media.attachments import EXTERNAL_RE

        def http(url):
            if "search" in url:
                q = urllib.parse.unquote(url.rsplit("query=", 1)[1])
                res = [] if q == "Нечто" else [{"media_type": "movie", "release_date": "1999-03-31",
                                                 "poster_path": "/matrix1.jpg"}]
                return 200, json.dumps({"results": res}).encode()
            return 200, self.JPG
        with tempfile.TemporaryDirectory() as t:
            out = self.make_card(t, http)("Матрица, 1999 | киберпанк <и> &\nНечто, 1999 | нет постера\n")
        self.assertEqual(out.card_name, "poster_card.svg")
        ET.fromstring(out.card_svg)  # Valid XML with text escaped
        self.assertIsNone(EXTERNAL_RE.search(out.card_svg))
        self.assertEqual(out.card_svg.count("<image "), 1)
        self.assertIn("нет постера", out.card_svg)
        self.assertIn("киберпанк &lt;и&gt; &amp;", out.card_svg)
        for junk in (".jpg", "poster_", "matrix1", "/tmp"):
            self.assertNotIn(junk, out.card_svg)

    def test_collection_card_fits_chat_preview_ratio(self):
        import re
        card = self.m.collection_card([
            {"title": "Властелин колец: Возвращение короля", "year": "2003", "why": "длинное " * 30,
             "image": self.JPG} for _ in range(4)])
        w, h = map(int, re.search(r'width="(\d+)" height="(\d+)"', card).groups())
        self.assertLessEqual(h / w, 1.25)  # Aspect ratio <= 4:5 so Telegram does not crop the preview
        self.assertGreaterEqual(h, 1)

    def test_collection_without_any_poster_is_not_a_card(self):
        with tempfile.TemporaryDirectory() as t:
            out = self.make_card(t, self.search([]))("Нечто, 1900\nДругое, 1901\n")
        self.assertFalse(getattr(out, "card_svg", None))

    def test_no_key_or_network_is_quiet_text(self):
        from apogeus.gateway import GatewayError

        def no_key(url):
            raise GatewayError("нет секрета TMDB_API_KEY")
        with tempfile.TemporaryDirectory() as t:
            out = self.make(t, no_key)("Матрица, 1999")
            self.assertFalse(getattr(out, "images", None))
            self.assertNotIn("api_key", (Path(t) / "cinema.log").read_text(encoding="utf-8").replace("{secret", ""))

    def test_not_found_and_non_image_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertFalse(getattr(self.make(t, self.search([]))("Нечто, 1900"), "images", None))
        with tempfile.TemporaryDirectory() as t:
            def html(url):
                return (200, json.dumps({"results": [{"media_type": "movie", "release_date": "1999-01-01",
                                                      "poster_path": "/matrix1.jpg"}]}).encode()) \
                    if "search" in url else (200, b"<html>")
            self.assertFalse(getattr(self.make(t, html)("Матрица, 1999"), "images", None))


if __name__ == "__main__":
    unittest.main()
