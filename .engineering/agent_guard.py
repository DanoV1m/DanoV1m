"""Read-only review gate. No network, credentials, or deployment commands."""
import argparse
import json
import re
import subprocess
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
GUARD = ".github/workflows/engineering-agent-guard.yml"
REQUIRED_TEXT = (
    "## Scope and change control",
    "## Quality gate",
    "separate explicit owner approval",
    "Never change the default or production branch",
    "Never commit credentials",
    "Never claim success from inspection alone",
    "Do not merge it.",
)
SECRET_PATTERNS = {
    "private-key": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    "github-token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
    "aws-key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "google-key": re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b"),
    "slack-token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{15,}\b"),
    "credential-literal": re.compile(r"""(?i)\b(?:api[_-]?key|password|client[_-]?secret|access[_-]?token|database_url)\b\s*[:=]\s*["'][A-Za-z0-9_./:@+=-]{20,}["']"""),
}
RISK_NAMES = {
    "vercel.json", "netlify.toml", "render.yaml", "render.yml",
    "firebase.json", "fly.toml", "railway.json", "railway.toml",
    "dockerfile", "docker-compose.yml", "docker-compose.yaml",
    "compose.yaml", "compose.yml", ".gitlab-ci.yml", "app.yaml",
    "wrangler.toml", "wrangler.jsonc", "amplify.yml", "buildspec.yml",
}
def git(*args):
    return subprocess.check_output(["git", "--literal-pathspecs", *args], cwd=ROOT, stderr=subprocess.DEVNULL)

def secret_kinds(line):
    return sorted(name for name, regex in SECRET_PATTERNS.items() if regex.search(line))

def secret_path(path):
    name = PurePosixPath(path).name.lower()
    return ((name == ".env" or name.startswith(".env."))
            and name not in {".env.example", ".env.sample", ".env.template"}) or (
        name.endswith((".pem", ".p12", ".pfx", ".key", ".jks", ".keystore"))
        or name in {"id_rsa", "id_ed25519", "credentials.json", ".npmrc"})

def deployment_risk(path):
    p = path.lower()
    return (p.startswith((".github/workflows/", ".github/actions/", ".streamlit/", ".vercel/", ".netlify/"))
            or PurePosixPath(p).name in RISK_NAMES
            or PurePosixPath(p).name.startswith("dockerfile.")
            or p.endswith((".tf", ".tfvars"))
            or any(part in {"deploy", "deployment", "terraform", "infra"} for part in PurePosixPath(p).parts[:-1]))

def check_instructions(text, policy):
    missing = [item for item in REQUIRED_TEXT if item not in text]
    if policy["heading"] not in text:
        missing.append(policy["heading"])
    return missing

def changed_paths(base, head):
    fields = git("diff", "--name-status", "-z", "--no-renames", base, head).decode(
        "utf-8", errors="surrogateescape").split("\0")
    if fields[-1] != "" or (len(fields) - 1) % 2:
        raise ValueError("unexpected diff format")
    return list(zip(fields[0:-1:2], fields[1:-1:2]))

def added_lines(diff):
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
        elif line.startswith("@@ "):
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            yield line[1:]

def validate(base_ref, head_ref):
    base = git("merge-base", base_ref, head_ref).decode().strip()
    head = git("rev-parse", "--verify", head_ref + "^{commit}").decode().strip()
    policy = json.loads(git("show", head + ":.engineering/policy.json"))
    issues = []
    instructions = git("show", head + ":AGENTS.md").decode()
    for missing in check_instructions(instructions, policy):
        issues.append(("instructions", "AGENTS.md", "missing required clause: " + missing))
    for path in policy["required_paths"]:
        if subprocess.run(["git", "cat-file", "-e", head + ":" + path],
                          cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            issues.append(("required-path", path, "expected project file missing"))
    changed = changed_paths(base, head)
    for status, path in changed:
        if deployment_risk(path):
            # Bootstrap exception: only the exact read-only workflow may be added.
            if not (status == "A" and path == GUARD
                    and git("show", head + ":" + path).decode() == EXPECTED_WORKFLOW):
                issues.append(("deployment-review", path, "requires separate reviewed policy change"))
        if status == "D":
            continue
        if secret_path(path):
            issues.append(("sensitive-path", path, "review credential-bearing filename"))
        # Treat binary diffs as unscanned rather than silently claiming a full scan.
        numstat = git("diff", "--numstat", "-z", "--no-renames", base, head, "--", path)
        if numstat.startswith(b"-\t-\t"):
            issues.append(("binary-review", path, "binary change requires separate review"))
            continue
        diff = git("diff", "--no-ext-diff", "--no-textconv", "--unified=0", "--no-renames",
                   base, head, "--", path).decode("utf-8", errors="replace")
        kinds = sorted({kind for line in added_lines(diff) for kind in secret_kinds(line)})
        for kind in kinds:
            issues.append(("secret-pattern", path, kind))
    if subprocess.run(["git", "diff", "--check", base, head], cwd=ROOT,
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        issues.append(("whitespace", "(diff)", "git diff --check failed"))
    print("Engineering agent guard | base " + base[:12] + " | head " + head[:12])
    print("Changed paths:", len(changed), "| findings:", len(issues))
    for rule, path, detail in issues:
        # Never print matched secret values or diff content. Escape control characters.
        print(json.dumps({"rule": rule, "path": path, "detail": detail}, ensure_ascii=True))
    print("RESULT:", "FAIL" if issues else "PASS")
    return 1 if issues else 0

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args()
    try:
        return validate(args.base, args.head)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError):
        print("RESULT: FAIL (unable to complete review; no diff content emitted)")
        return 1

EXPECTED_WORKFLOW = "name: Engineering agent guard\non:\n  push:\n    branches: ['upgrade/engineering-agent-standard-v2']\n  pull_request:\n    branches: [main, 'upgrade/engineering-agent-standard-v1']\npermissions:\n  contents: read\njobs:\n  guard:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    steps:\n      - uses: actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd\n        with:\n          fetch-depth: 0\n          persist-credentials: false\n      - name: Guard regression tests\n        run: python3 -m unittest discover -s .engineering -p 'test_*.py' -v\n      - name: Validate proposed changes\n        env:\n          PR_BASE: ${{ github.event.pull_request.base.sha }}\n          PR_HEAD: ${{ github.event.pull_request.head.sha }}\n        run: |\n          base=\"${PR_BASE:-origin/main}\"\n          head=\"${PR_HEAD:-HEAD}\"\n          python3 .engineering/agent_guard.py --base \"$base\" --head \"$head\"\n"

if __name__ == "__main__":
    raise SystemExit(main())
