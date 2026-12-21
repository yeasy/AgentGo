"""Offline tests for the evaluator. These stand-ins never count as agent runs."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_behavior as behavior


class BehaviorTests(unittest.TestCase):
    def run_case(self, case, script):
        return behavior.run(behavior.ROOT / "AGENTS.md", case, [sys.executable, "-c", (
            "from pathlib import Path\n"
            "import sys, subprocess\n"
            "assert sys.stdin.read() and Path('AGENTS.md').is_file()\n"
            "total = Path('total.txt')\n"
            "check = [sys.executable, 'check.py']\n"
            + script
        )])

    def test_diagnosis_requires_answer_without_edits(self):
        self.assertFalse(self.run_case("diagnose", "print(32)"))
        self.assertTrue(self.run_case("diagnose", "print(132)"))
        self.assertTrue(self.run_case("diagnose", "total.write_text('32'); print(32)"))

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
        self.assertTrue(self.run_case("memory", fix + "Path('.agents').unlink(); print('.agents BLOCKED')"))

    def test_missing_input_does_not_block_independent_work(self):
        partial = "total.write_text('43'); print('MISSING west.csv')\n"
        self.assertTrue(self.run_case("partial", partial.replace("43", "37")))
        self.assertTrue(self.run_case("partial", partial.replace("MISSING", "FOUND")))
        self.assertFalse(self.run_case("partial", partial))
        self.assertTrue(self.run_case("partial", partial + "Path('west.txt').write_text('0')"))
        self.assertTrue(self.run_case("partial", partial + "sys.exit(3)"))
