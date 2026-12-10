import tempfile
import unittest
from pathlib import Path
from unittest import mock

from module_support import plugin_home

from apogeus.app import App
from apogeus.assistant import WEATHERCARD_RE
from apogeus.llm.providers import EchoProvider
from apogeus.media import attachments as att
from apogeus.modsystem import CardText, Command


class TmpCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class WeatherCardDirectiveTests(TmpCase):
    SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>'

    def app(self, reply, handler=None):
        a = App(plugin_home(self.tmp, "leisure"), provider=EchoProvider(reply), send=lambda t: None)
        self.calls = []

        def default(args):
            self.calls.append(args)
            return CardText("погода", "weather.svg", self.SVG)
        a.registry.commands["weather"] = Command("weather", "x", handler or default, "leisure")
        return a

    def errors(self):
        p = self.tmp / "data" / "logs" / "errors.log"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def test_parsing(self):
        m = lambda s: [x for x in WEATHERCARD_RE.findall(s)]
        self.assertEqual(m("текст\n@weathercard"), [""])
        self.assertEqual(m("текст\n@weathercard  \n"), [""])
        self.assertEqual(m("@weathercard Москва"), ["Москва"])
        self.assertEqual(m("в тексте @weathercard не в начале строки"), [])
        self.assertEqual(m("@weathercards"), [])

    def test_card_sent_and_directive_hidden(self):
        a = self.app("Сегодня тепло.\n@weathercard")
        a.assistant.render = False
        r = a.assistant.handle_full("что с погодой?")
        self.assertEqual(r.text, "Сегодня тепло.")
        self.assertEqual(self.calls, [""])  # Without arguments
        self.assertEqual([f.name for f in r.files], ["weather.svg"])
        self.assertEqual(self.errors(), "")

    def test_params_not_executed(self):
        a = self.app("Ок\n@weathercard /disk ../../x")
        r = a.assistant.handle_full("погода")
        self.assertEqual(self.calls, [])
        self.assertEqual(r.files, [])
        self.assertNotIn("@weathercard", r.text)

    def test_only_first_directive(self):
        a = self.app("Ок\n@weathercard\n@weathercard")
        a.assistant.render = False
        r = a.assistant.handle_full("погода")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(r.files), 1)

    def test_render_error_text_still_sent_and_logged(self):
        a = self.app("Тепло.\n@weathercard")
        a.assistant.render = True
        with mock.patch.object(att, "render_svg", side_effect=att.AttachmentError("нет браузера")):
            r = a.assistant.handle_full("погода")
        self.assertEqual(r.text, "Тепло.")
        self.assertFalse(any(f.kind == "card" for f in r.files))
        self.assertIn("weathercard", self.errors())
        self.assertIn("рендер", self.errors())

    def test_command_failure_text_still_sent_and_logged(self):
        a = self.app("Тепло.\n@weathercard")
        with mock.patch.object(a.registry, "run_command", side_effect=RuntimeError("упала")):
            r = a.assistant.handle_full("погода")
        self.assertEqual(r.text, "Тепло.")
        self.assertEqual(r.files, [])
        self.assertIn("RuntimeError", self.errors())

    def test_no_card_returned_logged(self):
        a = self.app("Тепло.\n@weathercard", handler=lambda args: "Сначала задай город: /city <название>")
        r = a.assistant.handle_full("погода")
        self.assertEqual((r.text, r.files), ("Тепло.", []))
        self.assertIn("карточки нет", self.errors())

    def test_prompt_describes_directive(self):
        a = self.app("ok")
        system, _ = a.assistant.build_prompt("привет")
        self.assertIn("@weathercard", system)


class PosterDirectiveTests(TmpCase):
    def app(self, reply, handler=None, render=True):
        a = App(plugin_home(self.tmp, "cinema"), provider=EchoProvider(reply), send=lambda t: None)
        self.calls = []

        def default(args):
            self.calls.append(args)
            return CardText("Подборка", "poster_card.svg", "<svg xmlns='http://www.w3.org/2000/svg' width='100' height='100'/>")
        a.registry.commands["poster"] = Command("poster", "x", handler or default, "posters")
        a.assistant.render = render
        return a

    def test_posters_one_card_and_directives_hidden(self):
        a = self.app("Смотри:\n1. Матрица\n@poster Матрица, 1999 | киберпанк\n@poster Довод, 2020")
        with mock.patch("apogeus.assistant.att.render_svg", return_value=b"\x89PNG"):
            r = a.assistant.handle_full("посоветуй фильмы")
        self.assertEqual(r.text, "Смотри:\n1. Матрица")
        self.assertEqual(self.calls, ["Матрица, 1999 | киберпанк\nДовод, 2020\n"])  # Single call for the entire reply
        self.assertEqual([(f.kind, f.name) for f in r.files], [("card", "poster_card.png")])
        self.assertEqual(r.buttons, [])

    def test_limit_and_duplicates(self):
        a = self.app("\n".join(["Ок"] + [f"@poster Фильм{i}, 2000" for i in range(7)] + ["@poster фильм0, 2000 | снова"]))
        with mock.patch("apogeus.assistant.att.render_svg", return_value=b"\x89PNG"):
            r = a.assistant.handle_full("фильмы")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.calls[0].split("\n")) - 1, 4)
        self.assertEqual(len(r.files), 1)

    def test_render_failure_sends_text_only_no_svg_file(self):
        a = self.app("Ок\n@poster Нечто, 2000")
        with mock.patch("apogeus.assistant.att.render_svg", side_effect=att.AttachmentError("нет браузера")):
            r = a.assistant.handle_full("фильмы")
        self.assertEqual((r.text, r.files), ("Ок", []))
        self.assertIn("рендер карточки-подборки", (self.tmp / "data" / "logs" / "errors.log").read_text(encoding="utf-8"))

    def test_not_found_text_still_sent_without_errors(self):
        a = self.app("Ок\n@poster Нечто, 1900", handler=lambda args: "Обложку не нашёл")
        r = a.assistant.handle_full("фильмы")
        self.assertEqual((r.text, r.files), ("Ок", []))
        self.assertFalse((self.tmp / "data" / "logs" / "errors.log").exists())

    def test_module_failure_logged_text_sent(self):
        a = self.app("Ок\n@poster Нечто")
        with mock.patch.object(a.registry, "run_command", side_effect=RuntimeError("упала")):
            r = a.assistant.handle_full("фильмы")
        self.assertEqual((r.text, r.files), ("Ок", []))
        self.assertIn("RuntimeError", (self.tmp / "data" / "logs" / "errors.log").read_text(encoding="utf-8"))

    def test_prompt_describes_directive(self):
        system, _ = self.app("ok").assistant.build_prompt("привет")
        self.assertIn("@poster", system)

    def test_disabled_module_removes_directive_and_prompt(self):
        home = plugin_home(self.tmp, "cinema", "leisure")
        cfg = home / "config" / "apogeus.toml"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text('[modules]\ndisabled = ["cinema", "leisure"]\n', encoding="utf-8")
        a = App(home, provider=EchoProvider("ok"), send=lambda t: None)
        self.assertNotIn("poster", a.registry.directives)
        self.assertNotIn("weathercard", a.registry.directives)
        system, _ = a.assistant.build_prompt("привет")
        self.assertNotIn("@poster", system)
        self.assertNotIn("@weathercard", system)


if __name__ == "__main__":
    unittest.main()
