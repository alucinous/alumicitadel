import hashlib
import json
import unittest
from alumicitadel.evidence import verify_evidence

class EvidenceManifestTests(unittest.TestCase):
    def test_exact_utf8_snapshot_digest_and_unverified_origin(self):
        content="Citação de teste."
        digest=hashlib.sha256(content.encode("utf-8")).hexdigest()
        report=json.loads(verify_evidence(json.dumps({
            "sources":[{"id":"source","text":content,"origin":"https://example.test/reference","expected_sha256":digest}],
            "evidence":[{"source_id":"source","quote":"Citação"}]})))
        self.assertEqual(report["sources"],[{"id":"source","sha256":digest,
            "provided_origin":"https://example.test/reference","provided_digest_matched":True}])
        self.assertFalse(report["source_authenticity_verified"])
        self.assertFalse(report["claims_verified"])
        self.assertTrue(report["requires_human_review"])

    def test_tampering_or_invalid_expected_hash_fails_closed(self):
        for digest in ("0"*64,"abc",None):
            with self.assertRaises(ValueError):
                verify_evidence(json.dumps({"sources":[{"id":"s","text":"changed","expected_sha256":digest}],
                                          "evidence":[{"source_id":"s","quote":"changed"}]}))

    def test_ambiguous_duplicate_keys_denied(self):
        with self.assertRaises(ValueError):
            verify_evidence('{"sources":[{"id":"s","text":"first","text":"second"}],"evidence":[{"source_id":"s","quote":"second"}]}')
