# Engineering Agent Standard v1.0

## Scope and change control
- These instructions apply throughout this repository; read any more-specific AGENTS.md before editing its subtree. Follow explicit owner authorization and higher-priority instructions.
- Read README, relevant engineering docs, existing tests and CI before changing code. Identify the base commit, affected files, assumptions and risks; make the smallest justified change.
- Work only on an explicitly approved development branch. Never change the default or production branch, merge, enable auto-merge, release, deploy, publish, change access, connect services, or edit another repository without separate explicit owner approval.
- Before creating a branch, pushing or opening a PR, inspect workflow triggers, deployment configuration and known hosting integrations. If a connected host's branch/preview policy is unknown or an unintended deployment is possible, stop and report the blocker; do not alter deployment settings.
- Never commit credentials, private data, local configuration, or generated secrets. Use synthetic fixtures and least privilege. Do not run unreviewed scripts or weaken security or tests to obtain a passing result.
- Preserve existing licenses, attribution, documented limitations, and verified historical results. Do not invent performance measurements, hardware validation, academic credentials, or test outcomes.

## Quality gate
- Validate equations, units, assumptions, ranges, boundary conditions and numerical tolerances wherever applicable. Add focused regression tests for changed behavior; preserve backward compatibility unless approved.
- Run the relevant commands below and the repository's CI-equivalent checks. Distinguish passed, failed, skipped and not run; record actual commands and environment. Never claim success from inspection alone.
- Inspect the final diff for scope, secrets, unintended generated files, documentation accuracy and deployment risk. Use a draft PR for owner review, with base/head SHA, summary, validation evidence, known limitations and rollback instructions. Do not merge it.
- Do not treat this file as a security enforcement mechanism: branch rules, CI and deployment controls remain independent.

## GitHub profile guidance
- Preserve Engineering Command Center identity, existing SVG assets, links and responsive presentation. README claims must be traceable to actual repositories and evidence. Do not expose private repo names, activity details, secrets or personal data; public stats must remain clearly labeled.
- Keep scheduled telemetry separate from proposed changes. The existing telemetry workflow targets main on schedule/manual dispatch; do not invoke it, modify it, or push generated assets to main. Never connect Spotify without separate approval.
- Run `python3 scripts/telemetry.py --test` and `python3 scripts/visual_preview.py` per .github/workflows/profile-validation.yml. Live telemetry is optional only when authorized and read-only; do not publish generated output. Inspect SVG XML, alt text, contrast, mobile layout, links and reduced-motion/static fallback.
- Do not fabricate language proficiency from byte counts, contribution data, project maturity, or render illustrations as measured results. Preserve existing telemetry methodology and distinguish aggregate contributions from private details.
