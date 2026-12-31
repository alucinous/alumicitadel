import tempfile
import unittest
from pathlib import Path
from alumicitadel.host import build_host
from alumicitadel.config import parse_organization

class DraftTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file=Path(self.temp.name)/"demo.db"
        self.r=build_host(self.file)
        self.human=self.r.provisioner.issue_human("reviewer")
        self.lead=self.r.provisioner.issue_agent("lead")

    def test_draft_is_persistent_not_live_and_requires_human(self):
        with self.assertRaises(PermissionError):
            self.r.read_draft(self.lead)
        initial=self.r.read_draft(self.human)
        initial["organization"]["agents"].append({"id":"editor","role":"Editor","manager":"lead","permissions":["research"]})
        saved=self.r.save_draft(self.human,initial["revision"],initial["organization"])
        self.assertEqual(saved["revision"],1)
        self.assertEqual(saved["updated_by"],"reviewer")
        with self.assertRaises(PermissionError):
            self.r.provisioner.issue_agent("editor")
        self.assertNotIn("editor",[a["id"] for a in self.r.gateway.organization_summary(self.lead)])
        restarted=build_host(self.file)
        token=restarted.provisioner.issue_human("reviewer")
        self.assertEqual(restarted.read_draft(token)["revision"],1)
        config=parse_organization(saved["organization"])
        with self.assertRaises(ValueError):
            build_host(self.file,organization=config)
        other=build_host(Path(self.temp.name)/"custom.db",organization=config)
        self.assertIsInstance(other.provisioner.issue_agent("editor"),str)

    def test_cycles_reserved_identity_duplicates_and_stale_revision(self):
        initial=self.r.read_draft(self.human)
        for mutation in ("cycle","reserved","duplicate"):
            data=self.r.read_draft(self.human)["organization"]
            if mutation=="cycle":data["agents"][0]["manager"]="worker"
            if mutation=="reserved":data["agents"][1]["id"]="reviewer"
            if mutation=="duplicate":data["agents"].append(dict(data["agents"][1]))
            with self.assertRaises(ValueError):
                self.r.save_draft(self.human,0,data)
        self.r.save_draft(self.human,0,initial["organization"])
        with self.assertRaises(RuntimeError):
            self.r.save_draft(self.human,0,initial["organization"])
