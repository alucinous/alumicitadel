import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from tools.install import expected_digest, install, main
from alumicitadel.presets import preset_names

class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.wheel = self.root / "alumicitadel-0.1.0a2.dev0-py3-none-any.whl"
        self.wheel.write_bytes(b"synthetic wheel bytes, never executed")
        self.hash = hashlib.sha256(self.wheel.read_bytes()).hexdigest()
        self.manifest = self.root / "SHA256SUMS.txt"
        self.manifest.write_text(self.hash+"  dist/"+self.wheel.name+"\n", encoding="ascii")
        self.dest = self.root / "new installation"

    def test_manifest_matches_published_format_and_bare_name(self):
        self.assertEqual(expected_digest(self.wheel,self.manifest),self.hash)
        self.manifest.write_text(self.hash+" *"+self.wheel.name+"\n", encoding="ascii")
        self.assertEqual(expected_digest(self.wheel,self.manifest),self.hash)

    def test_invalid_or_ambiguous_manifest_fails_before_destination(self):
        for value in ("", "invalid\n", self.hash+"  other.whl\n",
                      (self.hash+"  "+self.wheel.name+"\n")*2,
                      self.hash+"  ../"+self.wheel.name+"\n", "x"*65537):
            with self.subTest(value=value[:80]):
                self.manifest.write_text(value, encoding="ascii")
                with self.assertRaises(ValueError): install(self.wheel,self.manifest,self.dest)
                self.assertFalse(self.dest.exists())

    def test_mismatched_digest_never_creates_destination(self):
        self.wheel.write_bytes(b"changed bytes")
        with self.assertRaises(ValueError): install(self.wheel,self.manifest,self.dest)
        self.assertFalse(self.dest.exists())

    def test_existing_directory_untouched(self):
        self.dest.mkdir()
        sentinel=self.dest/"existing.txt";sentinel.write_text("preserve",encoding="ascii")
        with self.assertRaises(FileExistsError):install(self.wheel,self.manifest,self.dest)
        self.assertEqual(sentinel.read_text(encoding="ascii"),"preserve")
        self.assertEqual(list(self.dest.iterdir()),[sentinel])

    def test_failure_keeps_marker_and_never_reports_success(self):
        with patch("tools.install.venv.EnvBuilder") as builder:
            builder.return_value.create.side_effect=RuntimeError("synthetic failure")
            with self.assertRaises(RuntimeError):install(self.wheel,self.manifest,self.dest)
        self.assertTrue((self.dest/"INSTALL_INCOMPLETE").is_file())
        self.assertFalse((self.dest/"installation.json").exists())
        with self.assertRaises(FileExistsError):install(self.wheel,self.manifest,self.dest)

    def test_verified_file_and_isolated_command_sequence(self):
        with patch("tools.install.venv.EnvBuilder") as builder, patch("tools.install.subprocess.run") as run:
            run.side_effect=[type("R",(),{"stdout":""})(),type("R",(),{"stdout":json.dumps({"requested_checks_passed":True})})(),type("R",(),{"stdout":""})()]
            result=install(self.wheel,self.manifest,self.dest,"monarchy")
            builder.return_value.create.assert_called_once()
            self.assertEqual(len(run.call_args_list),3)
            first=run.call_args_list[0]
            self.assertIn("--no-index",first.args[0])
            self.assertIn("--no-deps",first.args[0])
            self.assertEqual(first.args[0][1],"-I")
            self.assertEqual(first.kwargs["cwd"],self.dest)
            self.assertIn("validate",run.call_args_list[1].args[0])
            self.assertEqual(run.call_args_list[2].args[0][-2:],["--template","monarchy"])
        self.assertTrue(result["offline_validation_passed"])
        self.assertFalse(result["services_started"])
        self.assertFalse((self.dest/"INSTALL_INCOMPLETE").exists())
        self.assertFalse((self.dest/self.wheel.name).exists())
        self.assertEqual(json.loads((self.dest/"installation.json").read_text()),result)

    def test_installer_preset_choices_match_runtime(self):
        from tools.install import PRESETS
        self.assertEqual(PRESETS,preset_names())
