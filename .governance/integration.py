"""Replay the exact reviewed V2 guard on V2, then use V3 for its incremental delta."""
import argparse
import json
import subprocess
import governance as g

def replay(head_ref):
    head = g.commit(head_ref)
    ht = g.tree(head)
    m = g.load_manifest(ht)
    baseline = g.commit(m["baseline"])
    cfg = json.loads(g.read_text(ht.get(".governance/integration.json")))
    if set(cfg) != {"main", "v1"} or not all(isinstance(x, str) and g.HEX.fullmatch(x) for x in cfg.values()):
        raise ValueError("invalid integration baseline")
    main, v1 = (g.commit(cfg[k]) for k in ("main", "v1"))
    for a, b in ((main, v1), (v1, baseline), (baseline, head)):
        if g.git("merge-base", a, b).decode().strip() != a:
            raise ValueError("baseline ancestry mismatch")
    if g.tree(v1).get("AGENTS.md") != g.tree(baseline).get("AGENTS.md") or ht.get("AGENTS.md") != g.tree(baseline).get("AGENTS.md"):
        raise ValueError("V1 instructions changed")
    source = g.read_text(g.tree(baseline).get(".engineering/agent_guard.py"))
    scope = {"__name__": "_reviewed_v2_guard", "__file__": str(g.ROOT / ".engineering/agent_guard.py")}
    exec(compile(source, "reviewed_v2_guard", "exec"), scope)
    results = {k: scope["validate"](base, baseline) for k, base in (("main_to_v2", main), ("v1_to_v2", v1))}
    results["v2_to_v3"] = int(bool(g.audit(head, baseline)["findings"]))
    print("INTEGRATION:", json.dumps(results, sort_keys=True))
    return int(any(results.values()))

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--head", default="HEAD")
    try:
        raise SystemExit(replay(p.parse_args().head))
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError):
        print("INTEGRATION: FAIL (invalid or incomplete evidence)")
        raise SystemExit(1)
