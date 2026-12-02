"""Fluxo de tradução do CK3 e preservação das marcações do jogo."""
import contextlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from ck2translator import cli, localisation
from ck2translator.translator import Cache, EchoBackend, Translator, mask


SOURCE = (
    'l_english: # idioma\r\n'
    ' intro "linha sem chave válida"\r\n'
    ' event.title: "Court gathers"\n'
    ' event.desc:12 "#color:{0.2,0.8,0.5};bold Royal court#! gains @prestige_icon! '
    "with [Concept('court', '[GetPlayer.GetName]')] and $GAIN|0$."
    '\\n\\"Tonight\\"" # comentário'
).encode("utf-8")


class CK3PipelineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = self.root / "config.ck3.toml"
        self.mod = self.root / "original"
        self.relative = Path("localization/replace/english/events/court_l_english.yml")
        self.original = self.mod / self.relative
        self.original.parent.mkdir(parents=True)
        self.original.write_bytes(SOURCE)
        (self.mod / "descriptor.mod").write_text(
            'name = "Côrte"\nremote_file_id = "123"\nreplace_path = "common/test"\n', encoding="utf-8-sig"
        )
        self.out = self.root / "saida_ck3"
        self.generated = self.out / "corte_ptbr"
        self.translated = self.generated / self.relative
        self.configure()

    def configure(self, settings=""):
        self.config.write_text(
            "[game]\nid='ck3'\nsupported_version='1.*'\n[model]\nbackend='echo'\n"
            "[translate]\nkeep_file=''\nglossary_file=''\nreplace_file=''\nsafety='normal'\n"
            f"{settings}\n[[mods]]\npath='original'\n",
            encoding="utf-8",
        )

    def run_cli(self, command, *args, expected=0):
        log = io.StringIO()
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            code = cli.main([command, "--config", str(self.config), *args])
        self.assertEqual(code, expected, log.getvalue())
        return log.getvalue()

    def test_overlay_round_trip_and_package(self):
        french = self.mod / "localization/french/other_l_french.yml"
        french.parent.mkdir()
        french.write_text('l_french:\n other: "La cour"\n', encoding="utf-8-sig")
        self.assertIn("2 textos", self.run_cli("scan"))
        self.assertIn("faltam 2", self.run_cli("status"))
        self.run_cli("terms")
        self.assertIn("linha 2 ignorada", self.run_cli("translate", "--limit", "1"))
        self.run_cli("translate")
        expected = SOURCE.replace(b"Court gathers", b"PT> Court gathers").replace(
            b'"#color:', b'"PT> #color:'
        )
        self.assertEqual(self.translated.read_bytes(), b"\xef\xbb\xbf" + expected)
        self.assertEqual(self.original.read_bytes(), SOURCE)
        self.assertFalse((self.generated / french.relative_to(self.mod)).exists())
        self.assertIn("reaproveitado(s) da saída", self.run_cli("translate"))
        self.assertIn("event.desc", self.run_cli("diff", "--find", "event.desc"))
        self.run_cli("verify")
        self.run_cli("package")

        internal = (self.generated / "descriptor.mod").read_text(encoding="utf-8")
        self.assertIn('dependencies = { "Côrte" }', internal)
        self.assertIn('supported_version = "1.*"', internal)
        self.assertNotIn("remote_file_id", internal)
        self.assertNotIn("replace_path", internal)
        with zipfile.ZipFile(self.out / "corte_ptbr.zip") as archive:
            self.assertEqual(archive.read("corte_ptbr/descriptor.mod").decode(), internal)
            self.assertIn(b'path = "mod/corte_ptbr"', archive.read("corte_ptbr.mod"))
            self.assertIn("INGLÊS", archive.read("LEIA-ME.txt").decode())
            self.assertIn(f"corte_ptbr/{self.relative.as_posix()}", archive.namelist())

    def test_verify_and_package_detect_corruption(self):
        self.run_cli("translate")
        output = self.translated.read_bytes()
        cases = (
            (output.replace(b"@prestige_icon!", b"@gold_icon!"), "escapes diferentes"),
            (output.replace(b"Royal court#!", b"#!Royal court"), "trecho formatado"),
            (output.replace(b"event.desc:12", b"event.desc:1"), "versão"),
            (output[3:], "arquivo CK3 de saída sem UTF-8 com BOM"),
        )
        for data, reason in cases:
            with self.subTest(reason=reason):
                self.translated.write_bytes(data)
                self.assertIn(reason, self.run_cli("verify", expected=1))
                self.run_cli("package", expected=1)
                self.assertFalse((self.out / "corte_ptbr.zip").exists())
        self.translated.unlink()
        self.assertIn("FALTA", self.run_cli("verify", expected=1))

    def test_inplace_overlap_and_distinct_language_rejected(self):
        self.assertIn("CK3 exige", self.run_cli("translate", "--mode", "inplace", expected=2))
        for setting in ("mode='inplace'", "write_columns=['french']", "output_dir='original/saida'"):
            with self.subTest(setting=setting):
                self.configure(setting)
                self.run_cli("translate", expected=2)
        self.assertEqual(self.original.read_bytes(), SOURCE)
        self.assertFalse(self.out.exists())

    def test_selected_language_uses_native_header_and_backend_language(self):
        self.configure("source_column='french'\nwrite_columns=['french']")
        relative = Path("localization/french/court_l_french.yml")
        french = self.mod / relative
        french.parent.mkdir()
        french.write_text('l_french:\n court: "Bienvenue à la cour"\n', encoding="utf-8-sig")
        self.run_cli("translate")
        self.assertIn('l_french:\n court: "PT> Bienvenue à la cour"',
                      (self.generated / relative).read_text(encoding="utf-8-sig"))
        self.assertFalse(self.translated.exists())
        self.run_cli("package")
        cfg = cli.load_config(str(self.config))
        with mock.patch.object(cli, "ArgosBackend") as backend:
            cli.build_backend(cfg, "argos")
        backend.assert_called_once_with("fr", "pt")


class CK3TokenTests(unittest.TestCase):
    def test_mask_keeps_ck3_tokens_whole(self):
        expression = "[Concept('court', '[GetPlayer.GetName]')]"
        text = f'#color:{{0.2,0.8,0.5}};bold Royal court#! {expression} @prestige_icon! $GAIN|0$\\n'
        masked, tokens = mask(text, token_re=localisation.token_pattern("ck3"))
        self.assertEqual(masked, "{1}Royal court{2} {3} {4} {5}{6}")
        self.assertEqual(tokens, ["#color:{0.2,0.8,0.5};bold ", "#!", expression,
                                  "@prestige_icon!", "$GAIN|0$", "\\n"])

    def test_translator_retries_bad_format_and_isolates_cache(self):
        source = "#bold Royal court#! wins."
        with Cache() as cache:
            backend = EchoBackend()
            backend.chat = mock.Mock(side_effect=["{2}A nobre corte {1}vence.", "{1}A nobre corte{2} vence."])
            translator = Translator(backend, cache, game="ck3")
            result = translator.translate(source)
            self.assertEqual(result.status, "ok")
            self.assertEqual(result.text, "#bold A nobre corte#! vence.")
            self.assertEqual(backend.chat.call_count, 2)
            self.assertEqual(translator.translate(source, dry=True).status, "cache")
            for game, language in (("ck3", "french"), ("ck2", "english"), ("eu4", "english")):
                other = Translator(backend, cache, game=game, source_column=language)
                self.assertEqual(other.translate(source, dry=True).status, "pendente")
