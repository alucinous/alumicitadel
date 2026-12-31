"""Opt-in CI retrieval of one public, non-sensitive test source."""
import hashlib
import json
from pathlib import Path
import tempfile
from alumicitadel.host import build_host

def main():
    url="https://example.com/"
    with tempfile.TemporaryDirectory() as folder:
        r=build_host(Path(folder)/"research.db",research_urls=[url])
        l=r.provisioner.issue_agent("lead")
        w=r.provisioner.issue_agent("worker")
        h=r.provisioner.issue_human("reviewer")
        t=r.gateway.submit(l,"worker","skill.fetch_source",url)
        r.gateway.transition(h,t.id,"approve")
        report=json.loads(r.executor.run(w,t.id))
        assert report["origin"]==url and report["text"].strip()
        assert len(report["raw_sha256"])==64
        assert r.gateway.get(l,t.id).state=="completed"
        assert report["text_sha256"]==hashlib.sha256(report["text"].encode()).hexdigest()
        assert report["requires_human_review"] and not report["claims_verified"]
        print(json.dumps({"origin":url,"actual_capture":True,"text_sha256":report["text_sha256"],"text_characters":len(report["text"]),"media_type":report["media_type"],"claim_verified":False}))
if __name__=="__main__":main()
