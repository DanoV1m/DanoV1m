import unittest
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

if __name__ == "__main__":
    unittest.main()
