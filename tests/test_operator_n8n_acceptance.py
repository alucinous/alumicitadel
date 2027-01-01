import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from tools.operator_n8n_smoke import WORKFLOWS, candidate_files, patch_workflow


class OperatorN8NAcceptanceTests(unittest.TestCase):
    def test_templates_preserve_inactive_role_and_transport(self):
        for name,(role,ident,route) in WORKFLOWS.items():
            with self.subTest(name=name):
                template=(Path("integrations/n8n")/name).read_text()
                result=patch_workflow(template,name,"a"*32)
                self.assertFalse(result["active"])
                self.assertEqual(result["id"],ident)
                self.assertEqual(result["nodes"][1]["parameters"]["url"],"http://127.0.0.1:8765"+route)
                self.assertEqual(result["nodes"][1]["credentials"]["httpHeaderAuth"]["id"],"citadel"+role+"00001")
                self.assertNotIn("reviewer",json.dumps(result))

    def test_reject_changed_transport_and_invalid_task(self):
        template=(Path("integrations/n8n")/"execute-approved-task.json").read_text()
        with self.assertRaises(RuntimeError):
            patch_workflow(template,"execute-approved-task.json","../wrong")
        with self.assertRaises(RuntimeError):
            patch_workflow(template.replace("127.0.0.1","example.com"),"execute-approved-task.json","a"*32)

    def test_candidate_reads_only_expected_templates_after_hash_check(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            dist=root/"dist";dist.mkdir()
            staging=root/"stage";staging.mkdir()
            version="0.1.0a2.dev3";prefix="alumicitadel-"+version
            wheel=dist/(prefix+"-py3-none-any.whl")
            wheel.write_bytes(b"synthetic wheel fixture")
            source=dist/(prefix+".tar.gz")
            with tarfile.open(source,"w:gz") as archive:
                for name in WORKFLOWS:
                    data=(Path("integrations/n8n")/name).read_bytes()
                    member=tarfile.TarInfo(prefix+"/integrations/n8n/"+name);member.size=len(data)
                    archive.addfile(member,io.BytesIO(data))
                junk=tarfile.TarInfo("../../outside");junk.size=3
                archive.addfile(junk,io.BytesIO(b"bad"))
            (root/"SHA256SUMS.txt").write_text("".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  dist/{f.name}\n" for f in (wheel,source)))
            self.assertEqual(candidate_files(root,version,staging),wheel)
            self.assertEqual({p.name for p in staging.iterdir()},set(WORKFLOWS))
            wheel.write_bytes(b"tampered")
            with self.assertRaisesRegex(RuntimeError,"checksum mismatch"):
                candidate_files(root,version,staging)
