"""在合成临时树执行负控工具，验证拒绝误用时不改源码。"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOL = Path(__file__).with_name("root-native-negative.py")
SOURCE_PATH = "app/src/main/java/com/deepseekharness/app/RootShell.java"
FIXTURE = ("  private static String runPrivileged(\n"
           "      if (!config.writeRootRequest(\n"
           "          payload, () -> awaitStaged(helper)))\n"
           "        return rootAuthorityChanged();\n"
           "      // synthetic remainder\n")


class MutationSafety(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="root-negative-guard-test-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.runner = self.base / "runner-temp"
        self.root = self.runner / "mutation-copy"
        self.checkout = self.base / "checkout"
        self.checkout.mkdir()
        self.original = self.checkout / "RootShell.java"
        self.original.write_text(FIXTURE, encoding="utf-8")
        (self.root / "tools").mkdir(parents=True)
        shutil.copyfile(TOOL, self.root / "tools/root-native-negative.py")
        self.source = self.root / SOURCE_PATH
        self.source.parent.mkdir(parents=True)
        self.source.write_text(FIXTURE, encoding="utf-8")
        self.env = dict(os.environ, GITHUB_ACTIONS="true", RUNNER_ENVIRONMENT="github-hosted",
                        RUNNER_OS="Linux", RUNNER_TEMP=str(self.runner),
                        GITHUB_WORKSPACE=str(self.checkout), GITHUB_SHA="a" * 40)
        self.marker = self.root / ".root-native-negative-copy.json"
        self.mark()

    def mark(self, digest=None):
        self.marker.write_text(json.dumps({"commit": self.env["GITHUB_SHA"],
            "sourceSha256": digest or hashlib.sha256(self.source.read_bytes()).hexdigest()}),
            encoding="utf-8")

    def run_tool(self):
        return subprocess.run([sys.executable, str(self.root / "tools/root-native-negative.py"),
                               "mutate"], env=self.env, cwd=self.root,
                              capture_output=True, text=True, timeout=15)

    def refused(self, code):
        before = self.source.read_bytes()
        result = self.run_tool()
        self.assertNotEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn(code, result.stdout + result.stderr)
        self.assertEqual(before, self.source.read_bytes())
        self.assertEqual(FIXTURE, self.original.read_text(encoding="utf-8"))

    def test_local_invocation_is_refused_before_mutation(self):
        self.env.pop("GITHUB_ACTIONS")
        self.refused("ROOT_NATIVE_MUTATION_CI_ONLY")

    def test_self_hosted_runner_is_refused(self):
        self.env["RUNNER_ENVIRONMENT"] = "self-hosted"
        self.refused("ROOT_NATIVE_MUTATION_CI_ONLY")

    def test_actions_checkout_itself_is_refused(self):
        self.env["GITHUB_WORKSPACE"] = str(self.root)
        self.refused("ROOT_NATIVE_MUTATION_WORKSPACE_REFUSED")

    def test_tree_outside_runner_temp_is_refused(self):
        self.env["RUNNER_TEMP"] = str(self.base / "another-temp")
        self.refused("ROOT_NATIVE_MUTATION_OUTSIDE_TEMP")

    def test_unmarked_copy_is_refused(self):
        self.marker.unlink()
        self.refused("ROOT_NATIVE_MUTATION_COPY_PROOF_INVALID")

    def test_changed_source_proof_is_refused(self):
        self.mark("0" * 64)
        self.refused("ROOT_NATIVE_MUTATION_COPY_PROOF_INVALID")

    def test_wrong_commit_proof_is_refused(self):
        self.env["GITHUB_SHA"] = "b" * 40
        self.refused("ROOT_NATIVE_MUTATION_COPY_PROOF_INVALID")

    def test_link_to_another_tree_is_refused(self):
        self.source.unlink()
        self.source.symlink_to(self.original)
        self.refused("ROOT_NATIVE_MUTATION_SOURCE_REFUSED")

    def test_hardlink_to_another_tree_is_refused(self):
        self.source.unlink()
        os.link(self.original, self.source)
        self.refused("ROOT_NATIVE_MUTATION_SOURCE_REFUSED")

    def test_explicit_temporary_copy_is_the_only_mutation_target(self):
        before = self.source.read_bytes()
        result = self.run_tool()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertNotEqual(before, self.source.read_bytes())
        self.assertIn("RootRequestWire.stage", self.source.read_text(encoding="utf-8"))
        self.assertEqual(FIXTURE, self.original.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
