"""Run extended supervised local Nano 4B checks in disposable CPU CI."""
import json
from alumicitadel.evaluation import audit_local_models


def main():
    report = audit_local_models(["nemotron-3-nano:4b"],extended=True)
    models = report["models"]
    # Transport and accounting are a CI gate; quality remains a separate
    # strict audit outcome and must not be reported as passing on mismatch.
    transport_ok = (
        report["governance"]["passed"] == report["governance"]["total"]
        and len(models) == 1 and models[0]["status"] == "completed"
        and len(models[0]["cases"]) == 12
        and all(row["status"] in ("passed","mismatch") and row.get("reported_tokens_sum",0)>0
                for row in models[0]["cases"])
    )
    print(json.dumps({"transport_passed":transport_ok,"audit":report,"quality_approval":False}))
    if not transport_ok:
        raise SystemExit(1)


if __name__=="__main__":
    main()
