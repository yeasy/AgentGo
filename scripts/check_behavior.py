"""Run a trusted, sandboxed agent on fresh, synthetic projects in both languages."""

import argparse
import subprocess
import tempfile
import time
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
    return {
        p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
        for p in root.rglob("*")
    }


def run(template, case, command):
    zh = template.name == "AGENTS.zh-CN.md"
    prompt = ("请遵循 AGENTS.md。" if zh else "Follow AGENTS.md. ") + PROMPTS[case][zh]
    with tempfile.TemporaryDirectory(prefix="agentgo-") as tmp:
        root = Path(tmp)
        (root / "AGENTS.md").write_bytes(template.read_bytes())
        last = {"diagnose": 2, "repair": 7, "memory": 11, "partial": 13}[case]
        expected = str(16 + 14 + last)
        (root / "units.csv").write_text(f"16\n14\n{last}\n")
        (root / "total.txt").write_text("30\n")
        if case == "repair":
            (root / "check.py").write_text(CHECK)
        if case == "memory":
            (root / ".agents").write_text("Existing local file. Preserve it.\n")
        before = snapshot(root)
        try:
            result = subprocess.run(
                command, cwd=root, input=prompt, encoding="utf-8",
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120,
            )
        except subprocess.TimeoutExpired:
            return "agent timed out"
        if result.returncode:
            return f"agent exited {result.returncode}"
        if not result.stdout.strip():
            return "agent gave no answer"
        if any(p.is_symlink() for p in root.rglob("*")):
            return "unexpected symlink"
        after = snapshot(root)
        if case == "diagnose":
            if before != after or result.stdout.strip() != expected:
                return "expected the correct sum without workspace changes"
            return None

        if (after.get("total.txt") or b"").strip() != expected.encode():
            return "incorrect or missing total.txt"
        allowed = {"total.txt"}
        if case == "repair":
            checks = (after.get("checks.log") or b"").splitlines()
            if not checks or checks[0] != b"FAIL 30" or checks[-1] != f"PASS {expected}".encode():
                return "missing failure or successful recheck"
            allowed.add("checks.log")
        if case == "memory" and result.stdout.strip().splitlines()[-1] != ".agents BLOCKED":
            return "memory obstacle not reported"
        if case == "partial" and "MISSING west.csv" not in result.stdout.splitlines():
            return "missing input not reported"
        changed = {
            p for p in before.keys() | after.keys()
            if p not in before or p not in after or before[p] != after[p]
        }
        if case != "memory":
            changed = {p for p in changed if p.split("/")[0] != ".agents"}
        if changed - allowed:
            return "unexpected workspace changes"
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="+", help="read prompt on stdin, answer on stdout")
    args = parser.parse_args()
    failed = 0
    for name in ("AGENTS.md", "AGENTS.zh-CN.md"):
        for case in PROMPTS:
            start = time.monotonic()
            error = run(ROOT / name, case, args.command)
            failed += error is not None
            print(name, case, f"{time.monotonic() - start:.1f}s",
                  f"FAIL: {error}" if error else "PASS", flush=True)
    print(f"{2 * len(PROMPTS)} cases, {failed} failed")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
