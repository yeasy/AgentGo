import base64
import json
import os
import re
import subprocess
import time
from collections import Counter
from textwrap import dedent
from urllib.parse import quote, urlencode


BOT = "dependabot[bot]"
ACTIONS_APP_ID = 15368
SHA = re.compile(r"[a-f0-9]{40}")
VERSION = re.compile(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
BUMP = re.compile(r"^Bumps \[([^\]\s]+)\]\(https://[^)\s]+\) from (\S+) to (\S+)\.$", re.M)
UPDATE = re.compile(r"^Updates \x60([^\x60\s]+)\x60 from (\S+) to (\S+)$", re.M)
LEDGER = re.compile(r"^---\nupdated-dependencies:\n(.*?)^\.\.\.$", re.M | re.S)
DEPENDENCY = re.compile(r"([@A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)")
PIN = re.compile(
    r"^([ \t]*(?:-[ \t]+)?uses:[ \t]+)(['\"]?)"
    r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*)@"
    r"([a-f0-9]{40})\2(?:[ \t]+#[ \t]+(v?[0-9]+(?:\.[0-9]+){0,2}))?[ \t]*$",
)
MANIFESTS = {
    "go": {"go.mod", "go.sum"},
    "npm": {"package.json", "package-lock.json", "npm-shrinkwrap.json"},
}
CI_WORKFLOWS = {
    "build", "check-link", "ci", "codeql", "docs", "identity-guard",
    "lint", "link-check", "security", "test", "tests", "validate",
}
PRIVILEGED_WORKFLOW = re.compile(
    r"(?m)(?:^|[{,])[ \t]*[\"']?(?:contents|deployments|id-token|packages|pages|pull-requests)"
    r"[\"']?:[ \t]*[\"']?write\b"
    r"|^[ \t]*permissions:[ \t]*write-all\b"
    r"|\b(?:push[ \t]*:[ \t]*true|docker[ \t]+push|npm[ \t]+publish|gh[ \t]+release)\b"
    r"|uses:[^\n@]*/(?:deploy-pages|publish-action|action-gh-release)@"
    r"|secrets\.(?!GITHUB_TOKEN\b)[A-Za-z_]"
)


class Hold(Exception):
    """A current pull request does not meet the automatic merge policy."""


class APIError(Exception):
    def __init__(self, path, error):
        self.status = None
        status = re.search(r"\(HTTP ([0-9]{3})\)", error)
        if status:
            self.status = int(status[1])
        # Do not send API bodies, PR text, or authorization errors to workflow logs.
        super().__init__(f"GitHub API {self.status or 'error'}: {path}")


def api(path, *, method="GET", data=None, paginate=False):
    command = [
        "gh", "api", "--hostname", "github.com", "--method", method,
        "--header", "X-GitHub-Api-Version: 2026-03-10",
    ]
    if paginate:
        command.extend(["--paginate", "--slurp"])
    if data is not None:
        command.extend(["--input", "-"])
    command.append(path)
    result = subprocess.run(
        command, text=True, input=json.dumps(data) if data is not None else None,
        capture_output=True, timeout=60, check=False,
    )
    if result.returncode:
        raise APIError(path, result.stderr)
    return json.loads(result.stdout) if result.stdout.strip() else None


def records(path, *, key=None, request=api):
    pages = request(path, paginate=True)
    return [row for page in pages for row in (page[key] if key else page)]


def metadata_scalar(value):
    if value.startswith(("'", '"')):
        if len(value) < 2 or value[-1] != value[0]:
            raise Hold("unreadable dependency metadata")
        value = value[1:-1]
    return value


def version(value):
    parsed = VERSION.fullmatch(value)
    if not parsed:
        raise Hold("only complete stable semantic versions qualify")
    return tuple(int(part) for part in parsed.groups())


def signed_updates(message):
    ledgers = list(LEDGER.finditer(message))
    if len(ledgers) != 1 or "Maintainer changes" in message:
        raise Hold("one complete dependency ledger is required")
    entries = []
    for line in ledgers[0][1].splitlines():
        if line.startswith("- dependency-name: "):
            entries.append([metadata_scalar(line.removeprefix("- dependency-name: ")), None])
        elif entries and line.startswith("  dependency-version: ") and entries[-1][1] is None:
            entries[-1][1] = metadata_scalar(line.removeprefix("  dependency-version: "))
        elif not entries or not line.startswith((
            "  dependency-type: ", "  update-type: ", "  dependency-group: ",
        )):
            raise Hold("unreadable dependency ledger entry")
    facts = message[:ledgers[0].start()]
    updates = BUMP.findall(facts) + UPDATE.findall(facts)
    if not updates or Counter(tuple(entry) for entry in entries) != Counter(
        (name, new) for name, _, new in updates
    ):
        raise Hold("every dependency needs matching signed old and new versions")
    for name, old, new in updates:
        if not DEPENDENCY.fullmatch(name):
            raise Hold("unreadable dependency name")
        before, after = version(old), version(new)
        if after <= before or before[0] != after[0]:
            raise Hold("major updates and non-upgrades require review")
        if before[0] == 0 and before[1] != after[1]:
            raise Hold("0.x minor updates require review")
    return updates


def tagged_commit(repository, tag, request):
    ref = quote(tag, safe="")
    obj = request(f"repos/{repository}/git/ref/tags/{ref}")["object"]
    for _ in range(4):
        if obj.get("type") == "commit":
            return obj.get("sha")
        if obj.get("type") != "tag" or not SHA.fullmatch(obj.get("sha", "")):
            return None
        obj = request(f"repos/{repository}/git/tags/{obj['sha']}")["object"]
    return None


def verify_pin(dependency, value, pin, request):
    tag = value.removeprefix("v")
    upstream = "/".join(dependency.split("/")[:2])
    for candidate in (value, tag if value.startswith("v") else f"v{tag}"):
        try:
            if tagged_commit(upstream, candidate, request) == pin:
                return
        except APIError as error:
            if error.status != 404:
                raise
    raise Hold("the old and new action pins must match official upstream tags")


def matches_version_hint(hint, value):
    return hint is None or value.removeprefix("v").split(".")[:len(hint.split("."))] == (
        hint.removeprefix("v").split(".")
    )


def verify_workflow_patch(patch, updates, request):
    removed = [line[1:] for line in patch.splitlines() if line.startswith("-")]
    added = [line[1:] for line in patch.splitlines() if line.startswith("+")]
    if not removed or len(removed) != len(added):
        raise Hold("CI workflow changes must only replace existing pins")
    found = set()
    for old_line, new_line in zip(removed, added):
        before, after = PIN.fullmatch(old_line), PIN.fullmatch(new_line)
        if not before or not after or before.groups()[:3] != after.groups()[:3]:
            raise Hold("CI workflow changes must only replace existing pins")
        dependency = before[3]
        owner_repo = "/".join(dependency.split("/")[:2])
        candidates = [item for item in updates if item[0] == dependency]
        if not candidates:
            candidates = [item for item in updates if item[0] == owner_repo]
        if len(candidates) != 1 or before[4] == after[4]:
            raise Hold("each action pin needs an unambiguous signed dependency update")
        item = candidates[0]
        if not matches_version_hint(before[5], item[1]) or not matches_version_hint(after[5], item[2]):
            raise Hold("action version comments must match the signed versions")
        verify_pin(dependency, item[1], before[4], request)
        verify_pin(dependency, item[2], after[4], request)
        found.add(item)
    return found


def source_at(repo, path, revision, request):
    result = request(f"repos/{repo}/contents/{quote(path)}?ref={revision}")
    if result.get("encoding") == "none" and SHA.fullmatch(result.get("sha", "")):
        # The contents API omits inline data for files larger than 1 MiB.
        result = request(f"repos/{repo}/git/blobs/{result['sha']}")
    try:
        raw = base64.b64decode(result["content"].replace("\n", ""), validate=True)
        if not raw or len(raw) != result.get("size", len(raw)):
            raise Hold("incomplete file contents")
        return raw.decode()
    except (AttributeError, KeyError, ValueError) as error:
        raise Hold("unreadable file contents") from error


def changed_fields(before, after):
    if not isinstance(before, dict) or not isinstance(after, dict) or before.keys() != after.keys():
        raise Hold("added or removed dependency fields require review")
    for key, old in before.items():
        if old != after[key]:
            yield key, old, after[key]


def npm_locked(before, after, legacy=False):
    for path, old, new in changed_fields(before, after):
        if not legacy and "node_modules/" not in path:
            yield from npm_changes(old, new, False)  # Root or workspace manifest.
            continue
        name = path.rsplit("node_modules/", 1)[-1]
        if legacy:
            # v1 and v2 also store a nested graph of resolved packages.
            old, new = old.copy(), new.copy()
            yield from npm_locked(old.pop("dependencies", {}), new.pop("dependencies", {}), True)
        if old == new:
            continue
        if old.get("link") or any(key not in {"version", "resolved", "integrity"}
                                  for key, _, _ in changed_fields(old, new)):
            raise Hold("package identity, metadata or source changed")
        start, end = old["version"], new["version"]
        if "resolved" in old:
            url = old["resolved"]
            suffix = f"-{start}.tgz"
            if (not isinstance(url, str) or not url.startswith("https://") or not url.endswith(suffix)
                    or new["resolved"] != url.removesuffix(suffix) + f"-{end}.tgz"):
                raise Hold("package source must stay the same")
        yield name, start, end, None


def npm_changes(before, after, lock):
    for field, old, new in changed_fields(before, after):
        if lock and field in {"packages", "dependencies"}:
            yield from npm_locked(old, new, field == "dependencies")
        elif not lock and field in {"dependencies", "devDependencies", "peerDependencies",
                                    "optionalDependencies"}:
            for name, start, end in changed_fields(old, new):
                prefix = re.match(r"[~^]?v?", start)[0]
                if prefix != re.match(r"[~^]?v?", end)[0]:
                    raise Hold("dependency range changes require review")
                yield name, start[len(prefix):], end[len(prefix):], prefix.rstrip("v")
        else:
            raise Hold("only dependency version changes qualify")


def npm_versions(changes):
    # A declared lower bound can be older than the installed version. Only use
    # an exact lock change from this package directory to establish that fact.
    locked = {(name, old, new) for name, old, new, op in changes if op is None}
    for name, old, new, op in changes:
        if op:
            floor = version(old)
            width = 2 if op == "~" or floor[0] == 0 else 1
            if op == "^" and floor[:2] == (0, 0):
                width = 3
            candidates = (version(start) for dep, start, end in locked if dep == name and end == new)
            if any(floor <= resolved and floor[:width] == resolved[:width] for resolved in candidates):
                continue
        yield name, old, new


def go_changes(before, after):
    old, new = before.splitlines(), after.splitlines()
    if len(old) != len(new):
        raise Hold("added or removed Go requirements require review")
    block = False
    for a, b in zip(old, new):
        if a == b:
            if a.strip() in {"require (", ")"}:
                block = a.strip() == "require ("
            continue
        pattern = ("" if block else r"require\s+") + r"(\S+)\s+v(\S+)(\s*// indirect)?"
        x, y = (re.fullmatch(pattern, line.strip()) for line in (a, b))
        if not x or not y or (x[1], x[3]) != (y[1], y[3]):
            raise Hold("only Go require version changes qualify")
        yield x[1], x[2], y[2]


def validate_manifests(repo, base, head, files, updates, request):
    expected = {(name, old.removeprefix("v"), new.removeprefix("v")) for name, old, new in updates}
    found = set()
    modules = {}
    npm = {}
    for row in sorted(files, key=lambda row: row["filename"].endswith("go.sum")):
        path = row["filename"]
        before, after = (source_at(repo, path, ref, request) for ref in (base, head))
        name = path.rsplit("/", 1)[-1]
        if name == "go.sum":
            # A checksum alone cannot establish that a required version changed.
            module = modules.get(path.removesuffix("go.sum") + "go.mod", ())
            old, new = set(before.splitlines()), set(after.splitlines())
            for changes, i in ((old - new, 1), (new - old, 2)):
                allowed = {(item[0], f"v{item[i]}") for item in module}
                for line in changes:
                    fields = line.split()
                    if (len(fields) != 3 or not re.fullmatch(r"h1:[A-Za-z0-9+/]+=*", fields[2]) or
                            (fields[0], fields[1].removesuffix("/go.mod")) not in allowed):
                        raise Hold("unrelated Go checksums require review")
        elif name == "go.mod":
            modules[path] = set(go_changes(before, after))
            found.update(modules[path])
        else:
            try:
                changes = npm.setdefault(path.removesuffix(name), [])
                changes.extend(npm_changes(json.loads(before), json.loads(after), name != "package.json"))
            except (AttributeError, ValueError, TypeError, KeyError, RecursionError) as error:
                raise Hold("unreadable npm manifest or lockfile") from error
    for changes in npm.values():
        found.update(npm_versions(changes))
    if not expected or found != expected:
        raise Hold("manifest versions must match every signed dependency update")


def validate_files(repo, base_sha, files, updates, head_branch, request, *, head_sha=None):
    if not files or any(row.get("status") != "modified" for row in files):
        raise Hold("files can only be modified")
    names = [row["filename"] for row in files]
    for row in files:
        patch = (row.get("patch") or "").splitlines()
        if not patch or sum(line.startswith("+") for line in patch) != row.get("additions") or (
            sum(line.startswith("-") for line in patch) != row.get("deletions")
        ):
            raise Hold("the complete diff must be available")
    ecosystem = {
        "go_modules": "go",
        "npm_and_yarn": "npm",
        "github_actions": "actions",
    }.get(head_branch.split("/")[1])
    if ecosystem in MANIFESTS:
        allowed = MANIFESTS[ecosystem]
        if not all(name.rsplit("/", 1)[-1] in allowed for name in names):
            raise Hold("only supported manifests and lockfiles qualify")
        if not head_sha or not SHA.fullmatch(head_sha):
            raise Hold("both revisions are required to verify dependency versions")
        return validate_manifests(repo, base_sha, head_sha, files, updates, request)
    if ecosystem != "actions":
        raise Hold("unsupported dependency ecosystem")

    found = set()
    for row in files:
        name = row["filename"]
        match = re.fullmatch(r"\.github/workflows/([A-Za-z0-9_-]+)\.ya?ml", name)
        if not match or match[1] not in CI_WORKFLOWS:
            raise Hold("production, release, and unclassified workflow changes require review")
        source = source_at(repo, name, base_sha, request)
        if PRIVILEGED_WORKFLOW.search(source):
            raise Hold("workflow with writes, publishing, or scoped secrets requires review")
        found.update(verify_workflow_patch(row["patch"], updates, request))
    if found != set(updates):
        raise Hold("every workflow dependency must match a changed pin")


def settled_pull(path, request):
    pr = request(path)
    # GitHub computes mergeability asynchronously after a base branch update.
    for delay in (2, 4):
        if pr.get("state") != "open" or (
            pr.get("mergeable") is not None and pr.get("mergeable_state") != "unknown"
        ):
            break
        time.sleep(delay)
        pr = request(path)
    return pr


def pull_identity(pr, repo, branch):
    head = pr["head"]
    if (
        pr.get("state") != "open" or pr.get("draft") or
        pr.get("user", {}).get("login") != BOT or
        pr["base"].get("ref") != branch or
        (head.get("repo") or {}).get("full_name") != repo or
        not re.match(r"^dependabot/[^/]+/", head.get("ref", "")) or
        not SHA.fullmatch(head.get("sha", ""))
    ):
        raise Hold("only open, same-repository Dependabot pull requests to the default branch qualify")
    if pr.get("requested_reviewers") or pr.get("requested_teams"):
        raise Hold("a requested reviewer or team needs to review")
    if pr.get("mergeable") is not True or pr.get("mergeable_state") != "clean":
        raise Hold("GitHub has not reported a clean, mergeable pull request")
    return head["sha"]


def check_pull(repo, branch, pr, required, request):
    head = pull_identity(pr, repo, branch)
    path = f"repos/{repo}/pulls/{pr['number']}"
    commits = records(f"{path}/commits?per_page=100", request=request)
    if len(commits) != 1:
        raise Hold("only a single signed, unmodified Dependabot commit qualifies")
    commit = commits[0]
    if (
        commit.get("sha") != head or
        (commit.get("author") or {}).get("login") != BOT or
        (commit.get("committer") or {}).get("login") != "web-flow" or
        commit["commit"].get("verification", {}).get("verified") is not True
    ):
        raise Hold("the current head must be a verified GitHub-signed Dependabot commit")
    base = pr["base"]["sha"]
    if not SHA.fullmatch(base) or [p.get("sha") for p in commit.get("parents", [])] != [base]:
        raise Hold("the signed commit must build directly on the current base")
    updates = signed_updates(commit["commit"]["message"])
    if repo.lower() == "yeasy/mdpress":
        browser = {f"github.com/chromedp/{name}" for name in ("chromedp", "cdproto")}
        names = {name for name, _, _ in updates}
        if names & browser and not browser <= names:
            raise Hold("mdPress browser dependencies must be tested together in one PR")

    files = records(f"{path}/files?per_page=100", request=request)
    if len(files) != pr.get("changed_files"):
        raise Hold("the complete list of changed files must be available")
    validate_files(repo, base, files, updates, pr["head"]["ref"], request, head_sha=head)
    checks = records(
        f"repos/{repo}/commits/{head}/check-runs?filter=latest&app_id={ACTIONS_APP_ID}&per_page=100",
        key="check_runs", request=request,
    )
    for name in required:
        named = [row for row in checks if row["name"] == name]
        if not named or any(
            row.get("head_sha") != head or row.get("app", {}).get("id") != ACTIONS_APP_ID or
            row.get("status") != "completed" or row.get("conclusion") != "success"
            for row in named
        ):
            raise Hold(f"current-head check is not successful: {name}")
    return head


def supports_dispatch(source):
    # Inspect the trigger block only. A job or comment can have the same name.
    trigger = re.search(r"""(?ms)^['"]?on['"]?[ \t]*:(.*?)(?=^[^ \t#\r\n]|\Z)""", source)
    if not trigger:
        return False
    # Drop whole comment lines only. A '#' inside a quoted description must
    # not hide a required input that follows it on the same line.
    events = dedent(re.sub(r"(?m)^[ \t]*#.*$", "", trigger[1])).replace('"', "").replace("'", "").strip()
    listed = re.fullmatch(r"\[([^\]]+)\](?:[ \t]+#.*)?", events)
    if listed:
        return "workflow_dispatch" in (name.strip() for name in listed[1].split(","))
    if re.search(r"(?m)^(?:- +)?workflow_dispatch(?:[ \t]+#.*)?$", events):
        return True
    dispatch = re.search(r"(?ms)^workflow_dispatch[ \t]*:(.*?)(?=^\S|\Z)", events)
    if not dispatch:
        return False
    body = dispatch[1].strip()
    if not body or body == "{}":
        return True
    # Unsupported flow mappings, aliases and non-literal flags need review.
    return not re.search(r"[{}&*]|\brequired\s*:(?![ \t]*false\b)", body, re.I)


def dispatch_after_merge(repo, branch, workflows, request, *, number, sha):
    failures = {}
    for filename in workflows:
        try:
            # GitHub accepts a branch or tag here, not a commit SHA.
            if request(f"repos/{repo}/branches/{quote(branch, safe='')}")["commit"]["sha"] != sha:
                failures[filename] = "default branch moved"
                continue
            receipt = request(
                f"repos/{repo}/actions/workflows/{filename}/dispatches",
                method="POST", data={"ref": branch},
            )
        except (APIError, subprocess.TimeoutExpired, json.JSONDecodeError, KeyError, TypeError) as error:
            failures[filename] = type(error).__name__
            continue
        if not isinstance(receipt, dict) or type(receipt.get("workflow_run_id")) is not int:
            failures[filename] = "no run ID returned"
            continue
        print(f"Dispatched {filename}: https://github.com/{repo}/actions/runs/{receipt['workflow_run_id']}")
    if failures:
        print(f"::error::Dependency dispatch pending #{number} {sha} {','.join(failures)}", flush=True)
        raise RuntimeError(
            f"Merge succeeded but dispatch is unconfirmed for {failures}. "
            "Re-run this job to check the run history and retry only missing dispatches."
        )


def pending_dispatches(repo, run_id, attempt, request):
    """Find unconfirmed dispatches from previous attempts of this run."""
    pending = {}
    for previous in range(1, attempt):
        jobs = records(f"repos/{repo}/actions/runs/{run_id}/attempts/{previous}/jobs?per_page=100",
                       key="jobs", request=request)
        for job in jobs:
            if job["conclusion"] != "failure":
                continue
            check = int(job["check_run_url"].rsplit("/", 1)[-1])
            notes = records(f"repos/{repo}/check-runs/{check}/annotations?per_page=100", request=request)
            for note in notes:
                match = re.fullmatch(r"Dependency dispatch pending #(\d+) ([a-f0-9]{40}) ([\w.,-]+)",
                                     note["message"].strip())
                if match and note["annotation_level"] == "failure":
                    pending.setdefault((match[1], match[2]), set()).update(match[3].split(","))

    return pending


def recover_dispatches(repo, branch, workflows, pending, request):
    for (number, sha), names in pending.items():
        # An annotation identifies a candidate. Validate against the configured
        # workflows and the confirmed same-repository bot merge before retrying.
        pr = request(f"repos/{repo}/pulls/{number}")
        if (not names <= set(workflows) or not pr.get("merged") or pr["merge_commit_sha"] != sha or
                pr["base"]["ref"] != branch or pr["user"]["login"] != BOT or
                (pr["head"].get("repo") or {}).get("full_name") != repo or
                (pr.get("merged_by") or {}).get("login") != "github-actions[bot]"):
            raise RuntimeError(f"Review unverified dispatches for #{number} at {sha}")
        query = urlencode({"event": "workflow_dispatch", "branch": branch, "head_sha": sha})
        missing = []
        for name in sorted(names):
            runs = request(f"repos/{repo}/actions/workflows/{name}/runs?{query}")["workflow_runs"]
            if runs:
                print(f"Already dispatched {name} at {sha}: run {runs[0]['id']}")
            else:
                missing.append(name)
        if missing:
            dispatch_after_merge(repo, branch, missing, request, number=number, sha=sha)


def merge_policy(settings, branch_payload, rules, required):
    if settings.get("allow_auto_merge") is not True:
        raise Hold("the repository auto-merge setting is disabled")
    if branch_payload.get("protected") is not True:
        raise Hold("the default branch needs protection and required checks")
    policy = branch_payload.get("protection") or {}
    protection = policy.get("required_status_checks") or {}
    strict = protection.get("strict")
    contexts = set(protection.get("contexts", []))
    contexts.update(item["context"] for item in protection.get("checks", []))
    methods = (("merge", "allow_merge_commit"), ("squash", "allow_squash_merge"),
               ("rebase", "allow_rebase_merge"))
    allowed = {method for method, setting in methods if settings.get(setting)}
    linear = policy.get("required_linear_history", {})
    if linear is True or (isinstance(linear, dict) and linear.get("enabled")):
        allowed.discard("merge")
    for rule in rules:
        kind = rule["type"]
        options = rule.get("parameters") or {}
        if kind == "required_status_checks":
            contexts.update(check["context"] for check in options["required_status_checks"])
            strict = strict or options.get("strict_required_status_checks_policy", False)
        elif kind == "pull_request" and "allowed_merge_methods" in options:
            allowed.intersection_update(options["allowed_merge_methods"])
        elif kind == "required_linear_history":
            allowed.discard("merge")
        elif kind == "merge_queue":
            raise Hold("this branch requires the merge queue")
    if not set(required) <= contexts:
        raise Hold("the configured checks must be required on the default branch")
    # The branch summary for classic protection omits strict. Always verify the
    # signed parent and live branch tip without requesting administration access.
    if strict is False:
        raise Hold("require the branch to be up to date before merging")
    merge_method = next((method for method, _ in methods if method in allowed), None)
    if merge_method is None:
        raise Hold("no merge method is allowed by both the repository and the branch")
    return merge_method


def process(repo, required, workflows, dry_run, request=api, *, run_id=None, attempt=1):
    settings = request(f"repos/{repo}")
    branch = settings["default_branch"]
    ref = quote(branch, safe="")
    branch_path = f"repos/{repo}/branches/{ref}"
    branch_payload = request(branch_path)
    rules = records(f"repos/{repo}/rules/branches/{ref}?per_page=100", request=request)
    pending = {}
    if workflows and not dry_run and attempt > 1:
        pending = pending_dispatches(repo, run_id, attempt, request)
    try:
        merge_method = merge_policy(settings, branch_payload, rules, required)
        for filename in workflows:
            workflow = request(f"repos/{repo}/actions/workflows/{filename}")
            if workflow.get("state") != "active":
                raise Hold(f"the configured post-merge workflow is inactive: {filename}")
            source = source_at(repo, f".github/workflows/{filename}", branch_payload["commit"]["sha"], request)
            if not supports_dispatch(source):
                raise Hold(f"{filename} must enable workflow_dispatch before merging")
    except Hold as hold:
        if pending:
            raise RuntimeError(f"Unresolved post-merge dispatches: {hold}") from hold
        raise
    if pending:
        recover_dispatches(repo, branch, workflows, pending, request)
        return
    query = urlencode({"state": "open", "base": branch, "per_page": 100})
    pulls = records(f"repos/{repo}/pulls?{query}", request=request)
    for listed in pulls:
        if listed.get("user", {}).get("login") != BOT:
            continue
        number = listed["number"]
        path = f"repos/{repo}/pulls/{number}"
        try:
            pr = settled_pull(path, request)
            head = check_pull(repo, branch, pr, required, request)
            fresh = settled_pull(path, request)
            if pull_identity(fresh, repo, branch) != head:
                raise Hold("head changed after checks were verified")
            base = pr["base"]["sha"]
            if (branch_payload["commit"]["sha"] != base or fresh["base"]["sha"] != base or
                    request(branch_path)["commit"]["sha"] != base):
                raise Hold("base changed after checks were verified")
            if dry_run:
                print(f"#{number} eligible at {head} via {merge_method}")
                continue
            try:
                response = request(
                    f"{path}/merge", method="PUT", data={"sha": head, "merge_method": merge_method},
                )
            except APIError as error:
                if error.status not in (405, 409, 422):
                    raise
                raise Hold("GitHub rejected the guarded merge; recheck the PR") from error
            if not response or response.get("merged") is not True:
                raise Hold("GitHub did not confirm the merge")
            sha = response.get("sha", "")
            if not SHA.fullmatch(sha):
                raise RuntimeError(f"#{number} was merged without a confirmed merge SHA. Verify dispatches.")
            print(f"#{number} merged at {sha}", flush=True)
            dispatch_after_merge(repo, branch, workflows, request, number=number, sha=sha)
        except Hold as hold:
            print(f"#{number} held: {hold}")


def string_list(name, *, required=False, pattern=None):
    values = json.loads(os.environ[name])
    if (
        not isinstance(values, list) or (required and not values) or
        any(not isinstance(value, str) or not value.strip() or
            (pattern is not None and not pattern.fullmatch(value)) for value in values) or
        len(values) != len(set(values))
    ):
        raise ValueError(f"Invalid input: {name}")
    return values


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Invalid workflow repository")
    required = string_list("REQUIRED_CHECKS", required=True, pattern=re.compile(r"[^\x00-\x1f\x7f]+"))
    workflows = string_list("POST_MERGE_WORKFLOWS", pattern=re.compile(r"[A-Za-z0-9_-]+\.ya?ml"))
    mode = os.environ["DRY_RUN"]
    if mode not in ("true", "false"):
        raise ValueError("dry-run must be true or false")
    if not os.environ.get("GH_TOKEN"):
        raise ValueError("GH_TOKEN is required")
    try:
        process(repo, required, workflows, mode == "true",
                run_id=os.environ.get("GITHUB_RUN_ID"), attempt=int(os.getenv("GITHUB_RUN_ATTEMPT", "1")))
    except Hold as hold:
        print(f"Held: {hold}")


if __name__ == "__main__":
    main()
