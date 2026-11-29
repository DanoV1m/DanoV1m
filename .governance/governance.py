"""V3 candidate review; read-only Git object inspection, no network or deploy."""
import argparse
import collections
import json
import re
import subprocess
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ".governance/baseline.json"
WORKFLOW = ".github/workflows/engineering-governance.yml"
MAX_COMMITS = 100
MAX_FILES = 1000
MAX_BLOB = 2 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
GOV_FILES = {MANIFEST, ".governance/governance.py", ".governance/test_governance.py",
             WORKFLOW, "docs/ENGINEERING_GOVERNANCE.md", ".governance/integration.json",
             ".governance/integration.py", ".governance/dependency_review.py"}
REGULAR = {"100644", "100755"}
HEX = re.compile(r"^[0-9a-f]{40}$")
PATTERNS = {
    "private-key": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    "github-token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
    "aws-key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "google-key": re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b"),
    "slack-token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{15,}\b"),
    "credential-assignment": re.compile(r"""(?i)(?:\b|["'])(?:[A-Z0-9_]*_)?(?:api[_-]?key|password|client[_-]?secret|access[_-]?token|database_url)["']?\s*[:=]\s*["']?[A-Za-z0-9_./:@+=-]{20,}(?:["']|\s*$)"""),
    "credential-uri": re.compile(r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|https)://[^/\s:@]+:[^/\s@]{8,}@"),
}
DEPENDENCIES = {"package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "requirements.txt",
                "pyproject.toml", "poetry.lock", "uv.lock", "pipfile", "pipfile.lock", "makefile",
                "cargo.toml", "cargo.lock", "go.mod", "go.sum", "pom.xml", "gemfile", "gemfile.lock"}
HOSTING = {"vercel.json", "netlify.toml", "render.yaml", "render.yml", "firebase.json", "fly.toml",
           "railway.json", "railway.toml", "dockerfile", "compose.yml", "compose.yaml",
           "docker-compose.yml", "docker-compose.yaml", ".gitlab-ci.yml", "app.yaml",
           "wrangler.toml", "wrangler.jsonc", "amplify.yml", "buildspec.yml", ".gitattributes", ".gitmodules"}
def git(*args):
    return subprocess.check_output(["git", "--literal-pathspecs", *args], cwd=ROOT,
                                   stderr=subprocess.DEVNULL)
def commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
def tree(ref):
    result = {}
    for row in git("ls-tree", "-r", "-z", "--full-tree", ref).split(b"\0"):
        if not row:
            continue
        meta, path = row.split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split()
        result[path.decode("utf-8", errors="surrogateescape")] = (mode, kind, oid)
    return result
def regular(item):
    return item is not None and item[0] in REGULAR and item[1] == "blob"
def blob(item):
    if not regular(item) or int(git("cat-file", "-s", item[2])) > MAX_BLOB:
        raise ValueError("unscannable object")
    return git("cat-file", "blob", item[2])
def read_text(item):
    data = blob(item)
    if b"\0" in data:
        raise ValueError("binary object")
    return data.decode("utf-8")
def kinds(text):
    return sorted(name for name, pattern in PATTERNS.items() if pattern.search(text))
def sensitive(path):
    name = PurePosixPath(path.lower()).name
    return ((name == ".env" or name.startswith(".env.")) and name not in
            {".env.example", ".env.sample", ".env.template"}) or name.endswith(
                (".pem", ".key", ".p12", ".pfx", ".jks", ".ppk")) or name in {
                    ".envrc", ".netrc", ".npmrc", ".pypirc", ".git-credentials",
                    "id_rsa", "id_ed25519", "credentials.json"}
def protected(path):
    p = path.lower()
    name = PurePosixPath(p).name
    return (name == "agents.md" or p.startswith((".engineering/", ".governance/",
             ".github/workflows/", ".github/actions/", ".github/dependabot", ".streamlit/",
             ".vercel/", ".netlify/")) or name in DEPENDENCIES or name in HOSTING
             or name.startswith("dockerfile.") or p.endswith((".tf", ".tfvars"))
             or any(x in {"infra", "deploy", "deployment", "terraform"} for x in PurePosixPath(p).parts[:-1]))
def safe_path(path):
    return "[redacted path]" if kinds(path) or any(ord(c) < 32 or ord(c) == 127 for c in path) else path
def action_refs(text):
    return re.findall(r"(?m)^\s*(?:-\s*)?uses:\s*['\"]?([^ \t\r\n#'\"]+)", text)
def pinned_action(ref):
    return not ref.startswith(("./", "docker://")) and "@" in ref and bool(HEX.fullmatch(ref.rsplit("@", 1)[1]))
# Exact reviewed tag-to-commit migration. Source: official upstream commit endpoints.
PINS = {
    "actions/checkout@v4": "actions/checkout@11d5960a326750d5838078e36cf38b85af677262",
    "actions/setup-node@v4": "actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020",
    "actions/setup-python@v5": "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065",
    "actions/upload-artifact@v4": "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02",
    "arduino/setup-arduino-cli@v2": "arduino/setup-arduino-cli@b3cda96fddef6af6c56b4c5efb5c47e2357935db",
    "matlab-actions/setup-matlab@v3": "matlab-actions/setup-matlab@f9e43010f1ae678f7cfa0542fe2a4f60f7d1ad8d",
    "matlab-actions/run-tests@v3": "matlab-actions/run-tests@214a16e600ef2c705a4b2dd6c0794dc6957682a9"
}
def pinned_text(text):
    pattern = re.compile(r"(?m)^(\s*(?:-\s*)?uses:\s*['\"]?)([^ \t\r\n#'\"]+)")
    return pattern.sub(lambda m: m[1] + PINS.get(m[2], m[2]), text)
def exact_pin_migration(path, before, after):
    if (not path.startswith(".github/workflows/") or path in {WORKFLOW, ".github/workflows/engineering-agent-guard.yml"}
            or not regular(before) or not regular(after) or before[0] != after[0]):
        return False
    original = read_text(before)
    expected = pinned_text(original)
    return expected != original and read_text(after) == expected

def changed(old, new):
    return sorted(p for p in old.keys() | new.keys() if old.get(p) != new.get(p))
def load_manifest(head_tree):
    m = json.loads(read_text(head_tree.get(MANIFEST)))
    if (not isinstance(m, dict) or set(m) != {"version", "repository", "baseline"}
            or type(m["version"]) is not int or m["version"] != 3
            or not isinstance(m["repository"], str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", m["repository"])
            or not isinstance(m["baseline"], str) or not HEX.fullmatch(m["baseline"])):
        raise ValueError("invalid manifest")
    return m
def audit(head_ref, expected_base=None):
    head = commit(head_ref)
    ht = tree(head)
    m = load_manifest(ht)
    base = commit(m["baseline"])
    if base != m["baseline"] or (expected_base is not None and base != expected_base):
        raise ValueError("baseline mismatch")
    if git("merge-base", base, head).decode().strip() != base:
        raise ValueError("baseline not ancestor")
    bt = tree(base)
    issues, notes = [], []
    def issue(rule, path, at=head):
        issues.append({"rule": rule, "path": safe_path(path), "commit": at[:12]})
    for path in GOV_FILES:
        if not regular(ht.get(path)):
            issue("governance-file-missing", path)
    for path in changed(bt, ht):
        if protected(path) and (path not in GOV_FILES or path in bt) and not exact_pin_migration(path, bt.get(path), ht.get(path)):
            issue("protected-baseline-change", path)
    # Verify exact candidate workflow, but only a protected external checker can
    # prevent the candidate from modifying both the script and the template.
    if read_text(ht.get(WORKFLOW)) != EXPECTED_WORKFLOW:
        issue("workflow-template", WORKFLOW)
    revs = git("rev-list", "--reverse", "--topo-order", "--max-count=" + str(MAX_COMMITS + 1),
               base + ".." + head).decode().splitlines()
    if len(revs) > MAX_COMMITS:
        raise ValueError("history limit exceeded")
    seen, total, files = set(), 0, 0
    for rev in revs:
        current = tree(rev)
        parents = git("rev-list", "--parents", "-n", "1", rev).decode().split()[1:]
        paths = set()
        for parent in parents:
            paths.update(changed(tree(parent), current))
        for path in sorted(paths):
            files += 1
            if files > MAX_FILES:
                raise ValueError("history file limit exceeded")
            if kinds(path):
                issue("credential-like-filename", path, rev)
            item = current.get(path)
            if item is None:
                continue
            if sensitive(path):
                issue("sensitive-path", path, rev)
            if protected(path) and (path not in GOV_FILES or path in bt) and item != bt.get(path) and not exact_pin_migration(path, bt.get(path), item):
                issue("historical-control-change", path, rev)
            if not regular(item):
                issue("nonregular-history-object", path, rev)
                continue
            if item[2] in seen:
                continue
            seen.add(item[2])
            try:
                data = blob(item)
                total += len(data)
                if total > MAX_TOTAL:
                    raise OverflowError("history byte limit")
                if b"\0" in data:
                    raise ValueError("binary")
                content = data.decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                issue("unscannable-history-object", path, rev)
                continue
            for name in sorted({k for line in content.splitlines() for k in kinds(line)}):
                issue(name, path, rev)
    actions = collections.Counter()
    manifests = []
    for path, item in sorted(ht.items()):
        if PurePosixPath(path.lower()).name in DEPENDENCIES:
            manifests.append(safe_path(path))
        if path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
            refs = action_refs(read_text(item))
            for ref in refs:
                state = "sha-pinned" if pinned_action(ref) else "review"
                actions[state] += 1
                if state == "review":
                    if item != bt.get(path):
                        issue("new-unpinned-action", path)
                    else:
                        notes.append({"rule": "existing-action-not-sha-pinned", "path": safe_path(path)})
    report = {"schema": 3, "repository": m["repository"], "baseline": base, "head": head,
              "commits_reviewed": len(revs), "blob_objects_reviewed": len(seen),
              "changed_path_events": files, "action_reference_counts": dict(actions),
              "dependency_manifest_paths": manifests, "findings": issues, "advisories": notes,
              "checks": {"candidate_governance": "FAIL" if issues else "PASS",
                         "external_enforcement": "NOT_CONFIGURED",
                         "dependency_vulnerability_scan": "NOT_RUN",
                         "project_test_status": "EXTERNAL_CI"},
              "release_readiness": "OWNER_REVIEW_REQUIRED"}
    return report
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--head", default="HEAD")
    p.add_argument("--expected-base")
    args = p.parse_args()
    try:
        report = audit(args.head, args.expected_base)
        print(json.dumps(report, ensure_ascii=True, sort_keys=True))
        print("RESULT:", report["checks"]["candidate_governance"])
        return int(bool(report["findings"]))
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError, OverflowError):
        print("RESULT: FAIL (incomplete or invalid governance evidence)")
        return 1
EXPECTED_WORKFLOW = "name: Engineering governance\non:\n  push:\n    branches: ['upgrade/engineering-agent-standard-v3']\n  pull_request:\n    branches: ['upgrade/engineering-agent-standard-v2']\npermissions:\n  contents: read\njobs:\n  review:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    steps:\n      - uses: actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd\n        with:\n          fetch-depth: 0\n          persist-credentials: false\n      - name: Governance regression tests\n        run: python3 -m unittest discover -s .governance -p 'test_*.py' -v\n      - name: Review baseline and incremental history\n        env:\n          PR_HEAD: ${{ github.event.pull_request.head.sha }}\n        run: python3 .governance/governance.py --head \"${PR_HEAD:-HEAD}\"\n      - name: Replay V2 baseline checks against V1 and main\n        env:\n          PR_HEAD: ${{ github.event.pull_request.head.sha }}\n        run: python3 .governance/integration.py --head \"${PR_HEAD:-HEAD}\"\n  dependency-review:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    steps:\n      - uses: actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd\n        with:\n          persist-credentials: false\n      - name: Public dependency advisory query (OSV)\n        run: python3 .governance/dependency_review.py\n"
if __name__ == "__main__":
    raise SystemExit(main())
