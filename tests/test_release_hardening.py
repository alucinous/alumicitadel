"""Security regression cases for the public experimental alpha."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from alumicitadel.backup import snapshot_database
from alumicitadel.host import build_host
from alumicitadel.leases import workspace_lease, ExecutionBusy
from alumicitadel.research import SourceFetcher, public_address

URL="https://example.com/"

class ReleaseHardeningTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)

    def test_cli_workspace_lease_blocks_backup_and_other_process(self):
        db=self.root/"host.db"
        build_host(db)
        target=self.root/"backup.db"
        with workspace_lease(db):
            with self.assertRaises(ExecutionBusy):
                snapshot_database(db,target)
            self.assertFalse(target.exists())
            code=("from alumicitadel.leases import workspace_lease,ExecutionBusy\n"
                  "import sys\ntry:\n with workspace_lease(sys.argv[1]): pass\n"
                  "except ExecutionBusy: sys.exit(77)\n")
            result=subprocess.run([sys.executable,"-c",code,str(db)],capture_output=True,timeout=10)
            self.assertEqual(result.returncode,77)
        self.assertEqual(snapshot_database(db,target)["integrity"],"ok")

    def test_destination_lease_prevents_restore(self):
        db=self.root/"host.db"
        build_host(db)
        dest=self.root/"restore.db"
        with workspace_lease(dest):
            with self.assertRaises(ExecutionBusy):
                snapshot_database(db,dest)
        self.assertFalse(dest.exists())
        self.assertEqual(snapshot_database(db,dest)["integrity"],"ok")

    def test_restore_digest_verification(self):
        db=self.root/"host.db"
        build_host(db)
        backup=self.root/"backup.db"
        digest=snapshot_database(db,backup)["sha256"]
        restore=self.root/"restore.db"
        with self.assertRaises(ValueError):
            snapshot_database(backup,restore,expected_sha256="0"*64)
        self.assertFalse(restore.exists())
        with self.assertRaises(ValueError):
            snapshot_database(backup,restore,expected_sha256="invalid")
        self.assertFalse(restore.exists())
        self.assertEqual(snapshot_database(backup,restore,expected_sha256=digest)["integrity"],"ok")

    def test_unbound_database_refused_without_modification(self):
        db=self.root/"legacy.db"
        with closing(sqlite3.connect(db)) as conn,conn:
            conn.execute("CREATE TABLE unrelated (id INTEGER)")
            conn.execute("INSERT INTO unrelated VALUES (42)")
        with self.assertRaises(ValueError):build_host(db)
        with closing(sqlite3.connect(db)) as conn:
            self.assertEqual(conn.execute("SELECT id FROM unrelated").fetchone(),(42,))
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='host_organization'").fetchone())

    def test_backup_and_host_reject_unexpected_schema(self):
        db=self.root/"host.db"
        build_host(db)
        with closing(sqlite3.connect(db)) as conn,conn:
            conn.execute("CREATE VIEW unexpected AS SELECT id FROM tasks")
        with self.assertRaises(ValueError):build_host(db)
        with self.assertRaises(ValueError):snapshot_database(db,self.root/"backup.db")
        self.assertFalse((self.root/"backup.db").exists())

    def test_research_result_flags_and_digest_are_verified(self):
        h=hashlib.sha256(b"source text").hexdigest()
        report={"origin":URL,"captured_utc":"2026-12-31T00:00:00+00:00","media_type":"text/plain",
                "text":"source text","raw_sha256":h,"text_sha256":h,"truncated":False,
                "requires_human_review":True,"claims_verified":False,"source_authenticity_verified":False}
        fetcher=SourceFetcher([URL])
        with patch("alumicitadel.research.subprocess.run") as run:
            run.return_value.stdout=json.dumps(report).encode()
            self.assertEqual(json.loads(fetcher.capture(URL)),report)
            for key,value in (("claims_verified",True),("source_authenticity_verified",True),
                              ("text","modified"),("text_sha256","z"*64),("raw_sha256",""),
                              ("captured_utc","2026-12-31T00:00:00"),("truncated",1),
                              ("requires_human_review",False),("origin","https://other.example/")):
                with self.subTest(key=key):
                    run.return_value.stdout=json.dumps({**report,key:value}).encode()
                    with self.assertRaises(ValueError):fetcher.capture(URL)

    def test_public_address_uses_only_vetted_ipv4(self):
        v4=(socket.AF_INET,socket.SOCK_STREAM,6,"",("93.184.216.34",443))
        v6=(socket.AF_INET6,socket.SOCK_STREAM,6,"",("2606:4700::1111",443,0,0))
        with patch("alumicitadel.research.socket.getaddrinfo",return_value=[v6,v4]):
            self.assertEqual(public_address("example.com"),"93.184.216.34")
        with patch("alumicitadel.research.socket.getaddrinfo",return_value=[v6]):
            with self.assertRaises(OSError):public_address("example.com")
        with patch("alumicitadel.research.socket.getaddrinfo",return_value=[v4,(socket.AF_INET6,socket.SOCK_STREAM,6,"",("::1",443,0,0))]):
            with self.assertRaises(PermissionError):public_address("example.com")

    def test_persisted_tasks_do_not_accumulate_in_memory(self):
        db=self.root/"host.db"
        r=build_host(db)
        l=r.provisioner.issue_agent("lead")
        task=r.gateway.submit(l,"worker","research","example")
        manager=r.gateway._manager
        self.assertEqual(manager._tasks,{})
        self.assertEqual(manager.get(task.id).description,"example")
        self.assertEqual(manager._events.maxlen,1000)

    def test_operator_validation_default_is_offline_and_sanitized(self):
        from alumicitadel.validation import validate_operator
        result=validate_operator()
        self.assertTrue(result["requested_checks_passed"])
        self.assertEqual(result["offline_demo"],"passed")
        self.assertEqual(result["n8n_workflow_execution"],"not tested")
        self.assertNotIn("Simulated response",json.dumps(result))
        self.assertEqual(result["diagnostics"]["network_check"],"not requested")

    def test_operator_validation_does_not_infer_without_inventory(self):
        from alumicitadel.validation import validate_operator
        with patch("alumicitadel.cli.diagnose",return_value={"network_check":"model not installed"}):
            with patch("alumicitadel.validation.run_demo",return_value={"state":"completed","unacknowledged_messages":0,"memory_records":1}) as demo:
                report=validate_operator(model="synthetic",run_ollama=True)
                demo.assert_called_once_with()
                self.assertFalse(report["requested_checks_passed"])
                self.assertIn("skipped",report["ollama_inference"])
        with self.assertRaises(ValueError):validate_operator(run_ollama=True)
