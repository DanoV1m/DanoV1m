import unittest
import contextlib
import io
import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
import agent_guard as guard

class GuardTests(unittest.TestCase):
    def test_github_token(self):
        self.assertIn("github-token", guard.secret_kinds("gh" + "p_" + "a" * 36))
    def test_aws_key(self):
        self.assertIn("aws-key", guard.secret_kinds("AK" + "IA" + "A" * 16))
    def test_private_key(self):
        self.assertIn("private-key", guard.secret_kinds("-----BEGIN " + "PRIVATE KEY-----"))
    def test_literal(self):
        self.assertIn("credential-literal", guard.secret_kinds('api_key = "' + "a" * 25 + '"'))
    def test_safe_reference(self):
        self.assertEqual(guard.secret_kinds("Use API_KEY from the environment"), [])
    def test_sensitive_paths(self):
        for p in (".env.local", "nested/id_rsa", "keys/test.pem"):
            self.assertTrue(guard.secret_path(p))
        self.assertFalse(guard.secret_path(".env.example"))
    def test_deployment_paths(self):
        for p in ("vercel.json", ".github/workflows/ci.yml", "infra/main.tf", "app/Dockerfile"):
            self.assertTrue(guard.deployment_risk(p))
        self.assertFalse(guard.deployment_risk("docs/ENGINEERING_AGENT_STANDARD.md"))
    def test_added_lines(self):
        self.assertEqual(list(guard.added_lines("+++ b/a\n@@ -1 +1,2 @@\n-old\n+new\n+++ tricky\n context")), ["new", "++ tricky"])
    def test_instruction_contract(self):
        policy = {"heading": "## Project guidance"}
        text = "\n".join((*guard.REQUIRED_TEXT, policy["heading"]))
        self.assertEqual(guard.check_instructions(text, policy), [])
        self.assertIn(policy["heading"], guard.check_instructions("", policy))
    def test_bootstrap_workflow(self):
        self.assertIn("contents: read", guard.EXPECTED_WORKFLOW)
        self.assertIn("persist-credentials: false", guard.EXPECTED_WORKFLOW)
        self.assertNotIn("pull_request_target", guard.EXPECTED_WORKFLOW)
        self.assertNotIn("secrets.", guard.EXPECTED_WORKFLOW)

class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.patch = patch.object(guard, "ROOT", self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.git("init", "-q")
        self.git("config", "user.name", "Synthetic Test")
        self.git("config", "user.email", "synthetic@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.policy = {"version": 2, "heading": "## Project guidance", "required_paths": ["src/core.py"]}
        self.write("src/core.py", "value = 1\n")
        self.write("AGENTS.md", "\n".join((*guard.REQUIRED_TEXT, self.policy["heading"])) + "\n")
        self.base = self.commit()
        self.write(guard.POLICY, json.dumps(self.policy) + "\n")
        self.write(guard.GUARD, guard.EXPECTED_WORKFLOW)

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

    def check(self, base=None):
        head = self.commit()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            try:
                code = guard.validate(base or self.base, head)
            except (ValueError, subprocess.CalledProcessError, OSError):
                code = 1
        return code, output.getvalue()

    def assert_rule(self, rule, base=None):
        code, output = self.check(base)
        self.assertEqual(code, 1, output)
        self.assertIn('"' + rule + '"', output)
        return output

    def test_clean_bootstrap(self):
        self.assertEqual(self.check()[0], 0)

    def test_empty_diff_after_bootstrap(self):
        base = self.commit()
        self.assertEqual(self.check(base)[0], 0)

    def test_secret_in_diff_disabled_file(self):
        self.write(".gitattributes", "secret.txt -diff\n")
        token = "gh" + "p_" + "a" * 36
        self.write("secret.txt", token + "\n")
        self.assertNotIn(token, self.assert_rule("secret-pattern"))

    def test_secret_in_filename_is_redacted(self):
        token = "gh" + "p_" + "b" * 36
        self.write(token + ".txt", "harmless\n")
        self.assertNotIn(token, self.assert_rule("secret-pattern"))

    def test_binary_and_non_utf8(self):
        self.write("image.dat", b"a\0b")
        self.write("invalid.txt", b"\xff")
        self.assert_rule("binary-review")

    def test_symlink_required_path(self):
        p = self.root / "src/core.py"
        p.unlink()
        p.symlink_to("../AGENTS.md")
        self.assert_rule("required-path")

    def test_symlink_added(self):
        (self.root / "link").symlink_to("AGENTS.md")
        self.assert_rule("file-type-review")

    def test_deleted_required_path(self):
        (self.root / "src/core.py").unlink()
        self.assert_rule("required-path")

    def test_policy_downgrade_against_base(self):
        base = self.commit()
        self.write(guard.POLICY, json.dumps({**self.policy, "required_paths": ["AGENTS.md"]}) + "\n")
        self.assert_rule("policy-integrity", base)

    def test_invalid_policy_empty(self):
        self.write(guard.POLICY, json.dumps({**self.policy, "required_paths": []}) + "\n")
        self.assertEqual(self.check()[0], 1)

    def test_guard_changed_after_bootstrap(self):
        base = self.commit()
        self.write(".engineering/agent_guard.py", "pass\n")
        self.assert_rule("guard-integrity", base)

    def test_hidden_instructions(self):
        self.write("AGENTS.md", "<!--\n" + "\n".join((*guard.REQUIRED_TEXT, self.policy["heading"])) + "\n-->\n")
        self.assert_rule("instructions")

    def test_fenced_instructions(self):
        marker = chr(96) * 3
        self.write("AGENTS.md", marker + "\n" + "\n".join((*guard.REQUIRED_TEXT, self.policy["heading"])) + "\n" + marker + "\n")
        self.assert_rule("instructions")

    def test_nested_instructions(self):
        self.write("src/AGENTS.md", "override\n")
        self.assert_rule("instructions-review")

    def test_deployment_manifest(self):
        self.write("package.json", "{}\n")
        self.assert_rule("deployment-review")

    def test_workflow_changed(self):
        self.write(guard.GUARD, guard.EXPECTED_WORKFLOW + "# change\n")
        self.assert_rule("workflow-integrity")

    def test_oversized_file(self):
        self.write("large.txt", b"x" * (guard.MAX_BLOB + 1))
        self.assert_rule("scan-limit")

    def test_quoted_json_and_unquoted_credentials(self):
        value = "a" * 24
        self.write("config.json", json.dumps({"password": value}) + "\n")
        self.write("config.txt", "APP_API_KEY=" + value + "\n")
        output = self.assert_rule("secret-pattern")
        self.assertIn("quoted-json-credential", output)
        self.assertIn("unquoted-credential", output)
        self.assertNotIn(value, output)

    def test_sensitive_env_file(self):
        self.write(".envrc", "export MODE=test\n")
        self.assert_rule("sensitive-path")

    def test_literal_pathspec(self):
        self.write(":(glob)*", "normal text\n")
        self.assertEqual(self.check()[0], 0)

    def test_safe_env_template(self):
        self.write(".env.example", "API_KEY=\n")
        self.assertEqual(self.check()[0], 0)

    def test_deleted_secret_file_allowed(self):
        base = self.commit()
        self.write(".env", "temporary\n")
        prior = self.commit()
        (self.root / ".env").unlink()
        self.assertEqual(self.check(prior)[0], 0)


if __name__ == "__main__":
    unittest.main()
