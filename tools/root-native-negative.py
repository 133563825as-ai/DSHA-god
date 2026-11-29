"""云端临时检出的 Root 派发接线负控；不用于真机或发布构建。"""
import argparse
import hashlib
import json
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


def mutate():
    source = SOURCE.read_text(encoding="utf-8")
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
    SOURCE.write_text(changed, encoding="utf-8", newline="\n")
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
