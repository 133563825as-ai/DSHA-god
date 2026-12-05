"""云端临时检出的 Root 派发接线负控；不用于真机或发布构建。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "app/src/main/java/com/deepseekharness/app/RootShell.java"
EXPECTED = {
    "rootDisabledAfterHelperStartPreventsRequestHandover",
    "offThenOnAfterHelperStartDoesNotReviveRequest",
    "policyChangeAfterHelperStartRejectsPreviouslyCheckedRequest",
    "virtualScreenRevokedAfterHelperStartCannotLaunch",
    "typedVirtualScreenOffOnAfterHelperStartRemainsNotSent",
    "smsRevokedAfterHelperStartPreventsRequestHandover",
    "smsOffOnAfterHelperStartDoesNotReviveRequest",
}


def mutation_source():
    # 防止日常误用，不是对能伪造环境和文件的同 UID 代码建立沙箱。
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.environ.get("RUNNER_OS") != "Linux"):
        raise SystemExit("ROOT_NATIVE_MUTATION_CI_ONLY")
    workspace_value = os.environ.get("GITHUB_WORKSPACE", "")
    temporary_value = os.environ.get("RUNNER_TEMP", "")
    if not workspace_value or not Path(workspace_value).is_absolute():
        raise SystemExit("ROOT_NATIVE_MUTATION_WORKSPACE_REFUSED")
    workspace = Path(workspace_value).resolve()
    if ROOT == workspace or workspace in ROOT.parents or ROOT in workspace.parents:
        raise SystemExit("ROOT_NATIVE_MUTATION_WORKSPACE_REFUSED")
    if not temporary_value or not Path(temporary_value).is_absolute():
        raise SystemExit("ROOT_NATIVE_MUTATION_OUTSIDE_TEMP")
    temporary = Path(temporary_value).resolve()
    if temporary not in ROOT.parents:
        raise SystemExit("ROOT_NATIVE_MUTATION_OUTSIDE_TEMP")
    try:
        if (not SOURCE.is_file() or SOURCE.resolve(strict=True) != SOURCE.absolute()
                or SOURCE.stat().st_nlink != 1):
            raise SystemExit("ROOT_NATIVE_MUTATION_SOURCE_REFUSED")
        payload = SOURCE.read_bytes()
    except OSError:
        raise SystemExit("ROOT_NATIVE_MUTATION_SOURCE_REFUSED")
    marker = ROOT / ".root-native-negative-copy.json"
    try:
        proof = json.loads(marker.read_text(encoding="utf-8"))
        commit = os.environ.get("GITHUB_SHA", "")
        if (marker.is_symlink() or not isinstance(proof, dict) or len(commit) != 40
                or proof.get("commit") != commit
                or proof.get("sourceSha256") != hashlib.sha256(payload).hexdigest()):
            raise ValueError("copy proof mismatch")
    except (OSError, ValueError, UnicodeError):
        raise SystemExit("ROOT_NATIVE_MUTATION_COPY_PROOF_INVALID")
    return payload.decode("utf-8")


def mutate():
    source = mutation_source()
    method = source.index("  private static String runPrivileged(")
    start = source.index("      if (!config.writeRootRequest(", method)
    marker = "        return rootAuthorityChanged();"
    end = source.index(marker, start) + len(marker)
    removed = source[start:end]
    if removed.count("config.writeRootRequest(") != 1 or "awaitStaged(" not in removed:
        raise SystemExit("ROOT_NATIVE_MUTATION_NOT_APPLICABLE")
    # 只去掉普通/虚拟屏最终 gate；保留入口与启动前检查，让helper-start回归命中最后一环。
    replacement = (
        "      com.deepseekharness.app.util.RootRequestWire.stage(\n"
        "          helper.getOutputStream(), request.toString().getBytes(StandardCharsets.UTF_8));"
    )
    changed = source[:start] + replacement + source[end:]
    with SOURCE.open("w", encoding="utf-8", newline="\n") as output:
        output.write(changed)
    print(json.dumps({"mutation": "remove-final-native-root-gate",
                      "before": hashlib.sha256(source.encode()).hexdigest(),
                      "after": hashlib.sha256(changed.encode()).hexdigest()}))


def verify(exit_code):
    path = ROOT / "app/build/test-results/testStandardDebugUnitTest/TEST-com.deepseekharness.app.RootShellRequestGateTest.xml"
    suite = ET.parse(path).getroot()
    counts = {key: int(suite.get(key, "0")) for key in ("tests", "failures", "errors", "skipped")}
    if exit_code == 0 or counts != {"tests": 10, "failures": 7, "errors": 0, "skipped": 0}:
        raise SystemExit("ROOT_NATIVE_NEGATIVE_WRONG_COUNTS: " + repr(counts))
    failed = {}
    for case in suite.findall("testcase"):
        failure = case.find("failure")
        if failure is not None:
            failed[case.get("name")] = failure
    if set(failed) != EXPECTED:
        raise SystemExit("ROOT_NATIVE_NEGATIVE_WRONG_CASES: " + repr(set(failed)))
    for name, failure in failed.items():
        if failure.get("type") != "java.lang.AssertionError" or "[EXECUTION_UNKNOWN]" not in failure.get("message", ""):
            raise SystemExit("ROOT_NATIVE_NEGATIVE_WRONG_FAILURE: " + name)
    receipt = {"status": "PASS", "kind": "production-native-wiring-negative-control",
               "counts": counts, "expectedFailures": sorted(failed), "gradleExit": exit_code}
    (ROOT / "root-native-negative-receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["mutate", "verify"])
    parser.add_argument("--gradle-exit", type=int, default=0)
    arguments = parser.parse_args()
    mutate() if arguments.mode == "mutate" else verify(arguments.gradle_exit)
