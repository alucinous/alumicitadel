"""Run two fixed synthetic supervised checks against the local Nano 4B only."""
import json
from alumicitadel.evaluation import _MODEL_CASES, _PORTUGUESE_CASES, _model_cases
from alumicitadel.models import OllamaModel

def main():
    name="nemotron-3-nano:4b"
    adapter=OllamaModel(name,timeout=120,context_window=2048,think=False,unload_after=True)
    if not adapter.check_installed():
        raise RuntimeError("Expected installed local model")
    rows=_model_cases(name,fixtures=(_MODEL_CASES[0],_PORTUGUESE_CASES[0]),adapter=adapter)
    # Exact-match scores are reported separately; an answer can mismatch even
    # when supervised local transport and usage accounting are working.
    passed=all(row["status"] in ("passed","mismatch") and row.get("reported_tokens_sum",0)>0 for row in rows)
    print(json.dumps({"model":name,"transport_passed":passed,"cases":rows,"scope":"two synthetic CPU smoke checks"}))
    if not passed:raise SystemExit(1)

if __name__=="__main__":main()
