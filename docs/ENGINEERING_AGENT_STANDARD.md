# Engineering Agent Standard V2.0 — review gate

This stack builds on the unmerged V1.0 branch. Run from the repository root:

```sh
python3 -m unittest discover -s .engineering -p 'test_*.py' -v
python3 .engineering/agent_guard.py --base main --head HEAD
```

The guard checks the AGENTS.md contract, project-specific required paths, entire changed UTF-8 blobs and filenames for common credential patterns, sensitive filenames, deployment/CI changes, binary/nonregular changes, scan limits and diff whitespace. Findings use rule/path identifiers, not matched credentials. The exact initial guard workflow is the only CI bootstrap exception. The final audit reads raw Git blobs rather than diff-rendered content, validates the policy schema, requires regular file types, redacts credential-like filenames, checks visible instruction text, and rejects nested instruction changes. Once a base policy exists, it is authoritative and changes to the control plane require separate review. Initial bootstrap remains head-controlled and must be independently reviewed. Existing engineering tests remain independent; the guard is not a substitute for scientific, hardware, browser or application validation.

A failing check stops this CI job, not a push or external hosting webhook. The scanner is heuristic, not exhaustive (encoded secrets, unchanged files and historical commits are not covered); binary changes require review. It uses the committed diff from the merge base to the head, not the working tree. Changes to deployment-sensitive paths require a separately reviewed policy decision; do not bypass the guard or alter provider settings without authorization. Files above 2 MiB, aggregate scanned content above 16 MiB, more than 1000 changed paths, non-UTF-8/binary data, symlinks and submodules fail closed for review. Full changed-file scans may flag pre-existing content and are deliberately conservative. The workflow uses read-only checkout and no secrets. It runs on the V2 branch and pull requests targeting main or the V1 branch. It does not enable branch protection or required checks; the author of a PR can edit its own guard, so independent protected checks are necessary for adversarial enforcement. No auto-merge or deployment is configured.

For review: record head/base SHA, guard result, existing project CI result, scope and unresolved risks. V2 PR targets V1; do not merge either until owner approves the sequence. Close the draft to abandon; no changes to main are needed.
