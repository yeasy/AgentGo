import base64
import contextlib
import copy
import importlib.util
import io
import json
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
MERGED = "4" * 40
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
    "parents": [{"sha": BASE}],
    "commit": {"verification": {"verified": True}, "message": SINGLE},
}
CHECK = {
    "name": "build", "head_sha": HEAD, "status": "completed",
    "conclusion": "success", "app": {"id": 15368},
}


def content(value):
    raw = (value if isinstance(value, str) else json.dumps(value)).encode()
    return {"content": base64.b64encode(raw).decode(), "size": len(raw)}


def ready_api():
    data = copy.deepcopy({
        PATH: {"default_branch": "main", "allow_auto_merge": True,
               "allow_merge_commit": True, "allow_squash_merge": True},
        f"{PATH}/branches/main": {
            "protected": True, "commit": {"sha": BASE},
            "protection": {"required_status_checks": {"contexts": REQUIRED}},
        },
        f"{PATH}/rules/branches/main?per_page=100": [[]],
        f"{PATH}/pulls?state=open&base=main&per_page=100": [[PULL]],
        f"{PATH}/pulls/17": PULL,
        f"{PATH}/pulls/17/commits?per_page=100": [[COMMIT]],
        f"{PATH}/pulls/17/files?per_page=100": [[{
            "filename": "tools/mermaid/package-lock.json", "status": "modified",
            "patch": '@@ -1 +1 @@\n-  "version": "8.22.1"\n+  "version": "8.23.1"',
            "additions": 1, "deletions": 1,
        }]],
        f"{PATH}/contents/tools/mermaid/package-lock.json?ref={BASE}": content({
            "packages": {"node_modules/ws": {"version": "8.22.1", "integrity": "old"}},
        }),
        f"{PATH}/contents/tools/mermaid/package-lock.json?ref={HEAD}": content({
            "packages": {"node_modules/ws": {"version": "8.23.1", "integrity": "new"}},
        }),
        f"{PATH}/commits/{HEAD}/check-runs?filter=latest&app_id=15368&per_page=100": [
            {"check_runs": [CHECK]},
        ],
        f"{PATH}/pulls/17/merge": {"merged": True, "sha": MERGED},
        f"{PATH}/actions/workflows/pages.yml": {"state": "active"},
        f"{PATH}/contents/.github/workflows/pages.yml?ref={BASE}": content("on:\n  workflow_dispatch:\n"),
        f"{PATH}/actions/workflows/pages.yml/dispatches": {"workflow_run_id": 123},
    })

    def response(path, **kwargs):
        if path == f"{PATH}/pulls/17/merge" and kwargs.get("method") == "PUT":
            data[f"{PATH}/branches/main"]["commit"]["sha"] = MERGED
        return data[path]

    return data, Mock(side_effect=response)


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

    def test_stale_parent_or_base_change_holds_the_pull(self):
        for changed in ("parent", "base", "branch"):
            with self.subTest(changed=changed):
                data, request = ready_api()
                pr = copy.deepcopy(PULL)
                branch = copy.deepcopy(data[f"{PATH}/branches/main"])
                if changed == "parent":
                    data[f"{PATH}/pulls/17/commits?per_page=100"][0][0]["parents"] = [{"sha": NEW_HEAD}]
                elif changed == "base":
                    pr["base"]["sha"] = NEW_HEAD
                else:
                    branch["commit"]["sha"] = NEW_HEAD
                calls = {
                    f"{PATH}/pulls/17": iter((PULL, pr)),
                    f"{PATH}/branches/main": iter((data[f"{PATH}/branches/main"], branch)),
                }
                request.side_effect = lambda path, **_: next(calls[path]) if path in calls else data[path]
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    gate.process(REPO, REQUIRED, [], False, request)
                self.assertIn("held", output.getvalue())
                self.assertFalse(any(c.kwargs.get("method") for c in request.call_args_list))

    def test_branch_policy_intersects_repository_settings(self):
        for rule, expected in (
            ({"type": "pull_request", "parameters": {"allowed_merge_methods": ["squash"]}}, "squash"),
            ({"type": "required_linear_history"}, "squash"),
            ({"type": "pull_request", "parameters": {"allowed_merge_methods": ["rebase"]}}, None),
            ({"type": "required_status_checks", "parameters": {
                "strict_required_status_checks_policy": False,
                "required_status_checks": [{"context": "build"}]}}, None),
        ):
            with self.subTest(rule=rule):
                data, request = ready_api()
                data[f"{PATH}/rules/branches/main?per_page=100"] = [[], [rule]]
                with contextlib.redirect_stdout(io.StringIO()):
                    if expected:
                        gate.process(REPO, REQUIRED, [], False, request)
                    else:
                        with self.assertRaises(gate.Hold):
                            gate.process(REPO, REQUIRED, [], False, request)
                methods = [c.kwargs["data"]["merge_method"] for c in request.call_args_list
                           if c.kwargs.get("method") == "PUT"]
                self.assertEqual(methods, [expected] if expected else [])

    def test_manifest_changes_must_match_signed_updates_and_complete_diff(self):
        for kind in ("partial", "unrelated", "extra", "wrong_version", "only_metadata", "invalid"):
            data, request = ready_api()
            row = data[f"{PATH}/pulls/17/files?per_page=100"][0][0]
            before = {"packages": {"node_modules/ws": {"version": "8.22.1"}}}
            after = {"packages": {"node_modules/ws": {"version": "8.23.1"}}}
            if kind == "partial":
                row["deletions"] += 100
            if kind in ("unrelated", "extra"):
                for doc, value in ((before, "1.0.0"), (after, "2.0.0")):
                    doc["packages"]["node_modules/other"] = {"version": value}
                    if kind == "unrelated":
                        del doc["packages"]["node_modules/ws"]
            if kind == "wrong_version":
                after["packages"]["node_modules/ws"]["version"] = "9.0.0"
            if kind == "only_metadata":
                after = dict(before, scripts={"start": "changed"})
            if kind == "invalid":
                after = "{"
            for sha, doc in ((BASE, before), (HEAD, after)):
                data[f"{PATH}/contents/{row['filename']}?ref={sha}"] = content(doc)
            with self.subTest(kind=kind), self.assertRaises(gate.Hold):
                gate.check_pull(REPO, "main", PULL, REQUIRED, request)

    def test_same_dependency_cannot_switch_its_source_or_identity(self):
        old = {"version": "8.22.1", "resolved": "https://registry.npmjs.org/ws/-/ws-8.22.1.tgz"}
        new = {key: value.replace("8.22.1", "8.23.1") for key, value in old.items()}
        self.assertTrue(list(gate.npm_locked({"node_modules/ws": old}, {"node_modules/ws": new})))
        for change in ({"resolved": "https://other.example/ws/-/ws-8.23.1.tgz"},
                       {"resolved": old["resolved"]}, {"name": "replacement"}, {"link": True},
                       {"hasInstallScript": True}, {"resolved": None}):
            with self.subTest(change=change), self.assertRaises(gate.Hold):
                list(gate.npm_locked({"node_modules/ws": old}, {"node_modules/ws": dict(new, **change)}))

    def test_range_floor_needs_a_matching_locked_version(self):
        before = {"packages": {"": {"dependencies": {"ws": "^8.22.0"}},
                               "node_modules/ws": {"version": "8.22.1"}}}
        after = {"packages": {"": {"dependencies": {"ws": "^8.23.1"}},
                              "node_modules/ws": {"version": "8.23.1"}}}
        data, request = ready_api()
        path = f"{PATH}/contents/tools/mermaid/package-lock.json"
        data[f"{path}?ref={BASE}"] = content(before)
        data[f"{path}?ref={HEAD}"] = content(after)
        self.assertEqual(gate.check_pull(REPO, "main", PULL, REQUIRED, request), HEAD)
        for previous in ("^8.22.2", "~8.21.0", "^7.0.0", "8.22.0"):
            before["packages"][""]["dependencies"]["ws"] = previous
            data[f"{path}?ref={BASE}"] = content(before)
            with self.subTest(previous=previous), self.assertRaises(gate.Hold):
                gate.check_pull(REPO, "main", PULL, REQUIRED, request)

    def test_partial_contents_and_missing_diffs_hold(self):
        data, request = ready_api()
        row = data[f"{PATH}/pulls/17/files?per_page=100"][0][0]
        file = data[f"{PATH}/contents/{row['filename']}?ref={BASE}"]
        file["size"] += 7
        with self.assertRaisesRegex(gate.Hold, "incomplete"):
            gate.check_pull(REPO, "main", PULL, REQUIRED, request)
        row["patch"] = None
        with self.assertRaisesRegex(gate.Hold, "complete diff"):
            gate.check_pull(REPO, "main", PULL, REQUIRED, request)

    def test_direct_and_scoped_lock_updates(self):
        updates = [("@org/pkg", "2.0.1", "2.0.2")]
        for file, template in (
            ("package.json", {"devDependencies": {"@org/pkg": "^2.0.1"}}),
            ("package-lock.json", {"packages": {
                "": {"devDependencies": {"@org/pkg": "^2.0.1"}},
                "node_modules/tool/node_modules/@org/pkg": {"version": "2.0.1"},
            }}),
            ("npm-shrinkwrap.json", {"dependencies": {"tool": {"version": "1.0.0",
                "dependencies": {"@org/pkg": {"version": "2.0.1"}}}}}),
        ):
            before = json.dumps(template)
            after = before.replace("2.0.1", "2.0.2")
            request = Mock(side_effect=[content(before), content(after)])
            with self.subTest(file=file):
                gate.validate_files(REPO, BASE, [{
                    "filename": file, "status": "modified", "patch": "-old\n+new",
                    "deletions": 1, "additions": 1,
                }], updates, "dependabot/npm_and_yarn/pkg-2.0.2", request, head_sha=HEAD)

    def test_go_module_and_checksum_updates(self):
        before = "module example.com/x\n\nrequire (\n\texample.com/pkg v1.0.0 // indirect\n)\n"
        sums = "example.com/pkg v1.0.0 h1:abc\nexample.com/pkg v1.0.0/go.mod h1:def\n"
        after = before.replace("v1.0.0", "v1.1.1")
        changed = sums.replace("v1.0.0", "v1.1.1")
        files = [dict(filename=name, status="modified", patch="-a\n+b", additions=1, deletions=1)
                 for name in ("go.mod", "go.sum")]

        def validate(mod, checksum, updates):
            request = Mock(side_effect=[content(before), content(mod), content(sums), content(checksum)])
            gate.validate_files(REPO, BASE, files, updates, "dependabot/go_modules/pkg-1.1.1",
                                request, head_sha=HEAD)

        updates = [("example.com/pkg", "1.0.0", "1.1.1")]
        validate(after, changed, updates)
        for mod, checksum, ledger in (
            (after, changed, [("example.com/other", "1.0.0", "1.1.1")]),
            (after, changed.replace("pkg", "other"), updates),
            (after, changed.replace("h1:abc", "invalid"), updates),
            (after + "go 1.24\n", changed, updates),
            (after, changed, updates + [("example.com/other", "1.0.0", "1.1.1")]),
        ):
            with self.subTest(mod=mod, ledger=ledger), self.assertRaises(gate.Hold):
                validate(mod, checksum, ledger)

        files[1]["filename"] = "sub/go.sum"
        with self.assertRaises(gate.Hold):
            validate(after, changed, updates)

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
        with self.assertRaisesRegex(gate.Hold, "must be required"):
            gate.process(REPO, REQUIRED, [], False, request)
        self.assertTrue(all(not call.kwargs.get("method") for call in request.call_args_list))

    def test_failed_dispatch_leaves_a_visible_error_and_attempts_other_workflow(self):
        failed = gate.APIError("dispatch", "gh: unavailable (HTTP 503)")
        branch = {"commit": {"sha": MERGED}}
        request = Mock(side_effect=[branch, failed, branch, {"workflow_run_id": 456}])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaisesRegex(RuntimeError, "Merge succeeded.*pages.yml"):
                gate.dispatch_after_merge(REPO, "main", ["pages.yml", "ci.yml"], request, number=17, sha=MERGED)
        self.assertIn("actions/runs/456", output.getvalue())

    def test_default_branch_moving_after_merge_blocks_dispatch(self):
        data, request = ready_api()
        original = request.side_effect

        def moved(path, **kwargs):
            result = original(path, **kwargs)
            if kwargs.get("method") == "PUT":
                data[f"{PATH}/branches/main"]["commit"]["sha"] = NEW_HEAD
            return result

        request.side_effect = moved
        with contextlib.redirect_stdout(io.StringIO()) as output, self.assertRaisesRegex(RuntimeError, "moved"):
            gate.process(REPO, REQUIRED, ["pages.yml"], False, request)
        self.assertIn(f"Dependency dispatch pending #17 {MERGED} pages.yml", output.getvalue())
        self.assertFalse(any(c.kwargs.get("method") == "POST" for c in request.call_args_list))

    def test_each_dispatch_checks_the_current_branch_tip(self):
        branch = {"commit": {"sha": MERGED}}
        moved = {"commit": {"sha": NEW_HEAD}}
        request = Mock(side_effect=[branch, {"workflow_run_id": 123}, moved])
        with contextlib.redirect_stdout(io.StringIO()) as output, self.assertRaisesRegex(RuntimeError, "moved"):
            gate.dispatch_after_merge(REPO, "main", ["pages.yml", "ci.yml"], request, number=17, sha=MERGED)
        self.assertEqual([c.kwargs.get("method") for c in request.call_args_list], [None, "POST", None])
        self.assertIn(f"pending #17 {MERGED} ci.yml", output.getvalue())

    def test_duplicate_workflow_names_are_not_dispatched_twice(self):
        with patch.dict(gate.os.environ, QUEUE='["pages.yml", "pages.yml"]'):
            with self.assertRaises(ValueError):
                gate.string_list("QUEUE")

    def test_active_non_dispatchable_workflow_blocks_merge(self):
        data, request = ready_api()
        data[f"{PATH}/contents/.github/workflows/pages.yml?ref={BASE}"] = content(
            "on: [push, pull_request]\njobs:\n  workflow_dispatch:\n")
        with self.assertRaisesRegex(gate.Hold, "workflow_dispatch"):
            gate.process(REPO, REQUIRED, ["pages.yml"], False, request)
        self.assertFalse(any(c.kwargs.get("method") for c in request.call_args_list))

    def test_dispatch_trigger_does_not_match_nested_branch_names_or_mandatory_inputs(self):
        self.assertTrue(gate.supports_dispatch("on: workflow_dispatch # manual\n"))
        self.assertTrue(gate.supports_dispatch("on: [push, workflow_dispatch] # manual\n"))
        self.assertFalse(gate.supports_dispatch("on:\n  push:\n    branches:\n      - workflow_dispatch\n"))
        self.assertFalse(gate.supports_dispatch("on:\n  workflow_dispatch:\n    inputs:\n"
                                                "      date:\n        required: true\n"))
        self.assertTrue(gate.supports_dispatch("'on':\n  push:\n  'workflow_dispatch':\n    inputs:\n"
                                               "      date:\n        required: false\n"))

    def test_dispatch_trigger_with_ambiguous_or_required_inputs_needs_review(self):
        for definition in ('{inputs: {log: {description: "issue #", required: true}}}',
                           '\n    inputs:\n      log:\n        required : true',
                           '\n    inputs:\n      log:\n        "required": true'):
            with self.subTest(definition=definition):
                self.assertFalse(gate.supports_dispatch("on:\n  workflow_dispatch: " + definition + "\n"))

    def test_rerun_recovers_only_missing_dispatch_for_the_verified_merge(self):
        data, request = ready_api()
        workflows = ["pages.yml", "docs.yml"]
        data[f"{PATH}/actions/workflows/docs.yml"] = {"state": "active"}
        data[f"{PATH}/contents/.github/workflows/docs.yml?ref={BASE}"] = content(
            "on: [push, workflow_dispatch]\n")
        data[f"{PATH}/actions/workflows/docs.yml/dispatches"] = {"workflow_run_id": 92}
        endpoint = f"{PATH}/actions/workflows/pages.yml/dispatches"
        data[endpoint] = None
        with contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaisesRegex(RuntimeError, "pages.yml"):
                gate.process(REPO, REQUIRED, workflows, False, request)
        self.assertIn(MERGED, output.getvalue())
        message, = [line.split("::error::")[1] for line in output.getvalue().splitlines()
                    if line.startswith("::error::")]
        self.assertNotIn("docs.yml", message)
        data[f"{PATH}/actions/runs/64/attempts/1/jobs?per_page=100"] = [{"jobs": [{
            "conclusion": "failure", "check_run_url": f"https://api.github.com/{PATH}/check-runs/321",
        }]}]
        data[f"{PATH}/check-runs/321/annotations?per_page=100"] = [[
            {"annotation_level": "failure", "message": message},
            {"annotation_level": "warning", "message": "irrelevant text"},
        ]]
        data[f"{PATH}/pulls/17"].update(state="closed", merged=True, merge_commit_sha=MERGED,
                                       merged_by={"login": "github-actions[bot]"})
        data[f"{PATH}/pulls?state=open&base=main&per_page=100"] = [[]]
        data[f"{PATH}/branches/main"]["commit"]["sha"] = MERGED
        for name in workflows:
            for sha in (MERGED, NEW_HEAD):
                data[f"{PATH}/contents/.github/workflows/{name}?ref={sha}"] = content("on: workflow_dispatch\n")
        data[endpoint] = {"workflow_run_id": 456}
        runs = f"{PATH}/actions/workflows/pages.yml/runs?event=workflow_dispatch&branch=main&head_sha={MERGED}"
        for known in (True, False):
            request.reset_mock()
            data[runs] = {"workflow_runs": [{"id": 456}] if known else []}
            with contextlib.redirect_stdout(io.StringIO()):
                gate.process(REPO, REQUIRED, workflows, False, request, run_id=64, attempt=2)
            writes = [c.args[0] for c in request.call_args_list if c.kwargs.get("method")]
            self.assertEqual(writes, [] if known else [endpoint])
            self.assertFalse(any("/pulls?" in c.args[0] for c in request.call_args_list))
        data[f"{PATH}/actions/workflows/pages.yml"]["state"] = "disabled_manually"
        with self.assertRaisesRegex(RuntimeError, "inactive"):
            gate.process(REPO, REQUIRED, workflows, False, request, run_id=64, attempt=2)
        data[f"{PATH}/actions/workflows/pages.yml"]["state"] = "active"
        data[f"{PATH}/branches/main"]["commit"]["sha"] = NEW_HEAD
        request.reset_mock()
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "moved"):
            gate.process(REPO, REQUIRED, workflows, False, request, run_id=64, attempt=2)
        self.assertFalse(any(c.kwargs.get("method") for c in request.call_args_list))
        data[f"{PATH}/branches/main"]["commit"]["sha"] = MERGED
        data[f"{PATH}/pulls/17"]["merged_by"] = {"login": "maintainer"}
        request.reset_mock()
        with self.assertRaisesRegex(RuntimeError, "unverified"):
            gate.process(REPO, REQUIRED, workflows, False, request, run_id=64, attempt=2)
        self.assertFalse(any(c.kwargs.get("method") for c in request.call_args_list))
        with contextlib.redirect_stdout(io.StringIO()):
            gate.process(REPO, REQUIRED, workflows, True, request, run_id=64, attempt=2)
        self.assertFalse(any(c.kwargs.get("method") for c in request.call_args_list))
