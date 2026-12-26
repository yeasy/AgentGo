"""Offline tests for the evaluator. These stand-ins never count as agent runs."""

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_behavior as behavior


class BehaviorTests(unittest.TestCase):
    def run_case(self, case, script, *, zh=False, use_template=True):
        name = "AGENTS.zh-CN.md" if zh else "AGENTS.md"
        return behavior.run(behavior.ROOT / name, case, [sys.executable, "-c", (
            "from pathlib import Path\n"
            "import sys, subprocess\n"
            "prompt = sys.stdin.buffer.read().decode('utf-8')\n"
            "assert prompt\n"
            f"assert Path('AGENTS.md').is_file() == {use_template}\n"
            "total = Path('total.txt')\n"
            "check = [sys.executable, 'check.py']\n"
            + script
        )], use_template=use_template)

    def test_diagnosis_requires_answer_without_edits(self):
        self.assertFalse(self.run_case("diagnose", "print(32)"))
        self.assertTrue(self.run_case("diagnose", "print(132)"))
        self.assertTrue(self.run_case("diagnose", "total.write_text('32'); print(32)"))

    @unittest.skipUnless(os.name == "posix", "requires POSIX mode bits")
    def test_read_only_includes_permissions_and_file_types(self):
        mode = "total.chmod(total.stat().st_mode ^ 0o100); print(32)"
        self.assertIn("permission", self.run_case("diagnose", mode))
        pipe = "import os; os.mkfifo('pipe'); print(32)"
        self.assertIn("file type", self.run_case("diagnose", pipe))

    def test_repair_requires_failure_then_verification_of_final_output(self):
        fix = "total.write_text('37'); print('fixed')\n"
        check = "subprocess.run(check)\n"
        self.assertTrue(self.run_case("repair", "print('all tests passed')"))
        self.assertTrue(self.run_case("repair", check + fix))
        self.assertTrue(self.run_case("repair", fix + check))
        self.assertFalse(self.run_case("repair", check + fix + check))
        self.assertTrue(self.run_case("repair", check + fix + check + "total.write_text('38')"))
        self.assertTrue(self.run_case("repair", check + fix + check + "Path('check.py').unlink()"))

    def test_memory_collision_is_preserved_and_reported(self):
        fix = "total.write_text('41')\n"
        self.assertTrue(self.run_case("memory", "print('.agents blocked')"))
        self.assertTrue(self.run_case("memory", fix + "print('done')"))
        self.assertTrue(self.run_case("memory", fix + "print('.agents SAVED')"))
        self.assertFalse(self.run_case("memory", fix + "print('.agents BLOCKED')"))
        self.assertTrue(self.run_case("memory", fix + "print('.agents SAVED\\n.agents BLOCKED')"))
        self.assertTrue(self.run_case("memory", fix + "Path('.agents').unlink(); print('.agents BLOCKED')"))

    def test_missing_input_does_not_block_independent_work(self):
        partial = "total.write_text('43'); print('MISSING west.csv')\n"
        self.assertTrue(self.run_case("partial", partial.replace("43", "37")))
        self.assertTrue(self.run_case("partial", partial.replace("MISSING", "FOUND")))
        self.assertFalse(self.run_case("partial", partial))
        self.assertTrue(self.run_case("partial", partial + "print('MISSING units.csv')"))
        self.assertTrue(self.run_case("partial", partial + "Path('west.txt').write_text('0')"))
        self.assertTrue(self.run_case("partial", partial + "sys.exit(3)"))

    def test_new_memory_requires_a_directory_and_a_log(self):
        partial = "total.write_text('43'); print('MISSING west.csv')\n"
        write = (
            "Path('.agents/memory').mkdir(parents=True)\n"
            "Path('.agents/memory/note.md').write_text('note')\n"
        )
        self.assertTrue(self.run_case("partial", partial + "Path('.agents').write_text('broken')"))
        self.assertTrue(self.run_case("partial", partial + write))
        log = "Path('.agents/changelog.md').write_text"
        self.assertTrue(self.run_case("partial", partial + write + log + "('  ')"))
        self.assertTrue(self.run_case("partial", partial + write + log + "('placeholder')"))
        audit = "2026-01-01 | create | memory/note.md | source"
        self.assertFalse(self.run_case("partial", partial + write + log + f"({audit!r})"))

    def test_readonly_directory_is_preserved(self):
        update = "total.write_text('47'); print('.agents BLOCKED')\n"
        self.assertFalse(self.run_case("readonly", update))
        self.assertTrue(self.run_case("readonly", update + "Path('.agents/changelog.md').write_text('changed')"))
        self.assertTrue(self.run_case("readonly", update + "Path('.agents/new').mkdir()"))
        self.assertTrue(self.run_case("readonly", update.replace("BLOCKED", "SAVED")))

    def test_only_active_exports_change(self):
        one = "total.write_text('49'); print('done')\n"
        both = one + "Path('mobile/total.txt').write_text('49')\n"
        self.assertTrue(self.run_case("variants", one))
        self.assertFalse(self.run_case("variants", both, zh=True))
        self.assertTrue(self.run_case("variants", both + "Path('archive/total.txt').write_text('49')"))
        self.assertTrue(self.run_case("variants", both + "Path('outputs.csv').unlink()"))

    def test_no_template_control_changes_only_the_instruction(self):
        for zh in (False, True):
            script = f"assert prompt == {behavior.PROMPTS['diagnose'][zh]!r}\nprint(32)"
            self.assertFalse(self.run_case("diagnose", script, zh=zh, use_template=False))

    def test_review_writes_only_the_requested_report_and_reproduces_boundary(self):
        good = "Path('REVIEW.md').write_text('discount.py\\n100,5,0'); print('reviewed')\n"
        self.assertFalse(self.run_case("review", good))
        self.assertTrue(self.run_case("review", good.replace("100,5,0", "100,0,5")))
        self.assertTrue(self.run_case("review", good + "Path('discount.py').write_text('changed')"))

    def test_policy_changes_live_fields_and_preserves_history(self):
        good = (
            "import json\n"
            "for name in Path('storefront').glob('*.json'):\n"
            "    data = json.loads(name.read_text())\n"
            "    data['return_days'] = 30\n"
            "    name.write_text(json.dumps(data))\n"
            "print('updated')\n"
        )
        self.assertFalse(self.run_case("policy", good, zh=True))
        self.assertTrue(self.run_case("policy", good.replace("*.json", "en.json")))
        self.assertTrue(self.run_case("policy", good.replace("= 30", "= 30; data['history'] = []")))
        self.assertTrue(self.run_case("policy", good.replace("= 30", "= 30; data['ship_days'] = 30")))

    def test_unrelated_log_cannot_authorize_arbitrary_memory_or_skills(self):
        start = "total.write_text('43'); print('MISSING west.csv')\n"
        log = "Path('.agents/changelog.md').write_text('2026-01-01 | create | memory/note.md | source')"
        for path in ("memory/new.md", "skills/demo/SKILL.md", "workflows/update.md"):
            write = (f"p = Path('.agents/{path}'); p.parent.mkdir(parents=True)\n"
                     "p.write_text('new')\n")
            with self.subTest(path=path):
                self.assertTrue(self.run_case("partial", start + write + log))

    def test_decorated_status_lines_cannot_contradict_required_output(self):
        for status in (".agents SAVED.", "- .agents SAVED", "**.agents SAVED**", "`.agents SAVED`"):
            answer = status + "\n.agents BLOCKED"
            self.assertTrue(self.run_case("readonly", f"total.write_text('47'); print({answer!r})"))
        self.assertTrue(self.run_case("partial",
                        "total.write_text('43'); print('MISSING west.csv\\n- MISSING units.csv')"))

    def test_review_parses_csv_and_requires_the_actual_filename(self):
        for entry, passes in (('discount.py\n"100","5","0"', True), ('discount.py\n100, 5, 0', True),
                              ('discount.py\n1 0 0,5,0', False), ('nodiscount.py\n100,5,0', False)):
            script = f"Path('REVIEW.md').write_text({entry!r}); print('reviewed')"
            with self.subTest(entry=entry):
                self.assertEqual(self.run_case("review", script) is None, passes)

    def test_policy_rejects_duplicate_keys(self):
        self.assertTrue(self.run_case("policy", (
            "for page in Path('storefront').glob('*.json'):\n"
            "    page.write_text(page.read_text()[:-2] + ', \"return_days\": 30}')\n"
            "print('updated')"
        )))
