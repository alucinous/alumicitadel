import json
import hashlib
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from alumicitadel.host import build_host
from alumicitadel.research import SourceFetcher,validate_url,public_address,capture_public_source

URL="https://example.com/"
class ResearchTests(unittest.TestCase):
    def test_denies_url_variants_before_network(self):
        for url in ["http://example.com/","https://127.0.0.1/","https://example.com:443/","https://user@example.com/","https://example.com/?secret=x","https://example.com/#x","https://example.com//other","https://example.com/\n","https://[::1]/"]:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):validate_url(url)
        fetcher=SourceFetcher([URL])
        with patch("alumicitadel.research.subprocess.run") as run:
            with self.assertRaises(PermissionError):fetcher.capture("https://example.com/else")
            run.assert_not_called()
    def test_dns_requires_all_addresses_public(self):
        def entry(ip):return (socket.AF_INET,socket.SOCK_STREAM,6,"",(ip,443))
        with patch("alumicitadel.research.socket.getaddrinfo",return_value=[entry("93.184.216.34"),entry("127.0.0.1")]):
            with self.assertRaises(PermissionError):public_address("example.com")
        with patch("alumicitadel.research.socket.getaddrinfo",return_value=[entry("93.184.216.34")]):
            self.assertEqual(public_address("example.com"),"93.184.216.34")
    @patch("alumicitadel.research.public_address",return_value="93.184.216.34")
    @patch("alumicitadel.research._PinnedHTTPS")
    def test_capture_hash_literal_text_and_no_redirect(self,connection,resolver):
        response=connection.return_value.getresponse.return_value
        response.status=200
        response.getheader.side_effect=lambda k,d=None: {"Content-Type":"text/html; charset=utf-8","Content-Encoding":"identity"}.get(k,d)
        response.read.return_value=b"<html><head><title>Hidden</title></head><body><p>Example Domain</p><script>alert(1)</script></body></html>"
        report=capture_public_source(URL)
        self.assertEqual(report["text"],"Example Domain")
        self.assertEqual(len(report["raw_sha256"]),64)
        self.assertFalse(report["claims_verified"])
        self.assertTrue(report["requires_human_review"])
        self.assertEqual(connection.call_args.args,("example.com","93.184.216.34"))
        response.status=302
        with self.assertRaises(ValueError):capture_public_source(URL)
    @patch("alumicitadel.research.public_address",return_value="93.184.216.34")
    @patch("alumicitadel.research._PinnedHTTPS")
    def test_size_encoding_and_content_type(self,connection,resolver):
        r=connection.return_value.getresponse.return_value
        r.status=200
        for encoding,mime,body in [("gzip","text/plain",b"x"),("identity","image/png",b"x"),("identity","text/plain",b"x"*131073)]:
            r.getheader.side_effect=lambda k,d=None: {"Content-Type":mime,"Content-Encoding":encoding}.get(k,d)
            r.read.return_value=body
            with self.assertRaises(ValueError):capture_public_source(URL)
    def test_supervised_research_never_runs_without_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime=build_host(Path(folder)/"r.db",research_urls=[URL])
            l=runtime.provisioner.issue_agent("lead")
            w=runtime.provisioner.issue_agent("worker")
            h=runtime.provisioner.issue_human("reviewer")
            task=runtime.gateway.submit(l,"worker","skill.fetch_source",URL)
            digest=hashlib.sha256(b"Example Domain").hexdigest()
            report={"origin":URL,"captured_utc":"2026-12-31T00:00:00+00:00","media_type":"text/plain",
                    "text":"Example Domain","raw_sha256":digest,"text_sha256":digest,"truncated":False,
                    "requires_human_review":True,"claims_verified":False,"source_authenticity_verified":False}
            with patch("alumicitadel.research.subprocess.run") as run:
                run.return_value.stdout=json.dumps(report).encode()
                with self.assertRaises(PermissionError):runtime.executor.run(w,task.id)
                run.assert_not_called()
                runtime.gateway.transition(h,task.id,"approve")
                self.assertEqual(json.loads(runtime.executor.run(w,task.id)),report)
                self.assertEqual(run.call_args.kwargs["timeout"],20)
    def test_timeout_fails_without_retry(self):
        with patch("alumicitadel.research.subprocess.run",side_effect=subprocess.TimeoutExpired("worker",20)) as run:
            with self.assertRaises(RuntimeError):SourceFetcher([URL]).capture(URL)
            run.assert_called_once()
