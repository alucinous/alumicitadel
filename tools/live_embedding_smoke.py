"""Disposable operator/CI test: no personal records, no downloads, no cloud calls."""
import argparse
import json
from pathlib import Path
import tempfile
from time import monotonic
from alumicitadel.core import Agent, Organization
from alumicitadel.host import build_host
from alumicitadel.profile import make_profile

DOCUMENTS = (
    "Desligue aparelhos ociosos da tomada e substitua lâmpadas por LED para economizar eletricidade doméstica.",
    "Regue a horta pela manhã, mantenha o solo úmido e use adubo orgânico nas plantas.",
    "Faça cópias de segurança dos arquivos importantes em um disco externo e experimente restaurá-las regularmente.",
    "Misture farinha, ovos e cacau para preparar um bolo de chocolate.",
    "Anote as datas de jogos e organize os treinos do clube esportivo.",
)
QUERIES = (
    ("Como reduzir a conta de energia em casa?",0),
    ("Cuidados com vegetais cultivados no jardim",1),
    ("How can I recover lost computer files?",2),
    ("Quais são os cuidados para cultivar verduras?",1),
    ("Which sports activities should be scheduled for a team?",4),
)


def run(model):
    rules={"memory.read","memory.semantic"}
    org=Organization([Agent("lead","Lead"),Agent("worker","Worker","lead",rules),
                      Agent("other","Other","lead",{"memory.read"})])
    profile=make_profile(org,{"backend":"ollama","default_model":"qwen2.5:3b",
           "docker_image":None,"budget":100000,"model_overrides":{},"agent_limits":{"worker":100000},
           "task_model_overrides":{},"local_resource_policy":{"min_available_ram_mib":256},
           "semantic_memory":{"embedding_model":model}})
    cases=[];start=monotonic()
    with tempfile.TemporaryDirectory(prefix="citadel-embedding-") as folder:
        db=Path(folder)/"synthetic.sqlite"
        r=build_host(db,organization=org,profile=profile)
        human=r.provisioner.issue_human("reviewer");worker=r.provisioner.issue_agent("worker")
        other=r.provisioner.issue_agent("other")
        for i,doc in enumerate(DOCUMENTS):
            r.memory.write(human,None if i%2==0 else "worker",doc)
        r.memory.write(human,"other","PRIVATE synthetic: electricidade jardim backup.")
        before=r.memory.read(worker)
        try:
            r.semantic_search(other,"energia",3,"semantic")
        except PermissionError:
            denied=True
        else:
            denied=False
        for index,(query,expected) in enumerate(QUERIES):
            t=monotonic()
            lexical=r.memory.search(worker,query,3)
            semantic=r.semantic_search(worker,query,3,"semantic")
            hybrid=r.semantic_search(worker,query,3,"hybrid")
            wanted=DOCUMENTS[expected]
            visible=[item for result in (semantic,hybrid) for item in result["results"]]
            if (semantic["candidate_count"]!=len(DOCUMENTS) or hybrid["candidate_count"]!=len(DOCUMENTS)
                    or len(semantic["results"])!=3 or len(hybrid["results"])!=3
                    or any(item["text"] not in DOCUMENTS or item["owner"]=="other" for item in visible)):
                raise RuntimeError("Scope or result contract failed")
            cases.append({"case":index+1,
                "lexical_top1":bool(lexical["results"] and lexical["results"][0]["text"]==wanted),
                "semantic_top1":semantic["results"][0]["text"]==wanted,
                "semantic_top3":any(i["text"]==wanted for i in semantic["results"]),
                "hybrid_top3":any(i["text"]==wanted for i in hybrid["results"]),
                "accounted_tokens":semantic["accounted_tokens"]+hybrid["accounted_tokens"],
                "elapsed_ms":round((monotonic()-t)*1000)})
        if not denied or r.memory.read(worker)!=before:
            raise RuntimeError("Scope or mutation check failed")
        consumed=100000-r.budget.remaining
        # Restart to verify data and accounting remain intact, without re-indexing or
        # contacting the daemon on startup.
        restarted=build_host(db,organization=org,profile=profile)
        if restarted.memory.read(restarted.provisioner.issue_agent("worker"))!=before or restarted.budget.remaining!=100000-consumed:
            raise RuntimeError("Persistence check failed")
    return {"scope":"synthetic local evaluation; not a general benchmark",
            "model":model,"cases":cases,"semantic_top1":sum(c["semantic_top1"] for c in cases),
            "semantic_top3":sum(c["semantic_top3"] for c in cases),
            "hybrid_top3":sum(c["hybrid_top3"] for c in cases),"total":len(cases),
            "isolation":"passed","persistence":"passed","accounted_tokens":consumed,
            "elapsed_ms":round((monotonic()-start)*1000),
            "quality_gate_passed":all(c["semantic_top1"] and c["hybrid_top3"] for c in cases)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama-model",default="bge-m3:567m")
    args=parser.parse_args()
    try:
        result=run(args.ollama_model)
    except Exception:
        print(json.dumps({"status":"failed","detail":"Local model or contract check failed; no retry"}))
        return 1
    print(json.dumps(result,indent=2))
    return 0 if result["quality_gate_passed"] else 1


if __name__=="__main__":
    raise SystemExit(main())
