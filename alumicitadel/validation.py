"""Safe operator-side smoke checks using synthetic input and disposable databases."""
from .demo import run_demo

def validate_operator(*, model=None, run_ollama=False, n8n_check=False, docker_check=False, docker_image=None, run_docker=False):
    # Import lazily to avoid a cycle with the CLI module.
    from .cli import diagnose
    if run_ollama and not model:
        raise ValueError("Explicit installed model required for inference")
    if run_docker and not docker_image:
        raise ValueError("Explicit installed image ID required for Docker test")
    diagnostics=diagnose(model=model,n8n_check=n8n_check,docker_check=docker_check,docker_image=docker_image)
    result={"diagnostics":diagnostics,"offline_demo":"failed","ollama_inference":"not requested",
            "docker_worker":"not requested","n8n_workflow_execution":"not tested","scope":"synthetic disposable local tests"}
    try:
        demo=run_demo()
        ok=demo["state"]=="completed" and demo["unacknowledged_messages"]==0 and demo["memory_records"]==1
        result["offline_demo"]="passed" if ok else "failed"
    except Exception:
        # No raw exception, task data, tokens or paths exported in report.
        result["offline_demo"]="failed"
    if run_ollama:
        if diagnostics["network_check"]!="model installed":
            result["ollama_inference"]="skipped: installed model not confirmed"
        else:
            try:
                demo=run_demo(model)
                result["ollama_inference"]="passed" if demo["state"]=="completed" else "failed"
                result["ollama_reported_tokens"]=sum(row[4] for row in demo["usage"])
            except Exception:
                result["ollama_inference"]="failed"
    if run_docker:
        if diagnostics["docker"]!={"engine":"linux ready","image":"installed"}:
            result["docker_worker"]="skipped: installed image or local engine not confirmed"
        else:
            try:
                demo=run_demo(docker_image=docker_image)
                result["docker_worker"]="passed" if demo["state"]=="completed" else "failed"
            except Exception:
                result["docker_worker"]="failed"
    result["requested_checks_passed"]=(result["offline_demo"]=="passed"
        and (not model or diagnostics["network_check"]=="model installed")
        and (not run_ollama or result["ollama_inference"]=="passed")
        and (not n8n_check or diagnostics["n8n_readiness"]=="ready")
        and (not (docker_check or docker_image) or diagnostics["docker"]["engine"]=="linux ready")
        and (not docker_image or diagnostics["docker"]["image"]=="installed")
        and (not run_docker or result["docker_worker"]=="passed"))
    return result
