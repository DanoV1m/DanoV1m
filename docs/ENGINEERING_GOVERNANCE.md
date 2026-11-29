# Engineering Agent Standard V3.0 — governance candidate

## Evidence and scope
V3 is stacked on V2, which remains unmerged. The baseline manifest pins the reviewed V2 commit. The read-only checker compares control files and dependency manifests against that commit, inventories workflow action references, scans changed Git objects across the incremental commit history (including deleted-in-later-commit content), and emits a machine-readable report. It does not upload artifacts, contact a registry, modify repository settings or deploy. Existing V2 controls are unchanged. Run:

```sh
python3 -m unittest discover -s .governance -p 'test_*.py' -v
python3 .governance/governance.py --head HEAD
```

For a trusted review supply the approved baseline independently using `--expected-base` and execute the reviewed checker from a trusted checkout, not arbitrary PR code. This candidate workflow itself is head-controlled during bootstrap. It is NOT independent enforcement. A green result is only evidence of the checks actually run; no numerical release score is fabricated. Existing mutable action references are reported as advisories; dependencies are inventoried, not vulnerability-scanned. Review action digests and dependency lockfiles before approval. History coverage starts at the pinned V2 commit, is limited to 100 commits, 1000 changed path events, 2 MiB per object and 32 MiB total; binary and nonregular files require review. No entire-history or encoded-secret guarantee. No matched credential values are emitted.

## Branch protection proposal — NOT APPLIED
1. Owner reviews the exact stacked V1, V2 and V3 diffs and CI evidence. Keep all branches and draft PRs; no merge or retarget without explicit approval.
2. Establish an independently trusted policy/checker on a reviewed protected ref or separate owner-controlled governance repository. Prefer GitHub ruleset required workflows where supported; otherwise use a trusted check app/service. Never run PR-provided code with elevated credentials. Verify plan/feature support and exact required check contexts before activation.
3. Protect main and any verified production branch: require PR, owner-independent approval where feasible, dismiss stale approvals, resolve conversations, block force pushes and deletions, require the independently trusted governance check and project-specific checks. Use a documented emergency recovery route; avoid a sole-maintainer lockout. Apply first to one pilot repository with owner approval and test with a harmless draft.
4. Keep CI permissions read-only by default; separate release credentials and approval environments. Review hosting-provider branch/preview policies independently. A check cannot prevent a push-triggered external deployment.
5. For future dependency changes require reviewed pins/lockfile updates, vulnerability/advisory evidence and regression tests. Never auto-update or publish from this gate.
6. Before integrating V3, resolve V2's deliberate rejection of new workflow/control changes with an explicitly reviewed bootstrap migration; do not disable V2 or force merge. Verify the combined check behavior on a candidate branch. Existing V1/V2 branches and PRs are not modified by V3.
7. Rollback plan: close draft and leave branch intact; after any future approved protection changes, owner retains previous settings snapshot and can restore through the authorized admin interface. Do not change protections now.

## Governance evidence / future dashboard
The JSON report contains baseline/head SHA, bounded history counts, action pin counts, manifest paths, findings/advisories and explicit NOT_RUN/NOT_CONFIGURED statuses. Aggregate only public-safe counts across repos; keep private evidence private. Full release readiness also requires project CI, human review, deployment verification and owner authorization. Do not infer completion from a green check alone.
