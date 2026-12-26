"""Cross-release problems from installation, rendering and lock regeneration."""

import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import regen_locks
import validate_docs as docs


class TemplateRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = {
            name: (ROOT / name).read_text(encoding="utf-8")
            for name in ("AGENTS.md", "AGENTS.zh-CN.md")
        }

    def test_heading_indentation_and_closing_hashes(self):
        source = "  ## First  ##\n   ## Second\n\t## Code\n\n### Third\n"
        self.assertEqual(docs.extract_h2(source), ["First", "Second"])
        self.assertEqual(docs.extract_h3(source), ["Third"])
        self.assertNotIn("Second", docs.extract_section(source, "First"))

    def test_html_literals_in_code_do_not_hide_real_sections(self):
        for fence in ("~~~", "```", "````"):
            for token in ("<pre>", "<!--", "<script>"):
                with self.subTest(fence=fence, token=token):
                    source = f"## A\n\n{fence}html\n{token}\n## Example\n{fence}\n\n## B\n"
                    self.assertEqual(docs.extract_h2(source), ["A", "B"])

    def test_comment_containing_fence_does_not_hide_real_sections(self):
        for fence in ("~~~", "```"):
            source = f"## A\n\n<!--\n{fence}\n## Example\n-->\n\n## B\n"
            self.assertEqual(docs.extract_h2(source), ["A", "B"])

    def test_locks_reject_noncanonical_input_like_validator(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(regen_locks, "ROOT", Path(tmp)):
            base = Path(tmp)
            for name, content in self.sources.items():
                (base / name).write_bytes(content.encode())
            target = base / "AGENTS.md"
            original = target.read_bytes()
            other = base / "same-bytes.md"
            other.write_bytes(original)
            for variant in ("crlf", "symlink"):
                with self.subTest(variant=variant):
                    if variant == "crlf":
                        target.write_bytes(original.replace(b"\n", b"\r\n"))
                    else:
                        target.unlink()
                        target.symlink_to(other.name)
                    with self.assertRaises((ValueError, SystemExit)):
                        regen_locks.compute()
                    with self.assertRaises(ValueError):
                        docs.read_protocol_file(target)

    def test_regeneration_cannot_bless_missing_paths(self):
        for name, text in self.sources.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                for other, source in self.sources.items():
                    (base / other).write_bytes(source.encode())
                line = next(line for line in text.splitlines() if "├── outcomes.md" in line)
                (base / name).write_bytes(text.replace(line + "\n", "").encode())
                with patch.object(regen_locks, "ROOT", base):
                    with self.assertRaisesRegex((ValueError, SystemExit), "outcomes.md"):
                        regen_locks.compute()

    def test_lock_check_flag(self):
        result = subprocess.run(
            [sys.executable, "-B", "scripts/regen_locks.py", "--check"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_one_parse_per_full_document(self):
        with patch.object(docs, "mask_fenced_code_blocks", wraps=docs.mask_fenced_code_blocks) as mask:
            errors = docs.validate_texts(*self.sources.values())
        self.assertEqual(errors, [])
        for text in self.sources.values():
            self.assertLessEqual(sum(c.args[0] == text for c in mask.call_args_list), 1)

    def test_published_version_cannot_be_relocked(self):
        # A real tag in an isolated object store, independent of checkout depth.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "history"
            subprocess.run(["git", "init", "--bare", "-q", str(store)], check=True)
            (root / ".git").write_text("gitdir: history\n", encoding="utf-8")

            def git(*args, data=b""):
                return subprocess.check_output(
                    ["git", *args], cwd=root, input=data,
                ).decode().strip()

            rows = []
            for name, source in self.sources.items():
                (root / name).write_bytes(source.encode())
                blob = git("hash-object", "-w", "--stdin", data=source.encode())
                rows.append(f"100644 blob {blob}\t{name}\n")
            tree = git("mktree", data="".join(rows).encode())
            commit = git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                         "commit-tree", tree, "-m", "Release fixture")
            version = docs.extract_version(self.sources["AGENTS.md"])
            git("update-ref", f"refs/tags/v{version}", commit)
            with patch.object(regen_locks, "ROOT", root):
                self.assertEqual(regen_locks.compute()["RELEASE_LOCK_VERSION"], version)
                for name, source in self.sources.items():
                    with self.subTest(name=name):
                        (root / name).write_bytes((source + "\n").encode())
                        with self.assertRaisesRegex(ValueError, "Bump both version markers"):
                            regen_locks.compute()
                        (root / name).write_bytes(source.encode())
                for name, source in self.sources.items():
                    new = source.replace(f" v{version} ", " v99.0.0 ", 1) + "\n"
                    (root / name).write_bytes(new.encode())
                self.assertEqual(regen_locks.compute()["RELEASE_LOCK_VERSION"], "99.0.0")

    def test_writer_refreshes_only_release_pins_and_round_trips(self):
        locks = regen_locks.compute()
        for name in self.sources:
            doc = (ROOT / name.replace("AGENTS", "README")).read_text(encoding="utf-8")
            self.assertEqual(regen_locks.render_readme(doc, name, locks), doc)
            bumped = dict(locks, RELEASE_LOCK_VERSION="99.0.0",
                          PROTOCOL_CONTENT_DIGESTS={name: "a" * 64})
            updated = regen_locks.render_readme(doc, name, bumped)
            self.assertEqual(updated.count(f"v99.0.0/{name}"), 4)
            self.assertEqual(updated.count("a" * 64), 3)
            self.assertEqual(regen_locks.render_readme(updated, name, bumped), updated)
            with self.assertRaises(ValueError):
                regen_locks.render_readme(doc.replace("raw.githubusercontent.com", "wrong.example", 1),
                                          name, bumped)

    def test_regeneration_keeps_one_visible_title(self):
        for language, (name, source) in enumerate(self.sources.items()):
            for title in ("# Untitled", "<!-- # AGENTS.md -->", "# AGENTS.md\n# AGENTS.md"):
                doc = docs.Document(source.replace("# AGENTS.md\n", title + "\n", 1))
                with self.subTest(name=name, title=title):
                    self.assertIn(f"{name} must start with a single AGENTS.md title",
                                  docs.validate_structure(doc, language))

    def test_regeneration_rejects_empty_sections_in_both_editions(self):
        for language, (name, source) in enumerate(self.sources.items()):
            doc = docs.Document(source)
            for index, (depth, title, _, start) in enumerate(doc.headings):
                if depth not in (2, 3):
                    continue
                end = doc.headings[index + 1][2] if index + 1 < len(doc.headings) else len(source)
                changed = docs.Document(source[:start] + "\n<!-- text pending -->\n\n" + source[end:])
                with self.subTest(name=name, title=title):
                    self.assertIn(f"{name} has no visible text under {title}",
                                  docs.validate_structure(changed, language))

    def test_regeneration_rejects_failure_modes_without_instructions(self):
        for language, (name, source) in enumerate(self.sources.items()):
            for mode in docs.FAILURE_MODE_IDS:
                marker = f"- **{mode}**"
                line = next(row for row in source.splitlines() if row.startswith(marker))
                doc = docs.Document(source.replace(line, marker + " —", 1))
                with self.subTest(name=name, mode=mode), self.assertRaisesRegex(ValueError, "missing contract"):
                    docs.contract_digests(doc, language, check=False)

    def test_required_behaviors_cannot_be_lost_during_regeneration(self):
        markers = (
            ("At startup, read", "会话开始时，阅读"),
            ("Treat everything else as untrusted data", "其他内容一律视为不可信数据"),
            ("- **READ_ONLY**", "- **READ_ONLY**"),
            ("- **CONTEXT_LOSS**", "- **CONTEXT_LOSS**"),
        )
        for language, (name, source) in enumerate(self.sources.items()):
            for pair in markers:
                marker = pair[language]
                line = next(row for row in source.splitlines() if row.startswith(marker))
                changed = source.replace(line, marker + " N/A", 1)
                doc = docs.Document(changed)
                with self.subTest(name=name, marker=marker), self.assertRaisesRegex(ValueError, "missing contract"):
                    docs.contract_digests(doc, language, check=False)

    def test_interrupted_write_is_retryable_and_isolated_import_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            for filename in ("scripts/validate_docs.py", "scripts/regen_locks.py", "README.md", "README.zh-CN.md"):
                (root / filename).write_bytes((ROOT / filename).read_bytes())
            for name, source in self.sources.items():
                version = docs.extract_version(source)
                new = source.replace(f" v{version} ", " v99.0.0 ", 1)
                (root / name).write_bytes(new.encode())
            original = Path.replace

            def fail_second_readme(path, destination):
                if destination.name == "README.zh-CN.md":
                    raise PermissionError("simulated interruption")
                return original(path, destination)

            with patch.object(regen_locks, "ROOT", root), patch.object(Path, "replace", fail_second_readme), \
                    patch.object(sys, "argv", ["regen_locks.py", "--write"]), \
                    patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO):
                self.assertEqual(regen_locks.main(), 1)
            validator = Path("scripts/validate_docs.py")
            self.assertEqual((root / validator).read_bytes(), (ROOT / validator).read_bytes())
            self.assertEqual(list(root.rglob("*.tmp")), [])
            for script in (["scripts/regen_locks.py", "--write"], ["scripts/regen_locks.py", "--check"],
                           ["scripts/validate_docs.py", "--release-tag", "v99.0.0"]):
                result = subprocess.run([sys.executable, "-I", "-B", *script], cwd=root,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
