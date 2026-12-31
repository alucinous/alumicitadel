import tempfile
import unittest
from pathlib import Path
from alumicitadel.config import load_organization, export_organization

class ConfigTests(unittest.TestCase):
    def test_all_templates(self):
        for path in Path("templates").glob("*.json"):
            with self.subTest(path=path):
                org = load_organization(path)
                self.assertTrue(org.can_delegate("leader", "supervisor", "research"))

    def test_roundtrip_and_no_overwrite(self):
        org = load_organization("templates/monarchy.json")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "org.json"
            export_organization(org, path)
            self.assertEqual(org.agents, load_organization(path).agents)
            with self.assertRaises(FileExistsError):
                export_organization(org, path)

    def test_invalid_configs(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "org.json"
            for value in ['{"agents":[]}', '{"agents":[],"agents":[]}', '{"agents":[{"id":"x","role":"X","permissions":"all"}]}', '{"agents":[{"id":"x","role":"X","manager":2}]}', ' ' * 262145]:
                with self.subTest(value=value[:80]):
                    path.write_text(value, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_organization(path)
