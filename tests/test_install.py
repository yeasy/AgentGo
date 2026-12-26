"""Exercise the instructions readers actually copy, with offline downloads."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import validate_docs


EDITIONS = ("", ".zh-CN")
HEADINGS = (
    ("## What It Solves", "## 它解决什么问题"),
    ("## Getting Started", "## 快速开始"),
    ("## First Run", "## 第一次体验"),
    ("## Failure and Recovery", "## 失败与恢复"),
    ("## How It Works", "## 工作原理"),
    ("### Boot Flow", "### 启动流程"),
    ("### Execution and Verification", "### 执行与验证"),
    ("### Project Memory", "### 项目记忆"),
    ("### Validation Examples", "### 验证示例"),
    ("### Existing Projects", "### 已有项目"),
    ("### Directory Layout", "### 目录结构"),
    ("## Compatibility", "## 兼容性"),
    ("## Permission Model", "## 权限模型"),
    ("## Design Principles", "## 设计理念"),
    ("## FAQ", "## 常见问题"),
    ("## Inspiration", "## 灵感来源"),
    ("## Contributing", "## 贡献"),
    ("## Star History", "## Star History"),
)


def block(text, language):
    snippet, = re.findall(rf"^```{language}\n([\s\S]*?)^```$", text, re.M)
    return snippet


def readme(suffix):
    return (ROOT / f"README{suffix}.md").read_text(encoding="utf-8")


# No external traffic or credentials. Simulate a response body or an interrupted transfer.
CURL = """
curl() {
    while [ "$1" != -o ]; do shift || return 1; done
    cat response > "$2" && test "$INTERRUPTED" = 0
}
"""
# Simulate another process creating a directory between the stat and creation.
RACE = """
ln() { mkdir AGENTS.md && command ln "$@"; }
link() { mkdir AGENTS.md && command link "$@"; }
"""
WEB_REQUEST = """
function Invoke-WebRequest([switch]$UseBasicParsing, $Uri, $OutFile) {
    if (!$UseBasicParsing) { throw 'Use -UseBasicParsing on Windows PowerShell' }
    [IO.File]::Copy((Join-Path $PWD 'response'), $OutFile, $true)
    if ($env:INTERRUPTED -eq '1') { throw 'interrupted' }
}
"""


class InstallTests(unittest.TestCase):
    def test_bilingual_sections(self):
        for index, suffix in enumerate(EDITIONS):
            with self.subTest(edition=suffix):
                doc = validate_docs.Document(readme(suffix))
                titles = ["#" * depth + " " + title for depth, title, _, _ in doc.headings
                          if depth in (2, 3)]
                self.assertEqual(titles, [pair[index] for pair in HEADINGS])

    def test_every_install_path_pins_the_same_release_language_and_bytes(self):
        for suffix in EDITIONS:
            doc = readme(suffix)
            name = f"AGENTS{suffix}.md"
            source = (ROOT / name).read_bytes()
            version = source.splitlines()[0].split()[2].decode()
            url = f"https://raw.githubusercontent.com/yeasy/agentgo/{version}/{name}"
            self.assertIn(f"]({url})", doc)
            prompt, = re.findall(r"^> .*https://raw\.githubusercontent\.com/.*$", doc, re.M)
            for mode, snippet in (("chat", prompt), ("bash", block(doc, "bash")),
                                  ("powershell", block(doc, "powershell"))):
                with self.subTest(edition=suffix, mode=mode):
                    self.assertEqual(re.findall(r"https?://[^\s'\"`]+", snippet), [url])
                    self.assertEqual(re.findall(r"\b[0-9a-f]{64}\b", snippet),
                                     [hashlib.sha256(source).hexdigest()])
            self.assertNotIn("Copy-Item AGENTS.md CLAUDE.md", doc)
            self.assertIn("[IO.File]::Move($candidate, $target)", block(doc, "powershell"))

    def check_install(self, command, language, stub, *, path=None):
        for suffix in EDITIONS:
            data = (ROOT / f"AGENTS{suffix}.md").read_bytes()
            other = (ROOT / ("AGENTS.md" if suffix else "AGENTS.zh-CN.md")).read_bytes()
            script = stub + block(readme(suffix), language)
            for case, payload in (("empty", b""), ("webpage", b"<html>"), ("wrong language", other),
                                  ("interrupted", data), ("new", data), ("same", data),
                                  ("edited", data), ("link", data), ("broken link", data),
                                  ("directory", data)):
                with self.subTest(edition=suffix, case=case), tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    tmp = root / "tmp"
                    tmp.mkdir()
                    (root / "response").write_bytes(payload)
                    target = root / "AGENTS.md"
                    if case == "edited":
                        target.write_bytes(b"Local rules\n")
                    if case == "same":
                        target.write_bytes(data)
                    if case in ("link", "broken link"):
                        target.symlink_to("response" if case == "link" else "missing")
                    if case == "directory":
                        target.mkdir()
                    env = dict(PATH=path or os.environ["PATH"], HOME=td, TMPDIR=str(tmp), TMP=str(tmp),
                               TEMP=str(tmp), INTERRUPTED=str(int(case == "interrupted")),
                               POWERSHELL_TELEMETRY_OPTOUT="1")
                    result = subprocess.run([*command, script], cwd=td, env=env, timeout=30,
                                            capture_output=True)
                    ok = case in ("new", "same", "edited")
                    self.assertEqual(result.returncode == 0, ok, result.stderr[:400])
                    kept = list(root.glob("AGENTS.md.*")) + list(tmp.glob("*.tmp"))
                    self.assertEqual(len(kept), int(case == "edited"))
                    if case == "edited":
                        self.assertEqual(kept[0].read_bytes(), data)
                        self.assertEqual(target.read_bytes(), b"Local rules\n")
                        self.assertIn(b"Local rules", result.stdout)
                    elif case in ("link", "broken link"):
                        self.assertTrue(target.is_symlink())
                        self.assertEqual(target.exists(), case == "link")
                        self.assertEqual((root / "response").read_bytes(), data)
                    elif case == "directory":
                        self.assertEqual(list(target.iterdir()), [])
                    elif ok:
                        self.assertEqual(target.read_bytes(), data)
                    else:
                        self.assertFalse(target.exists())

    def test_terminal_installation(self):
        self.check_install(["bash", "-c"], "bash", CURL)
        if shutil.which("zsh"):
            self.check_install(["zsh", "-f", "-c"], "bash", CURL)

    def test_terminal_with_only_one_checksum_tool(self):
        for tool in ("sha256sum", "shasum"):
            if not shutil.which(tool):
                continue
            with self.subTest(tool=tool), tempfile.TemporaryDirectory() as folder:
                for name in (tool, "mktemp", "link", "cat", "diff", "rm"):
                    (Path(folder) / name).symlink_to(shutil.which(name))
                self.check_install([shutil.which("bash"), "-c"], "bash", CURL, path=folder)

    def test_concurrent_directory_is_never_an_install_destination(self):
        for suffix in EDITIONS:
            script = CURL + RACE + block(readme(suffix), "bash")
            for shell in ("bash", "zsh"):
                if not shutil.which(shell):
                    continue
                with self.subTest(edition=suffix, shell=shell), tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    (root / "response").write_bytes((ROOT / f"AGENTS{suffix}.md").read_bytes())
                    result = subprocess.run([shell, "-f", "-c", script], cwd=td, timeout=15,
                                            env=dict(PATH=os.environ["PATH"], HOME=td, INTERRUPTED="0"),
                                            capture_output=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(list((root / "AGENTS.md").iterdir()), [])
                    self.assertEqual(list(root.glob("AGENTS.md.*")), [])

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell unavailable")
    def test_powershell_installation(self):
        self.check_install(["pwsh", "-NoProfile", "-NonInteractive", "-Command"],
                           "powershell", WEB_REQUEST)

    def test_team_ignore_example_only_shares_selected_directories(self):
        with tempfile.TemporaryDirectory() as td:
            git = Path(td) / "git"
            subprocess.run(["git", "init", "--bare", "-q", str(git)], check=True)
            (Path(td) / "private").mkdir()
            for suffix in EDITIONS:
                for link in (True, False):
                    with self.subTest(edition=suffix, linked=link):
                        project = Path(td) / f"project{suffix}{link}"
                        project.mkdir()
                        (project / ".gitignore").write_text(block(readme(suffix), "gitignore"))
                        memory = project / ".agents"
                        if link:
                            memory.symlink_to("../private", target_is_directory=True)
                        else:
                            for folder in ("rules", "workflows", "memory", "tmp/sessions/example",
                                           "reports", "experiments", "archive", "skills/example"):
                                (memory / folder).mkdir(parents=True)
                                (memory / folder / "note.md").touch()
                            (memory / "changelog.md").touch()
                        paths = subprocess.check_output([
                            "git", f"--git-dir={git}", f"--work-tree={project}", "ls-files",
                            "--others", "--exclude-per-directory=.gitignore", "--", ".agents",
                        ], cwd=project, text=True).splitlines()
                        expected = [] if link else [".agents/rules/note.md", ".agents/workflows/note.md"]
                        self.assertEqual(paths, expected)
