#!/usr/bin/env python3
"""Compile real broker sources and run the final-commit contract on a host JVM."""
import os
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
JAVA_HOME = os.environ.get("JAVA_HOME")


def tool(name):
    candidate = Path(JAVA_HOME) / "bin" / name if JAVA_HOME else None
    if candidate and candidate.is_file():
        return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    raise SystemExit("JDK17_REQUIRED: " + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--negative-control", action="store_true")
    args = parser.parse_args()
    production = ROOT / "app/src/main/java/com/deepseekharness/app"
    sources = [
        production / "core/RuntimeSnapshot.java",
        production / "capabilities/TargetEvidence.java",
        production / "capabilities/CapabilityRequest.java",
        production / "capabilities/CapabilityBroker.java",
        ROOT / "tools/RootFinalCommitRegression.java",
    ]
    with tempfile.TemporaryDirectory(prefix="root-final-commit-") as output:
        if args.negative_control:
            # Mutate only a disposable copy, never the checkout or a device.
            original = sources[3].read_text(encoding="utf-8")
            marker = "public synchronized boolean commitDispatch("
            if original.count(marker) != 1:
                raise SystemExit("NEGATIVE_CONTROL_MUTATION_NOT_APPLICABLE")
            mutant = Path(output) / "CapabilityBroker.java"
            mutant.write_text(original.replace(marker, "public boolean commitDispatch(", 1),
                              encoding="utf-8")
            sources[3] = mutant
        subprocess.run([tool("javac"), "--release", "17", "-d", output,
                        *map(str, sources)], check=True, timeout=60)
        result = subprocess.run([tool("java"), "-cp", output, "RootFinalCommitRegression"],
                                check=False, timeout=30, capture_output=True, text=True)
        print(result.stdout, end="")
        print(result.stderr, end="", file=sys.stderr)
        if args.negative_control:
            for kind in ["cancel", "revoke", "global-revoke"]:
                expected = "FAIL commit-before-" + kind + "-is-serialized"
                if expected not in result.stdout:
                    raise SystemExit("NEGATIVE_CONTROL_FAILURE_MISSING: " + expected)
            if result.returncode == 0:
                raise SystemExit("NEGATIVE_CONTROL_UNEXPECTEDLY_PASSED")
            print("PASS negative-control: removing commit serialization was detected")
            return
        result.check_returncode()
        if "RESULT cases=15 failed=0" not in result.stdout.splitlines():
            raise SystemExit("ROOT_FINAL_COMMIT_RECEIPT_MISSING")


if __name__ == "__main__":
    main()
