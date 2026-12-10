import base64
import contextlib
import copy
import importlib.util
import io
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / ".github/actions/dependency-automerge/dependency_automerge.py"
)
SPEC = importlib.util.spec_from_file_location("dependency_automerge", SCRIPT)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)

HEAD = "1" * 40
BASE = "2" * 40
NEW_HEAD = "3" * 40
REPO = "yeasy/example"
PATH = f"repos/{REPO}"
REQUIRED = ["build"]
BOT = {"login": "dependabot[bot]"}

SINGLE = """Bump ws from 8.22.1 to 8.23.1

Bumps [ws](https://github.com/websockets/ws) from 8.22.1 to 8.23.1.

---
updated-dependencies:
- dependency-name: ws
  dependency-version: 8.23.1
  dependency-type: indirect
...

Signed-off-by: dependabot[bot] <support@github.com>
"""

GROUP = '''Bump two Actions

Updates \x60actions/setup-node\x60 from 7.1.0 to 7.2.0
Updates \x60actions/checkout\x60 from 6.0.2 to 6.0.3

---
updated-dependencies:
- dependency-name: actions/setup-node
  dependency-version: 7.2.0
  update-type: version-update:semver-minor
  dependency-group: actions
- dependency-name: actions/checkout
  dependency-version: 6.0.3
  update-type: version-update:semver-patch
  dependency-group: actions
...
'''

PULL = {
    "number": 17, "state": "open", "draft": False, "user": BOT,
    "base": {"ref": "main", "sha": BASE}, "changed_files": 1,
    "head": {"ref": "dependabot/npm_and_yarn/ws-8.23.1", "sha": HEAD,
             "repo": {"full_name": REPO}},
    "mergeable": True, "mergeable_state": "clean",
    "requested_reviewers": [], "requested_teams": [],
}
COMMIT = {
    "sha": HEAD, "author": BOT, "committer": {"login": "web-flow"},
    "commit": {"verification": {"verified": True}, "message": SINGLE},
}
CHECK = {
    "name": "build", "head_sha": HEAD, "status": "completed",
    "conclusion": "success", "app": {"id": 15368},
}


def ready_api():
    data = copy.deepcopy({
        PATH: {"default_branch": "main", "allow_auto_merge": True,
               "allow_merge_commit": True, "allow_squash_merge": True},
        f"{PATH}/branches/main": {
            "protected": True,
            "protection": {"required_status_checks": {"contexts": REQUIRED}},
        },
        f"{PATH}/pulls?state=open&base=main&per_page=100": [[PULL]],
        f"{PATH}/pulls/17": PULL,
        f"{PATH}/pulls/17/commits?per_page=100": [[COMMIT]],
        f"{PATH}/pulls/17/files?per_page=100": [[{
            "filename": "tools/mermaid/package-lock.json", "status": "modified",
            "patch": "@@ -1 +1 @@\n-old\n+new",
        }]],
        f"{PATH}/commits/{HEAD}/check-runs?filter=latest&app_id=15368&per_page=100": [
            {"check_runs": [CHECK]},
        ],
        f"{PATH}/pulls/17/merge": {"merged": True},
        f"{PATH}/actions/workflows/pages.yml": {"state": "active"},
        f"{PATH}/actions/workflows/pages.yml/dispatches": {"workflow_run_id": 123},
    })
    return data, Mock(side_effect=lambda path, **kwargs: data[path])


class DependencyAutomergeTests(unittest.TestCase):
    def test_mergeability_is_retried_only_while_github_is_calculating(self):
        path = f"{PATH}/pulls/7"
        loading = dict(PULL, mergeable=None, mergeable_state="unknown")
        request = Mock(side_effect=[loading, PULL])
        with patch.object(gate.time, "sleep") as wait:
            self.assertIs(gate.settled_pull(path, request), PULL)
        self.assertEqual(request.call_count, 2)
        wait.assert_called_once_with(2)

    def test_complete_group_members_parsed(self):
        self.assertEqual(gate.signed_updates(GROUP), [
            ("actions/setup-node", "7.1.0", "7.2.0"),
            ("actions/checkout", "6.0.2", "6.0.3"),
        ])

    def test_indirect_upgrade_without_explicit_update_type(self):
        self.assertEqual(gate.signed_updates(SINGLE), [("ws", "8.22.1", "8.23.1")])

    def test_unsupported_group_member_holds_group(self):
        cases = {
            "major": GROUP.replace("6.0.3", "7.0.0"),
            "zero-minor": GROUP.replace("6.0.2", "0.0.2").replace("6.0.3", "0.1.0"),
            "prerelease": GROUP.replace("6.0.3", "6.0.3-beta.1"),
            "downgrade": GROUP.replace("6.0.3", "6.0.1"),
            "missing_old_version": GROUP.replace("from 6.0.2 ", ""),
            "version_mismatch": GROUP.replace("dependency-version: 6.0.3", "dependency-version: 6.0.4"),
            "extra_entry": GROUP.replace("...\n", "- dependency-name: surprise\n  dependency-version: 1.0.0\n...\n"),
        }
        for name, message in cases.items():
            with self.subTest(name=name), self.assertRaises(gate.Hold):
                gate.signed_updates(message)

    def test_verified_ci_pins(self):
        old, new = "a" * 40, "b" * 40
        updates = [("actions/checkout", "6.0.2", "6.0.3")]
        patch = (
            f"@@ -1 +1 @@\n-      - uses: actions/checkout@{old} # v6.0.2\n"
            f"+      - uses: actions/checkout@{new} # v6.0.3"
        )
        def official_tag(path, **_):
            if "/v6." not in path:
                raise gate.APIError(path, "gh: not found (HTTP 404)")
            return {"object": {"type": "commit", "sha": old if path.endswith("v6.0.2") else new}}

        request = Mock(side_effect=official_tag)
        self.assertEqual(gate.verify_workflow_patch(patch, updates, request), set(updates))
        self.assertEqual(request.call_count, 4)
        request.side_effect = lambda *_args, **_kwargs: {"object": {"type": "commit", "sha": old}}
        with self.assertRaisesRegex(gate.Hold, "official upstream tags"):
            gate.verify_workflow_patch(patch, updates, request)
        with self.assertRaisesRegex(gate.Hold, "replace existing pins"):
            gate.verify_workflow_patch(patch + "\n+      - run: ./untrusted.sh", updates, request)

    def test_privileged_base_or_release_name_is_held(self):
        uploads = base64.b64encode(b"name: CI\npermissions: {contents: write}\n").decode()
        request = Mock(return_value={"content": uploads})
        for filename, message in (
            (".github/workflows/ci.yml", "writes"),
            (".github/workflows/release.yml", "release"),
        ):
            with self.subTest(filename=filename), self.assertRaisesRegex(gate.Hold, message):
                gate.validate_files(REPO, BASE, [{
                    "filename": filename, "status": "modified", "patch": "-old\n+new",
                    "additions": 1, "deletions": 1,
                }], [], "dependabot/github_actions/actions-123", request)

    def test_dry_run_has_no_mutations(self):
        _, request = ready_api()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            gate.process(REPO, REQUIRED, ["pages.yml"], True, request)
        self.assertIn("eligible", output.getvalue())
        self.assertTrue(all(not call.kwargs.get("method") for call in request.call_args_list))

    def test_guarded_merge_then_default_branch_dispatch(self):
        _, request = ready_api()
        with contextlib.redirect_stdout(io.StringIO()):
            gate.process(REPO, REQUIRED, ["pages.yml"], False, request)
        writes = [call for call in request.call_args_list if call.kwargs.get("method")]
        self.assertEqual(len(writes), 2)
        self.assertEqual(writes[0].args, (f"{PATH}/pulls/17/merge",))
        self.assertEqual(writes[0].kwargs, {"method": "PUT", "data": {
            "sha": HEAD, "merge_method": "merge",
        }})
        self.assertEqual(writes[1].args, (f"{PATH}/actions/workflows/pages.yml/dispatches",))
        self.assertEqual(writes[1].kwargs, {"method": "POST", "data": {"ref": "main"}})

    def test_changed_head_after_checks_cannot_merge(self):
        data, request = ready_api()
        fresh = copy.deepcopy(PULL)
        fresh["head"]["sha"] = NEW_HEAD
        detail = iter((PULL, fresh))

        def response(path, **kwargs):
            if path == f"{PATH}/pulls/17":
                return next(detail)
            return data[path]

        request.side_effect = response
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            gate.process(REPO, REQUIRED, ["pages.yml"], False, request)
        self.assertIn("head changed", output.getvalue())
        self.assertTrue(all(not call.kwargs.get("method") for call in request.call_args_list))

    def test_old_failed_or_third_party_check_holds(self):
        for fields in (
            {"head_sha": NEW_HEAD}, {"conclusion": "failure"}, {"app": {"id": 1}},
        ):
            with self.subTest(fields=fields):
                data, request = ready_api()
                endpoint = f"{PATH}/commits/{HEAD}/check-runs?filter=latest&app_id=15368&per_page=100"
                data[endpoint][0]["check_runs"][0].update(fields)
                with self.assertRaisesRegex(gate.Hold, "current-head check"):
                    gate.check_pull(REPO, "main", PULL, REQUIRED, request)

    def test_manually_modified_head_or_nonbot_and_unsupported_files_hold(self):
        data, request = ready_api()
        data[f"{PATH}/pulls/17/commits?per_page=100"][0].append(COMMIT)
        with self.assertRaisesRegex(gate.Hold, "single signed"):
            gate.check_pull(REPO, "main", PULL, REQUIRED, request)
        data, request = ready_api()
        data[f"{PATH}/pulls/17/files?per_page=100"][0][0]["filename"] = "install.sh"
        with self.assertRaisesRegex(gate.Hold, "supported manifests"):
            gate.check_pull(REPO, "main", PULL, REQUIRED, request)
        with self.assertRaisesRegex(gate.Hold, "only open"):
            gate.check_pull(REPO, "main", dict(PULL, user={"login": "robot"}), REQUIRED, request)
        with self.assertRaisesRegex(gate.Hold, "requested reviewer"):
            gate.check_pull(REPO, "main", dict(PULL, requested_reviewers=[{"login": "user"}]), REQUIRED, request)

    def test_absent_server_required_context_holds_repository(self):
        data, request = ready_api()
        data[f"{PATH}/branches/main"]["protection"]["required_status_checks"]["contexts"] = []
        data[f"{PATH}/rules/branches/main"] = []
        with self.assertRaisesRegex(gate.Hold, "must be required"):
            gate.process(REPO, REQUIRED, [], False, request)
        self.assertTrue(all(not call.kwargs.get("method") for call in request.call_args_list))

    def test_failed_dispatch_leaves_a_visible_error_and_attempts_other_workflow(self):
        failed = gate.APIError("dispatch", "gh: unavailable (HTTP 503)")
        request = Mock(side_effect=[failed, {"workflow_run_id": 456}])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaisesRegex(RuntimeError, "Merge succeeded.*pages.yml"):
                gate.dispatch_after_merge(REPO, "main", ["pages.yml", "ci.yml"], request)
        self.assertIn("actions/runs/456", output.getvalue())
