import re
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import validate_docs  # noqa: E402


class ReleaseIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = (ROOT / ".github/workflows/docs.yml").read_text(
            encoding="utf-8"
        )
        cls.english = (ROOT / "README.md").read_text(encoding="utf-8")
        cls.chinese = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
        cls.version = validate_docs.extract_version(
            (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        )

    def test_external_actions_are_full_sha_pinned_with_version_comments(self):
        uses_lines = re.findall(
            r"^\s*-\s+uses:\s+(?P<target>\S+?)(?:\s+#\s+(?P<version>\S+))?\s*$",
            self.workflow,
            re.MULTILINE,
        )
        self.assertTrue(uses_lines, "workflow must use at least one action")

        for target, version in uses_lines:
            if target.startswith("./"):
                continue
            action, separator, ref = target.rpartition("@")
            self.assertTrue(separator and "/" in action, target)
            self.assertRegex(ref, r"\A[0-9a-f]{40}\Z", target)
            self.assertRegex(version, rf"\Av{validate_docs.SEMVER_PATTERN}\Z", target)

    def test_workflow_uses_read_only_permissions_and_release_event(self):
        pre_jobs = self.workflow.split("\njobs:\n", 1)[0]
        self.assertEqual(pre_jobs.partition("\npermissions:\n")[2].strip(), "contents: read")
        self.assertEqual(len(re.findall(r"""(?m)^ *['"]?permissions['"]?\s*:""", self.workflow)), 1)
        self.assertNotRegex(self.workflow, r"""(?m)^ *(?:- +)?['"]?continue-on-error['"]?\s*:""")
        self.assertIn("on:\n  push:\n    branches: [main]\n    tags: ['v*']\n  pull_request:\n", pre_jobs)
        self.assertRegex(
            pre_jobs,
            r"(?m)^  release:\n    types: \[published\]$",
        )

    def test_release_job_validates_tag_and_public_templates(self):
        job = self.workflow.split("\n  release-integrity:\n", 1)[1]
        self.assertEqual(len(re.findall(r"""(?m)^ *(?:- +)?['"]?if['"]?\s*:""", job)), 1)
        self.assertIn(
            "    if: github.event_name == 'release' || "
            "(github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v'))\n",
            job,
        )
        self.assertIn("      RELEASE_TAG: ${{ github.event.release.tag_name || github.ref_name }}\n", job)
        self.assertIn("          ref: ${{ env.RELEASE_TAG }}\n", job)
        self.assertIn("          persist-credentials: false\n", job)
        self.assertIn('        run: python3 scripts/validate_docs.py --release-tag "$RELEASE_TAG"\n', job)
        for name in validate_docs.DOCUMENTS:
            self.assertIn(f'"https://raw.githubusercontent.com/yeasy/agentgo/${{RELEASE_TAG}}/{name}"', job)
            self.assertIn(f'          cmp {name} "$download_dir/{name}"\n', job)

    def test_release_validator_compares_the_actual_tag_exactly(self):
        expected = f"v{self.version}"
        for tag in (expected, "v0.0.0-mismatch", expected + "-rc.1", self.version, ""):
            with self.subTest(tag=tag):
                result = subprocess.run(
                    [sys.executable, "-B", "scripts/validate_docs.py", "--release-tag", tag],
                    cwd=ROOT, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0 if tag == expected else 1, result.stderr)
                if tag != expected:
                    self.assertIn("does not match template tag", result.stderr)

    def test_ci_runs_contract_suite_not_physical_parity_checks(self):
        contract = self.workflow.split("\n  contract:\n", 1)[1].split("\n  links:\n", 1)[0]
        self.assertNotRegex(contract, r"""(?m)^ *(?:- +)?['"]?if['"]?\s*:""")
        self.assertIn("          fetch-depth: 0\n", contract)
        self.assertIn("          command -v pwsh\n", contract)
        self.assertIn("          python3 scripts/validate_docs.py\n", contract)
        self.assertIn("          python3 scripts/regen_locks.py --check\n", contract)
        self.assertIn(
            "python3 -m unittest discover -s tests -p 'test_*.py' -v",
            contract,
        )
        self.assertNotIn("wc -l", self.workflow)
        self.assertNotIn("grep -n '^#'", self.workflow)

    def test_link_check_does_not_hide_security_reporting(self):
        self.assertNotIn("github\\.com/yeasy/AgentGo/security", self.workflow)

    def test_dependabot_tracks_github_actions_weekly(self):
        dependabot = (ROOT / ".github/dependabot.yml").read_text(encoding="utf-8")
        self.assertRegex(dependabot, r'(?m)^version: 2$')
        self.assertRegex(
            dependabot,
            r'(?m)^  - package-ecosystem: "github-actions"$',
        )
        self.assertRegex(dependabot, r'(?m)^    directory: "/"$')
        self.assertRegex(dependabot, r'(?m)^      interval: "weekly"$')

    def test_python_cache_artifacts_are_ignored(self):
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertRegex(gitignore, r"(?m)^__pycache__/$")
        self.assertRegex(gitignore, r"(?m)^\*\.py\[cod\]$")

    def test_default_template_downloads_are_release_pinned(self):
        for name, readme in zip(validate_docs.DOCUMENTS, (self.english, self.chinese)):
            refs = re.findall(r"https://raw\.githubusercontent\.com/yeasy/agentgo/([^)'\s`]+)", readme)
            self.assertEqual(refs, [f"v{self.version}/{name}"] * 4, name)

        self.assertIn("unreleased edge channel", self.english)
        self.assertIn("未发布的 edge 通道", self.chinese)


if __name__ == "__main__":
    unittest.main()
