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
    "quoted-json-credential": re.compile(r"""(?i)["'](?:api[_-]?key|password|client[_-]?secret|access[_-]?token|database_url)["']\s*:\s*["'][A-Za-z0-9_./:@+=-]{16,}["']"""),
    "unquoted-credential": re.compile(r"(?i)^\s*(?:export\s+)?(?:[A-Z0-9_]*_)?(?:API_KEY|PASSWORD|CLIENT_SECRET|ACCESS_TOKEN)\s*=\s*[A-Za-z0-9_./:@+=-]{20,}\s*$"),
    "credential-uri": re.compile(r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|https)://[^/\s:@]+:[^/\s@]{8,}@"),
    "credential-literal": re.compile(r"""(?i)\b(?:api[_-]?key|password|client[_-]?secret|access[_-]?token|database_url)\b\s*[:=]\s*["'][A-Za-z0-9_./:@+=-]{20,}["']"""),
}
RISK_NAMES = {
    "vercel.json", "netlify.toml", "render.yaml", "render.yml",
    "firebase.json", "fly.toml", "railway.json", "railway.toml",
    "dockerfile", "docker-compose.yml", "docker-compose.yaml",
    "compose.yaml", "compose.yml", ".gitlab-ci.yml", "app.yaml",
    "wrangler.toml", "wrangler.jsonc", "amplify.yml", "buildspec.yml",
    ".gitattributes", ".gitmodules", "package.json", "package-lock.json",
    "requirements.txt", "pyproject.toml", "makefile", "pnpm-lock.yaml", "yarn.lock",
}
def git(*args):
    return subprocess.check_output(["git", "--literal-pathspecs", *args], cwd=ROOT, stderr=subprocess.DEVNULL)

def secret_kinds(line):
    return sorted(name for name, regex in SECRET_PATTERNS.items() if regex.search(line))

def secret_path(path):
    name = PurePosixPath(path).name.lower()
    return ((name == ".env" or name.startswith(".env."))
            and name not in {".env.example", ".env.sample", ".env.template"}) or (
        name.endswith((".pem", ".p12", ".pfx", ".key", ".jks", ".keystore", ".ppk"))
        or name in {"id_rsa", "id_ed25519", "credentials.json", ".npmrc", ".envrc", ".git-credentials", ".netrc", ".pypirc"})

def deployment_risk(path):
    p = path.lower()
    return (p.startswith((".github/workflows/", ".github/actions/", ".github/dependabot", ".streamlit/", ".vercel/", ".netlify/"))
            or PurePosixPath(p).name in RISK_NAMES
            or PurePosixPath(p).name.startswith("dockerfile.")
            or p.endswith((".tf", ".tfvars"))
            or any(part in {"deploy", "deployment", "terraform", "infra"} for part in PurePosixPath(p).parts[:-1]))

POLICY = ".engineering/policy.json"
MAX_BLOB = 2 * 1024 * 1024
MAX_TOTAL = 16 * 1024 * 1024
MAX_PATHS = 1000
REGULAR_MODES = {"100644", "100755"}

def valid_path(path):
    return (isinstance(path, str) and bool(path)
            and not path.startswith("/") and "\\" not in path
            and all(part not in {"", ".", ".."} for part in path.split("/"))
            and not any(ord(ch) < 32 or ord(ch) == 127 for ch in path))

def validate_policy(policy):
    if (not isinstance(policy, dict)
            or set(policy) != {"version", "heading", "required_paths"}
            or type(policy["version"]) is not int or policy["version"] != 2
            or not isinstance(policy["heading"], str)
            or not re.fullmatch(r"## [^\r\n]{1,150}", policy["heading"])
            or not isinstance(policy["required_paths"], list)
            or not policy["required_paths"]
            or len(policy["required_paths"]) > 100
            or not all(valid_path(p) for p in policy["required_paths"])
            or len(set(policy["required_paths"])) != len(policy["required_paths"])):
        raise ValueError("invalid policy")
    return policy

def visible_markdown(text):
    text = re.sub(r"<!--[\s\S]*?(?:-->|$)", "", text)
    lines = []
    fence = None
    for line in text.splitlines():
        marker = re.match(r"^ {0,3}(" + chr(96) + r"{3,}|~{3,})(.*)$", line)
        if marker:
            mark, tail = marker.groups()
            if fence is None:
                fence = mark
                continue
            if mark[0] == fence[0] and len(mark) >= len(fence) and not tail.strip():
                fence = None
                continue
        if fence is None and not line.startswith(("    ", "\t")) and not line.lstrip().startswith(">"):
            lines.append(line)
    return "\n".join(lines)

def check_instructions(text, policy):
    visible = visible_markdown(text)
    lines = visible.splitlines()
    return [item for item in (*REQUIRED_TEXT, policy["heading"])
            if (item not in lines if item.startswith("## ") else item not in visible)]

def entry(commit, path):
    raw = git("ls-tree", "-z", "--full-tree", commit, "--", path)
    if not raw:
        return None
    rows = raw.rstrip(b"\0").split(b"\0")
    if len(rows) != 1:
        raise ValueError("ambiguous tree entry")
    meta, actual = rows[0].split(b"\t", 1)
    mode, kind, oid = meta.decode("ascii").split()
    if actual.decode("utf-8", errors="surrogateescape") != path:
        raise ValueError("unexpected tree path")
    return mode, kind, oid

def regular(item):
    return item is not None and item[0] in REGULAR_MODES and item[1] == "blob"

def blob(item):
    if not regular(item):
        raise ValueError("expected regular blob")
    size = int(git("cat-file", "-s", item[2]))
    if size > MAX_BLOB:
        raise ValueError("blob exceeds scan limit")
    return git("cat-file", "blob", item[2])

def text_blob(commit, path):
    data = blob(entry(commit, path))
    if b"\0" in data:
        raise ValueError("binary text")
    return data.decode("utf-8")

def safe_path(path):
    return "[redacted path]" if secret_kinds(path) else path

def resolve_commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()

def changed_paths(base, head):
    fields = git("diff", "--name-status", "-z", "--no-renames", "--ignore-submodules=none", base, head).decode(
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
    head = resolve_commit(head_ref)
    base = git("merge-base", resolve_commit(base_ref), head).decode().strip()
    base_policy = entry(base, POLICY)
    policy = validate_policy(json.loads(text_blob(base if base_policy else head, POLICY)))
    # The base policy is authoritative once present. Initial bootstrap still
    # requires human review of the proposed policy and executable guard.
    issues = []
    proposed = validate_policy(json.loads(text_blob(head, POLICY)))
    if base_policy and proposed != policy:
        issues.append(("policy-integrity", POLICY, "base policy changed"))
    for missing in check_instructions(text_blob(head, "AGENTS.md"), policy):
        issues.append(("instructions", "AGENTS.md", "required clause or heading missing"))
    for path in policy["required_paths"]:
        if not regular(entry(head, path)):
            issues.append(("required-path", path, "expected regular project file missing"))
    if text_blob(head, GUARD) != EXPECTED_WORKFLOW:
        issues.append(("workflow-integrity", GUARD, "workflow differs from reviewed template"))
    changed = changed_paths(base, head)
    if len(changed) > MAX_PATHS:
        raise ValueError("too many changed paths")
    total = 0
    for status, path in changed:
        if not valid_path(path):
            issues.append(("path-review", path, "noncanonical or control-character path"))
        if secret_kinds(path):
            issues.append(("secret-pattern", path, "credential-like filename"))
        if base_policy and (path.startswith(".engineering/") or path in {GUARD, "AGENTS.md"}):
            issues.append(("guard-integrity", path, "review required for control-plane changes"))
        if PurePosixPath(path).name.lower() == "agents.md" and path != "AGENTS.md":
            issues.append(("instructions-review", path, "nested instructions require review"))
        if deployment_risk(path):
            if not (not base_policy and status == "A" and path == GUARD
                    and text_blob(head, path) == EXPECTED_WORKFLOW):
                issues.append(("deployment-review", path, "requires separate reviewed policy change"))
        if status == "D":
            continue
        if secret_path(path):
            issues.append(("sensitive-path", path, "review credential-bearing filename"))
        item = entry(head, path)
        if not regular(item):
            issues.append(("file-type-review", path, "symlink, submodule or nonregular entry"))
            continue
        try:
            data = blob(item)
        except ValueError:
            issues.append(("scan-limit", path, "file too large for complete scan"))
            continue
        total += len(data)
        if total > MAX_TOTAL:
            raise ValueError("aggregate scan limit exceeded")
        if b"\0" in data:
            issues.append(("binary-review", path, "binary change requires separate review"))
            continue
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            issues.append(("binary-review", path, "non-UTF-8 change requires separate review"))
            continue
        # Read committed blob content directly: attributes, textconv and
        # custom diff drivers cannot hide content. Scan the entire changed file.
        kinds = sorted({kind for line in content.splitlines() for kind in secret_kinds(line)})
        for kind in kinds:
            issues.append(("secret-pattern", path, kind))
    if subprocess.run(["git", "diff", "--check", "--no-ext-diff", "--no-textconv", base, head],
                      cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        issues.append(("whitespace", "(diff)", "git diff --check failed"))
    print("Engineering agent guard | base " + base[:12] + " | head " + head[:12])
    print("Changed paths:", len(changed), "| findings:", len(issues))
    for rule, path, detail in issues:
        print(json.dumps({"rule": rule, "path": safe_path(path), "detail": detail}, ensure_ascii=True))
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
