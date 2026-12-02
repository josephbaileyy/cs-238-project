"""DeepSWE trial: mini-swe-agent + a Claude model on a few DeepSWE tasks, then grade each
with the task's own verifier in a pristine container. AI-assisted (Claude), Nov 29.

    python trial.py MODEL OUTDIR TASK [TASK ...]

Agent: mini-swe-agent's SWE-bench config (cwd /app), step limit 250, cost limit $3 per task,
120 s per command, 32k output tokens, no network in the container, amd64 under emulation.
Graded patch: the working tree vs the base commit (lenient: DeepSWE grades committed work).
Every model call is appended to the project spend ledger.
"""
import json, os, subprocess, sys, threading, time, tomllib, uuid
from pathlib import Path

import yaml
from minisweagent.agents.default import DefaultAgent
from minisweagent.environments.docker import DockerEnvironment
from minisweagent.models import get_model

REPO = Path("/Users/andg/Desktop/cs-238-project")
LEDGER = REPO / "spend" / "ledger.jsonl"
SRC = Path(__file__).resolve().parent.parent / "deepswe-src" / "tasks"
CFG = yaml.safe_load(open(Path(__import__("minisweagent").__file__).parent / "config/benchmarks/swebench.yaml"))
lock = threading.Lock()
JOBS = threading.Semaphore(int(os.environ.get('DSWE_JOBS', '3')))   # tasks at once
COST_LIMIT = float(os.environ.get('DSWE_COST_LIMIT', '3.0'))     # USD per task
STEP_LIMIT = int(os.environ.get('DSWE_STEP_LIMIT', '250'))


def sh(*a, **kw):
    return subprocess.run(list(a), capture_output=True, text=True, **kw)


def log_calls(run_id, task, model_name, messages):
    rows = []
    for i, m in enumerate(x for x in messages if x.get("role") == "assistant"):
        ex = m.get("extra") or {}
        u = ((ex.get("response") or {}).get("usage") or {})
        rows.append({"ts": time.time(), "run_id": run_id, "task_id": task, "branch": "base", "step": i + 1,
                     "model": model_name, "input": u.get("prompt_tokens"), "output": u.get("completion_tokens"),
                     "cost_usd": ex.get("cost", 0.0)})
    with lock, open(LEDGER, "a") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return rows


def grade(task, td, patch: Path, out: Path) -> dict:
    img = tomllib.load(open(td / "task.toml", "rb"))["environment"]["docker_image"]
    v = f"dswe-grade-{task}-{uuid.uuid4().hex[:6]}"
    try:
        sh("docker", "run", "-d", "--platform", "linux/amd64", "--network", "none", "--name", v,
           "--cpus", "4", "--memory", "8g", img, "sleep", "infinity")
        sh("docker", "cp", f"{td}/tests/.", f"{v}:/tests")
        sh("docker", "exec", v, "mkdir", "-p", "/logs/artifacts", "/logs/verifier")
        sh("docker", "cp", str(patch), f"{v}:/logs/artifacts/model.patch")
        r = sh("docker", "exec", v, "bash", "-lc", "bash /tests/test.sh", timeout=3600)
        (out / f"{task}-grade.log").write_text(r.stdout[-200000:] + r.stderr[-50000:])
        rw = sh("docker", "exec", v, "bash", "-lc", "cat /logs/verifier/reward.json 2>/dev/null || cat /logs/verifier/reward.txt")
        try:
            return json.loads(rw.stdout)
        except Exception:
            return {"raw": rw.stdout.strip()}
    finally:
        sh("docker", "rm", "-f", v)


def one(model_name, out: Path, task: str):
    if (out / f"{task}.summary.json").exists():   # resume: skip finished tasks
        return
    with JOBS:
        _one(model_name, out, task)


def _one(model_name, out: Path, task: str):
    td = SRC / task
    t = tomllib.load(open(td / "task.toml", "rb"))
    img, base = t["environment"]["docker_image"], t["metadata"]["base_commit_hash"]
    run_id = f"deepswe-{out.name}-{task}"
    agent_cfg = dict(CFG["agent"])
    agent_cfg["instance_template"] = agent_cfg["instance_template"].replace("/testbed", "/app")
    agent_cfg.update(step_limit=STEP_LIMIT, cost_limit=COST_LIMIT)
    env = DockerEnvironment(image=img, cwd="/app", timeout=120, container_timeout="5h", pull_timeout=900,
                            env={"PAGER": "cat"}, interpreter=["bash", "-c"],
                            run_args=["--rm", "--platform", "linux/amd64", "--network", "none",
                                      "--cpus", "4", "--memory", "8g"])
    model = get_model(model_name, {"model_kwargs": {"max_tokens": 32768}})
    agent = DefaultAgent(model, env, **agent_cfg)
    t0 = time.time()
    status = "error"
    try:
        res = agent.run((td / "instruction.md").read_text())
        status = (res or {}).get("exit_status", "unknown") if isinstance(res, dict) else str(res)
    except Exception as e:
        status = f"{type(e).__name__}: {e}"[:300]
    agent_s = time.time() - t0
    patch = out / f"{task}.patch"
    try:
        d = env.execute({"command": f"git add -A -- . ':!patch.txt' >/dev/null 2>&1; git diff --binary --cached {base}"}, timeout=300)
        patch.write_text(d.get("output", "") if isinstance(d, dict) else str(d))
    except Exception as e:
        patch.write_text("")
        status += f" | collect failed: {e}"[:200]
    try:
        agent.save(out / f"{task}.traj.json")
    except Exception:
        pass
    rows = log_calls(run_id, task, model_name, agent.messages)
    try:
        env.cleanup()
    except Exception:
        pass
    t1 = time.time()
    reward = grade(task, td, patch, out)
    summary = {"task": task, "language": t["metadata"]["language"], "status": status, "calls": len(rows),
               "cost_usd": round(agent.cost, 3), "agent_minutes": round(agent_s / 60, 1),
               "grade_minutes": round((time.time() - t1) / 60, 1),
               "patch_lines": len(patch.read_text().splitlines()), "reward": reward}
    with lock:
        (out / f"{task}.summary.json").write_text(json.dumps(summary, indent=1))
        print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    model_name, out, tasks = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
    out.mkdir(parents=True, exist_ok=True)
    th = [threading.Thread(target=one, args=(model_name, out, t)) for t in tasks]
    for x in th:
        x.start()
    for x in th:
        x.join()
