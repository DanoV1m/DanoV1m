import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import governance as g

class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        p = patch.object(g, "ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        self.git("init", "-q")
        self.git("config", "user.name", "Synthetic")
        self.git("config", "user.email", "synthetic@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.write("AGENTS.md", "# Instructions\n")
        self.write(".engineering/policy.json", "{}\n")
        self.write(".github/workflows/ci.yml", "steps:\n  - uses: actions/checkout@v4\n")
        self.write("package.json", "{}\n")
        self.base = self.commit()
        for path in g.GOV_FILES:
            self.write(path, "review candidate\n")
        self.write(g.WORKFLOW, g.EXPECTED_WORKFLOW)
        self.write(g.MANIFEST, json.dumps({"version": 3, "repository": "synthetic/test", "baseline": self.base}) + "\n")
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, stderr=subprocess.DEVNULL)
    def write(self, path, content):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "synthetic", "--allow-empty")
        return self.git("rev-parse", "HEAD").decode().strip()
    def check(self):
        return g.audit(self.commit(), self.base)
    def rules(self, report):
        return {x["rule"] for x in report["findings"]}
    def test_clean_bootstrap_and_evidence(self):
        report = self.check()
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["checks"]["external_enforcement"], "NOT_CONFIGURED")
        self.assertEqual(report["release_readiness"], "OWNER_REVIEW_REQUIRED")
    def test_existing_tag_is_advisory(self):
        report = self.check()
        self.assertEqual(report["action_reference_counts"]["review"], 1)
        self.assertTrue(report["advisories"])
    def test_secret_deleted_in_later_commit(self):
        token = "gh" + "p_" + "a" * 36
        self.write("temporary.txt", token + "\n")
        self.commit()
        (self.root / "temporary.txt").unlink()
        report = self.check()
        self.assertIn("github-token", self.rules(report))
        self.assertNotIn(token, json.dumps(report))
    def test_secret_filename_redacted(self):
        token = "gh" + "p_" + "b" * 36
        self.write(token + ".txt", "test\n")
        report = self.check()
        self.assertIn("credential-like-filename", self.rules(report))
        self.assertNotIn(token, json.dumps(report))
    def test_baseline_policy_tamper(self):
        self.write(".engineering/policy.json", '{"changed":true}\n')
        self.assertIn("protected-baseline-change", self.rules(self.check()))
    def test_transient_policy_tamper(self):
        self.write(".engineering/policy.json", '{"changed":true}\n')
        self.commit()
        self.write(".engineering/policy.json", "{}\n")
        self.assertIn("historical-control-change", self.rules(self.check()))
    def test_manifest_change(self):
        self.write("package.json", '{"changed":true}\n')
        self.assertIn("protected-baseline-change", self.rules(self.check()))
    def test_new_workflow_unpinned(self):
        self.write(".github/workflows/extra.yml", "steps:\n  - uses: actions/checkout@v4\n")
        self.assertIn("new-unpinned-action", self.rules(self.check()))
    def test_workflow_template(self):
        self.write(g.WORKFLOW, g.EXPECTED_WORKFLOW + "# changed\n")
        self.assertIn("workflow-template", self.rules(self.check()))
    def test_binary(self):
        self.write("binary.dat", b"a\0b")
        self.assertIn("unscannable-history-object", self.rules(self.check()))
    def test_symlink(self):
        (self.root / "link").symlink_to("AGENTS.md")
        self.assertIn("nonregular-history-object", self.rules(self.check()))
    def test_sensitive_path(self):
        self.write(".env.local", "MODE=test\n")
        self.assertIn("sensitive-path", self.rules(self.check()))
    def test_missing_governance_file(self):
        (self.root / ".governance/test_governance.py").unlink()
        self.assertIn("governance-file-missing", self.rules(self.check()))
    def test_wrong_expected_base(self):
        with self.assertRaises(ValueError):
            g.audit(self.commit(), "0" * 40)
    def test_invalid_manifest(self):
        self.write(g.MANIFEST, "{}\n")
        with self.assertRaises(ValueError):
            self.check()
    def test_history_budget(self):
        with patch.object(g, "MAX_COMMITS", 0):
            with self.assertRaises(ValueError):
                self.check()
    def test_exact_pin_only_migration(self):
        path = ".github/workflows/ci.yml"
        text = (self.root / path).read_text()
        self.write(path, g.pinned_text(text))
        self.assertEqual(self.check()["findings"], [])
    def test_pin_migration_with_other_change(self):
        path = ".github/workflows/ci.yml"
        self.write(path, g.pinned_text((self.root / path).read_text()) + "# unexpected change\n")
        self.assertIn("protected-baseline-change", self.rules(self.check()))
    def test_pin_wrong_sha(self):
        self.write(".github/workflows/ci.yml", "steps:\n  - uses: actions/checkout@" + "a" * 40 + "\n")
        self.assertIn("protected-baseline-change", self.rules(self.check()))
    def test_action_pin(self):
        self.assertTrue(g.pinned_action("actions/checkout@" + "a" * 40))
        self.assertFalse(g.pinned_action("actions/checkout@v4"))
        self.assertFalse(g.pinned_action("docker://image:latest"))
if __name__ == "__main__":
    unittest.main()
