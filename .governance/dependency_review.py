"""Query OSV for public package coordinates only; never install or send source files."""
import json
import re
import urllib.request
import urllib.error
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"^(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+$")
VERSION = re.compile(r"^[0-9][A-Za-z0-9.+!_-]{0,100}$")

def inventory():
    coords, gaps = set(), []
    def add(ecosystem, name, version):
        if isinstance(name, str) and isinstance(version, str) and NAME.fullmatch(name) and VERSION.fullmatch(version):
            coords.add((ecosystem, name, version))
        else:
            gaps.append("unsupported package coordinate")
    req = ROOT / "requirements.txt"
    if req.exists():
        for line in req.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9.+!_-]+)(?:\s*;.*)?", line)
            if match:
                add("PyPI", *match.groups())
            else:
                gaps.append("non-exact requirements entry")
    lock = ROOT / "package-lock.json"
    if lock.exists():
        data = json.loads(lock.read_text())
        for path, item in data["packages"].items():
            if not path:
                continue
            if not isinstance(item, dict) or not str(item.get("resolved", "")).startswith("https://registry.npmjs.org/"):
                gaps.append("non-public or unresolved npm lock entry")
                continue
            add("npm", item.get("name", path.rsplit("node_modules/", 1)[-1]), item.get("version"))
    elif (ROOT / "package.json").exists():
        data = json.loads((ROOT / "package.json").read_text())
        if any(data.get(k) for k in ("dependencies", "devDependencies", "optionalDependencies")):
            gaps.append("npm manifest without lock")
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        for line in path.read_text().splitlines():
            if "pip install" in line:
                for name, version in re.findall(r"\b(playwright|greenlet)==([0-9][A-Za-z0-9.+!_-]*)", line):
                    add("PyPI", name, version)
    return sorted(coords), gaps

def query(coords):
    findings = []
    for start in range(0, len(coords), 50):
        batch = coords[start:start+50]
        payload = {"queries": [{"package": {"ecosystem": e, "name": n}, "version": v} for e,n,v in batch]}
        req = urllib.request.Request("https://api.osv.dev/v1/querybatch", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=20) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError("response too large")
        results = json.loads(raw)["results"]
        if len(results) != len(batch):
            raise ValueError("incomplete advisory response")
        for coord, result in zip(batch, results):
            for vuln in result.get("vulns", []):
                vid = vuln["id"]
                if not isinstance(vid, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", vid):
                    raise ValueError("invalid advisory identifier")
                findings.append({"ecosystem": coord[0], "package": coord[1], "version": coord[2], "id": vid})
    return findings

def main():
    try:
        coords, gaps = inventory()
        if len(coords) > 1200:
            raise ValueError("coordinate budget exceeded")
        findings = query(coords)
        status = "FINDINGS" if findings else ("INCOMPLETE" if gaps else ("NO_KNOWN_MATCHES" if coords else "NO_SUPPORTED_COORDINATES"))
        print("DEPENDENCY_REVIEW:", json.dumps({"status": status, "queried": len(coords), "coverage_gaps": len(gaps),
            "findings": findings, "excluded": ["OS packages", "Arduino toolchain", "MATLAB products", "Action transitive dependencies", "unresolved or private package coordinates"]}, sort_keys=True))
        return int(bool(findings or gaps))
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
        print("DEPENDENCY_REVIEW: NOT_COMPLETE (inventory or advisory service unavailable)")
        return 1
if __name__ == "__main__":
    raise SystemExit(main())
