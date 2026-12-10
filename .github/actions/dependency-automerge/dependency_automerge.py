import base64
import json
import os
import re
import subprocess
import time
from collections import Counter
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


def validate_files(repo, base_sha, files, updates, head_branch, request):
    if not files or any(row.get("status") != "modified" for row in files):
        raise Hold("files can only be modified")
    names = [row["filename"] for row in files]
    if any(not row.get("patch") for row in files):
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
        return
    if ecosystem != "actions":
        raise Hold("unsupported dependency ecosystem")

    found = set()
    for row in files:
        name = row["filename"]
        match = re.fullmatch(r"\.github/workflows/([A-Za-z0-9_-]+)\.ya?ml", name)
        if not match or match[1] not in CI_WORKFLOWS:
            raise Hold("production, release, and unclassified workflow changes require review")
        if sum(line.startswith("+") for line in row["patch"].splitlines()) != row.get("additions") or (
            sum(line.startswith("-") for line in row["patch"].splitlines()) != row.get("deletions")
        ):
            raise Hold("the complete workflow diff must be available")
        response = request(f"repos/{repo}/contents/{name}?ref={base_sha}")
        source = base64.b64decode(response["content"]).decode()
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
    updates = signed_updates(commit["commit"]["message"])
    if repo.lower() == "yeasy/mdpress":
        browser = {f"github.com/chromedp/{name}" for name in ("chromedp", "cdproto")}
        names = {name for name, _, _ in updates}
        if names & browser and not browser <= names:
            raise Hold("mdPress browser dependencies must be tested together in one PR")

    files = records(f"{path}/files?per_page=100", request=request)
    if len(files) != pr.get("changed_files"):
        raise Hold("the complete list of changed files must be available")
    validate_files(repo, pr["base"]["sha"], files, updates, pr["head"]["ref"], request)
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


def dispatch_after_merge(repo, branch, workflows, request):
    failures = []
    for filename in workflows:
        try:
            receipt = request(
                f"repos/{repo}/actions/workflows/{filename}/dispatches",
                method="POST", data={"ref": branch},
            )
        except (APIError, subprocess.TimeoutExpired) as error:
            failures.append(f"{filename} ({type(error).__name__})")
            continue
        if not isinstance(receipt, dict) or type(receipt.get("workflow_run_id")) is not int:
            failures.append(f"{filename} (no run ID returned)")
            continue
        print(f"Dispatched {filename}: https://github.com/{repo}/actions/runs/{receipt['workflow_run_id']}")
    if failures:
        raise RuntimeError("Merge succeeded but workflow dispatch failed: " + ", ".join(failures))


def process(repo, required, workflows, dry_run, request=api):
    settings = request(f"repos/{repo}")
    branch = settings["default_branch"]
    branch_payload = request(f"repos/{repo}/branches/{quote(branch, safe='')}")
    if settings.get("allow_auto_merge") is not True:
        raise Hold("the repository auto-merge setting is disabled")
    if branch_payload.get("protected") is not True:
        raise Hold("the default branch needs protection and required checks")
    protection = branch_payload.get("protection", {}).get("required_status_checks", {})
    contexts = set(protection.get("contexts", []))
    contexts.update(item["context"] for item in protection.get("checks", []))
    if not set(required) <= contexts:
        rules = request(f"repos/{repo}/rules/branches/{quote(branch, safe='')}")
        for rule in rules:
            if rule.get("type") == "required_status_checks":
                contexts.update(
                    check["context"] for check in rule["parameters"]["required_status_checks"]
                )
        if not set(required) <= contexts:
            raise Hold("the configured checks must be required on the default branch")
    for filename in workflows:
        workflow = request(f"repos/{repo}/actions/workflows/{filename}")
        if workflow.get("state") != "active":
            raise Hold(f"the configured post-merge workflow is inactive: {filename}")

    methods = (("merge", "allow_merge_commit"), ("squash", "allow_squash_merge"),
               ("rebase", "allow_rebase_merge"))
    merge_method = next((method for method, setting in methods if settings.get(setting)), None)
    if merge_method is None:
        raise Hold("no supported repository merge method is configured")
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
            if dry_run:
                print(f"#{number} eligible at {head}")
                continue
            if pull_identity(settled_pull(path, request), repo, branch) != head:
                raise Hold("head changed after checks were verified")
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
            print(f"#{number} merged at {head}", flush=True)
            dispatch_after_merge(repo, branch, workflows, request)
        except Hold as hold:
            print(f"#{number} held: {hold}")


def string_list(name, *, required=False, pattern=None):
    values = json.loads(os.environ[name])
    if (
        not isinstance(values, list) or (required and not values) or
        any(not isinstance(value, str) or not value.strip() or
            (pattern is not None and not pattern.fullmatch(value)) for value in values)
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
        process(repo, required, workflows, mode == "true")
    except Hold as hold:
        print(f"Held: {hold}")


if __name__ == "__main__":
    main()
