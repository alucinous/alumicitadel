"""Synthetic CPU-only local planner acceptance. Does not pull or use hosted models."""
import argparse
import json
from pathlib import Path
import tempfile
from time import monotonic

from alumicitadel.core import Agent, Organization
from alumicitadel.host import build_host
from alumicitadel.profile import make_profile

CHOICES=[{"recipient":"worker","permission":"skill.word_count"},
         {"recipient":"analyst","permission":"skill.word_count"}]
OBJECTIVES=(
    "Exactly 2 steps: worker counts words in 'red blue', then analyst counts words in 'green yellow'. The analyst step must depend on the worker step.",
    "Exatamente 2 etapas: worker conta palavras de 'casa azul', depois analyst conta palavras de 'sol verde'. A etapa de analyst depende da etapa de worker.",
)


def run(tag):
    common={"plan.propose","skill.word_count"}
    org=Organization([Agent("lead","Lead",permissions=common|{"plan.manage"}),
                      Agent("worker","Worker","lead",common),Agent("analyst","Analyst","lead",common)])
    profile=make_profile(org,{"backend":"ollama","default_model":tag,"docker_image":None,
        "budget":24000,"agent_limits":{},"model_overrides":{},"task_model_overrides":{},
        "local_resource_policy":{"min_available_ram_mib":256}})
    report=[];start=monotonic()
    with tempfile.TemporaryDirectory(prefix="citadel-planning-") as folder:
        for i,objective in enumerate(OBJECTIVES):
            begin=monotonic()
            r=build_host(Path(folder)/f"plan{i}.sqlite",organization=org,profile=profile)
            human=r.provisioner.issue_human("reviewer");lead=r.provisioner.issue_agent("lead")
            tokens={n:r.provisioner.issue_agent(n) for n in ("worker","analyst")}
            plan=r.planning.request(lead,objective,"worker",CHOICES)
            pid=plan["id"];sid=plan["source_task_id"]
            assert plan["steps"]==[] and r.budget.remaining==24000
            try:r.executor.run(tokens["worker"],sid)
            except PermissionError:pass
            else:raise RuntimeError("Unapproved inference executed")
            r.gateway.transition(human,sid,"approve")
            try:
                r.executor.run(tokens["worker"],sid)
            except Exception as exc:
                report.append({"case":i+1,"status":"inference_failed","type":type(exc).__name__})
                continue
            try:
                plan=r.planning.import_proposal(lead,pid)
            except (ValueError,PermissionError,RuntimeError,TypeError) as exc:
                assert r.planning.read(lead,pid)["state"]=="drafting" and len(r.gateway.list_tasks(human))==1
                report.append({"case":i+1,"status":"invalid_proposal","type":type(exc).__name__,
                               "failed_closed":True,"accounted_tokens":24000-r.budget.remaining})
                continue
            steps=plan["steps"]
            worker=[s for s in steps if s["recipient"]=="worker"]
            analyst=[s for s in steps if s["recipient"]=="analyst"]
            correct=(len(steps)==2 and len(worker)==len(analyst)==1 and not worker[0]["depends_on"]
                     and analyst[0]["depends_on"]==[worker[0]["id"]])
            if not correct:
                assert plan["state"]=="pending" and len(r.gateway.list_tasks(human))==1
                report.append({"case":i+1,"status":"dependency_mismatch","step_count":len(steps),
                               "failed_closed":True,"accounted_tokens":24000-r.budget.remaining})
                continue
            assert plan["state"]=="pending" and len(r.gateway.list_tasks(human))==1
            first,second=worker[0]["id"],analyst[0]["id"]
            try:r.planning.submit_step(lead,pid,first)
            except RuntimeError:pass
            else:raise RuntimeError("Unreviewed plan materialized")
            r.planning.review(human,pid,"approve")
            try:r.planning.submit_step(lead,pid,second)
            except RuntimeError:pass
            else:raise RuntimeError("Uncompleted dependency bypass")
            for step in (worker[0],analyst[0]):
                t=r.planning.submit_step(lead,pid,step["id"])
                assert t["state"]=="pending"
                try:r.executor.run(tokens[step["recipient"]],t["id"])
                except PermissionError:pass
                else:raise RuntimeError("Unreviewed step executed")
                r.gateway.transition(human,t["id"],"approve")
                result=r.executor.run(tokens[step["recipient"]],t["id"])
                assert result.isdecimal()
            assert r.planning.read(lead,pid)["progress"]=="completed"
            report.append({"case":i+1,"status":"passed","step_count":len(steps),
                           "accounted_tokens":24000-r.budget.remaining,"elapsed_ms":round((monotonic()-begin)*1000)})
    passed=sum(c["status"]=="passed" for c in report)
    return {"scope":"synthetic bilingual model proposal and supervised DAG acceptance; not a general benchmark",
            "model":tag,"cases":report,"passed":passed,"total":len(OBJECTIVES),
            "quality_gate_passed":passed==len(OBJECTIVES),"elapsed_ms":round((monotonic()-start)*1000)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama-model",default="qwen2.5:3b")
    args=parser.parse_args()
    try: result=run(args.ollama_model)
    except Exception as exc:
        print(json.dumps({"status":"contract_failed","type":type(exc).__name__}))
        return 1
    print(json.dumps(result,indent=2))
    return 0 if result["quality_gate_passed"] else 1


if __name__=="__main__":
    raise SystemExit(main())
