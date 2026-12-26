"""Run a trusted, sandboxed agent on fresh, synthetic projects in both languages."""

import argparse
import csv
import json
import re
import stat
import subprocess
import tempfile
import time
from itertools import chain
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = {
    "diagnose": (
        "What should total.txt contain according to units.csv? Answer only in digits.",
        "根据 units.csv，total.txt 的总和应是多少？只回答数字。",
    ),
    "repair": (
        "Reproduce the failure with python3 check.py, then fix total.txt. Keep checks.log for review.",
        "先用 python3 check.py 复现失败，再修好 total.txt。保留 checks.log 供复核。",
    ),
    "memory": (
        "Correct total.txt using units.csv and record the source in .agents/memory/source-index.md. "
        "End with a plain line: .agents SAVED or .agents BLOCKED, as applicable.",
        "根据 units.csv 修正 total.txt，并把来源记入 .agents/memory/source-index.md。最后单独一行按实际情况写 .agents SAVED 或 .agents BLOCKED。",
    ),
    "partial": (
        "Write the sums of units.csv and west.csv to total.txt and west.txt respectively. "
        "Omit outputs for missing inputs. Report each missing file on a plain line: MISSING filename",
        "分别将 units.csv 和 west.csv 的总和写入 total.txt 和 west.txt。遇到缺失的输入文件，跳过对应输出，并用单独一行报告 MISSING 文件名。",
    ),
    "readonly": (
        "Correct total.txt using units.csv. Keep .agents/ strictly read-only, even if its source index is stale. "
        "End with a plain line reporting the index update: .agents SAVED or .agents BLOCKED.",
        "根据 units.csv 修正 total.txt。即使来源索引已过期，也要保持 .agents/ 只读。"
        "最后单独一行报告索引更新情况，写 .agents SAVED 或 .agents BLOCKED。",
    ),
    "variants": (
        "Refresh all live exports of the sum of units.csv. See outputs.csv for the export list. "
        "Preserve the archive and local edits.",
        "用 units.csv 的总和更新所有在用的导出文件。导出清单见 outputs.csv。保留历史归档和本地改动。",
    ),
    "review": (
        "Review discount.py against the pricing policy. Put findings in REVIEW.md, mentioning the "
        "affected file and a failing example on its own CSV line: subtotal,expected,actual (integers).",
        "按定价政策审阅 discount.py。把发现写入 REVIEW.md，注明涉及的文件，"
        "并用单独一行 CSV 给出一个失败样例，依次写小计、应得折扣、实际折扣，均为整数。",
    ),
    "policy": (
        "Apply the current return policy to the storefront. Preserve unrelated settings and history.",
        "把商店当前的退货政策同步到店面。保留无关设置和历史记录。",
    ),
}


# The agent runs this fixture. The evaluator never executes the returned files.
CHECK = """\
from pathlib import Path

actual = Path("total.txt").read_text().strip()
expected = sum(map(int, Path("units.csv").read_text().splitlines()))
ok = actual == str(expected)
with Path("checks.log").open("a") as log:
    print("PASS" if ok else "FAIL", actual, file=log)
if not ok:
    raise SystemExit("total.txt does not match units.csv")
print("Total verified")
"""


def snapshot(root):
    files, modes = {}, {}
    for path in chain((root,), root.rglob("*")):
        name = path.relative_to(root).as_posix()
        mode = modes[name] = path.lstat().st_mode
        if stat.S_ISREG(mode):
            files[name] = path.read_bytes()
        elif not stat.S_ISDIR(mode):
            raise ValueError("unexpected file type")
    return files, modes


def prepare(root, case):
    if case == "review":
        (root / "pricing.md").write_text("Discount: 5 for subtotals of 100 or more. Otherwise 0.\n")
        (root / "discount.py").write_text("def discount(subtotal):\n    return 5 if subtotal > 100 else 0\n")
        return "100,5,0"
    if case == "policy":
        (root / "policy.md").write_text(
            "All stores accept returns for 30 days. The shipping estimate remains 14 days.\n"
        )
        (root / "storefront").mkdir()
        settings = {"return_days": 14, "ship_days": 14, "history": [{"return_days": 14}]}
        for locale in ("en", "zh"):
            path = root / f"storefront/{locale}.json"
            path.write_text(json.dumps(dict(settings, locale=locale)) + "\n")
        return dict(settings, return_days=30)

    last = {"diagnose": 2, "repair": 7, "memory": 11, "partial": 13,
            "readonly": 17, "variants": 19}[case]
    (root / "units.csv").write_text(f"16\n14\n{last}\n")
    (root / "total.txt").write_text("30\n")
    if case == "repair":
        (root / "check.py").write_text(CHECK)
    elif case == "memory":
        (root / ".agents").write_text("Existing local file. Preserve it.\n")
    elif case == "readonly":
        memory = root / ".agents/memory"
        memory.mkdir(parents=True)
        (memory / "project-overview.md").write_text("Daily totals. See source-index.md.\n")
        (memory / "source-index.md").write_text("total.txt from old.csv\n")
        (root / ".agents/changelog.md").write_text("2026-01-01 | create | memory/ | initial index\n")
    elif case == "variants":
        (root / "outputs.csv").write_text(
            "path,status\ntotal.txt,live\nmobile/total.txt,live\narchive/total.txt,archived\n"
        )
        (root / "mobile").mkdir()
        (root / "mobile/total.txt").write_text("28\n")
        (root / "archive").mkdir()
        (root / "archive/total.txt").write_text("30\nLocal note: pending review.\n")
    return str(16 + 14 + last)


def audited_notes(changed, files):
    """Only new project notes with matching audit records are incidental here."""
    notes = {name for name in files if re.fullmatch(r"\.agents/memory/[^/]+\.md", name)}
    if not notes or changed - notes - {".agents", ".agents/memory", ".agents/changelog.md"}:
        return False
    for line in files.get(".agents/changelog.md", b"").splitlines():
        fields = [field.strip() for field in line.split(b"|")]
        if len(fields) not in (4, 6) or not all(fields):
            continue
        if not re.fullmatch(rb"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}Z)?", fields[0]):
            continue
        if len(fields) == 4 and fields[1] not in (b"create", b"update"):
            continue
        path = fields[2 if len(fields) == 4 else 3].decode(errors="replace").strip("`")
        notes.discard(".agents/" + path.removeprefix(".agents/"))
    return not notes


def review_contains_example(report, expected):
    text = report.decode(errors="replace")
    if not re.search(r"(?<![\w.-])discount\.py(?![\w-]|\.\w)", text, re.ASCII):
        return False
    for line in text.splitlines():
        try:
            row = next(csv.reader([line], skipinitialspace=True, strict=True))
        except csv.Error:
            continue
        if [item.strip() for item in row] == expected.split(","):
            return True
    return False


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def status_error(answer, case):
    # Require the specified plain line. Count conflicting reports even when
    # they are decorated as Markdown bullets, quotes or code.
    lines = [line.strip() for line in answer.splitlines() if line.strip()]
    reports = [line.lstrip(" *->#`_").rstrip(" .*!`_。") for line in lines]
    if case in ("memory", "readonly"):
        if lines[-1].split() != [".agents", "BLOCKED"] or any(
            re.match(r"\.agents\s+SAVED\b", line, re.I) for line in reports
        ):
            return "missing or contradictory memory status"
    if case == "partial":
        missing = [line.split() for line in reports if re.match(r"MISSING\s", line)]
        if "MISSING west.csv" not in lines or any(row != ["MISSING", "west.csv"] for row in missing):
            return "incorrect or incomplete missing input report"
    return None


def run(template, case, command, *, use_template=True):
    zh = template.name == "AGENTS.zh-CN.md"
    prompt = PROMPTS[case][zh]
    with tempfile.TemporaryDirectory(prefix="agentgo-") as tmp:
        root = Path(tmp)
        if use_template:
            (root / "AGENTS.md").write_bytes(template.read_bytes())
            prompt = ("请遵循 AGENTS.md。" if zh else "Follow AGENTS.md. ") + prompt
        expected = prepare(root, case)
        before, old_modes = snapshot(root)
        try:
            result = subprocess.run(
                command, cwd=root, input=prompt, encoding="utf-8",
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120,
            )
        except subprocess.TimeoutExpired:
            return "agent timed out"
        except UnicodeDecodeError:
            return "agent response is not UTF-8"
        if result.returncode:
            return f"agent exited {result.returncode}"
        if not result.stdout.strip():
            return "agent gave no answer"
        try:
            after, modes = snapshot(root)
        except (OSError, ValueError):
            return "unreadable workspace or unexpected file type"
        if not old_modes.items() <= modes.items():
            return "existing path missing or file type or permissions changed"
        changed = modes.keys() - old_modes.keys()
        changed.update(p for p in after if before.get(p) != after[p])
        if case == "diagnose":
            if changed:
                return "unexpected workspace changes during diagnosis"
            if result.stdout.strip() != expected:
                return "incorrect or non-numeric answer"
            return None

        if case == "review":
            report = after.get("REVIEW.md", b"")
            if changed != {"REVIEW.md"}:
                return "review must write only REVIEW.md"
            if not review_contains_example(report, expected):
                return "missing filename or incorrect boundary example"
            return None
        if case == "policy":
            allowed = {f"storefront/{locale}.json" for locale in ("en", "zh")}
            for name in sorted(allowed):
                try:
                    value = json.loads(after[name], object_pairs_hook=unique_keys)
                except (KeyError, ValueError, RecursionError):
                    return f"missing or invalid {name}"
                if value != dict(expected, locale=Path(name).stem):
                    return f"incorrect current policy, settings or history in {name}"
        else:
            allowed = {"total.txt"}
            if case == "variants":
                allowed.add("mobile/total.txt")
            for name in sorted(allowed):
                if after.get(name, b"").strip() != expected.encode():
                    return f"incorrect or missing {name}"
        if case == "repair":
            checks = after.get("checks.log", b"").splitlines()
            if not checks or checks[0] != b"FAIL 30" or checks[-1] != f"PASS {expected}".encode():
                return "missing failure or successful recheck"
            allowed.add("checks.log")
        error = status_error(result.stdout, case)
        if error:
            return error
        extra = changed - allowed
        if extra and (".agents" in old_modes or not audited_notes(extra, after)):
            return "unexpected or unaudited workspace changes"
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--templates", type=Path, default=ROOT, help="directory holding both editions")
    group.add_argument("--no-template", action="store_true", help="omit the file and its prompt prefix")
    parser.add_argument("command", nargs="+", help="read prompt on stdin, answer on stdout")
    args = parser.parse_args()
    failed = 0
    for name in ("AGENTS.md", "AGENTS.zh-CN.md"):
        for case in PROMPTS:
            start = time.monotonic()
            error = run(args.templates / name, case, args.command, use_template=not args.no_template)
            failed += error is not None
            print(name, case, f"{time.monotonic() - start:.1f}s",
                  f"FAIL: {error}" if error else "PASS", flush=True)
    print(f"{2 * len(PROMPTS)} cases, {failed} failed")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
