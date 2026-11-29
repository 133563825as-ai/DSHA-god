set -eu
chmod +x gradlew
mkdir -p out/identity-matrix
negatives=0

# 每个用例：name expect marker gradle-task [properties...]
# 合法用例要求退出码 0；负控要求非 0 且日志包含预期失败标记。
run_case() {
  name=$1
  expect=$2
  marker=$3
  shift 3
  log="out/identity-matrix/${name}.log"
  set +e
  "$DSHA_MATRIX_GRADLE" "$@" --offline --no-daemon --max-workers=1 --no-parallel --no-configuration-cache --no-build-cache --dependency-verification=strict --console=plain     '-Dorg.gradle.jvmargs=-Xmx2048m -XX:ActiveProcessorCount=2 -Dfile.encoding=UTF-8' -Pandroid.builder.sdkDownload=false -Porg.gradle.java.installations.auto-download=false     -I "$DSHA_MATRIX_ROOT/identity-only.init.gradle" >"$log" 2>&1
  code=$?
  set -e
  echo "== ${name}: exit ${code} (expected ${expect})"
  if [ "$expect" = success ]; then
    if [ "$code" -ne 0 ]; then
      cat "$log"
      echo "REBIRTH_MATRIX_EXPECTED_SUCCESS: ${name}"
      exit 1
    fi
    echo "accepted as required: ${name}"
    return 0
  fi
  if [ "$code" -eq 0 ]; then
    cat "$log"
    echo "REBIRTH_MATRIX_EXPECTED_FAILURE: ${name}"
    exit 1
  fi
  if [ -n "$marker" ] && ! grep -q "$marker" "$log"; then
    cat "$log"
    echo "REBIRTH_MATRIX_FAILURE_MARKER_MISSING: ${name} -> ${marker}"
    exit 1
  fi
  negatives=$((negatives + 1))
  echo "rejected as required: ${name} (${marker})"
}

# 合法基线：默认 mod 身份配置仍可解析（候选开关不得影响默认身份）。
run_case baseline-mod success '' :app:printReleaseIdentity
# 合法候选：只有 rebirthCandidate + unsignedPackage 组合被接受。
run_case candidate-valid success '' :app:printReleaseIdentity \
  -Pdsha.rebirthCandidate=true -Pdsha.unsignedPackage=true

# 合法候选的身份四项必须与 ci/release-identity.rebirth.json 一致，供 G0-1 回执引用。
python3 - out/identity-matrix/candidate-valid.log <<'PYCODE'
import json
import sys
from pathlib import Path
log = Path(sys.argv[1]).read_text(encoding='utf-8')
fields = {}
for token in log.split():
    if '=' in token:
        key, _, value = token.partition('=')
        fields[key] = value
identity = json.loads(Path('ci/release-identity.rebirth.json').read_text(encoding='utf-8'))
status = 'unset' if identity['certificateSha256'] == '0' * 64 else 'fixed'
expected = {
    'releaseIdentity': 'rebirth',
    'applicationId': identity['packageName'],
    'versionCode': str(identity['versionCode']),
    'versionName': identity['versionName'],
    'certificateStatus': status,
    'effectiveVersionName': identity['versionName'] + '-Rebirth-Sprout.2',
    'keyAlias': identity['keyAlias'],
}
for key, value in expected.items():
    if fields.get(key) != value:
        raise SystemExit('REBIRTH_MATRIX_IDENTITY_FIELD: %s expected %r actual %r'
                         % (key, value, fields.get(key)))
Path('out/identity-matrix/identity.txt').write_text(
    ''.join('%s=%s\n' % (key, fields[key]) for key in expected), encoding='utf-8')
print('identity-matrix identity:', json.dumps(
    {key: fields[key] for key in expected}, ensure_ascii=False))
PYCODE

# 负控 A/B：候选开关与显式正式身份混用必须配置失败。
run_case negative-identity-mod failure REBIRTH_CANDIDATE_IDENTITY_CONFLICT \
  :app:printReleaseIdentity -Pdsha.rebirthCandidate=true -Pdsha.identity=mod -Pdsha.unsignedPackage=true
run_case negative-identity-upstream failure REBIRTH_CANDIDATE_IDENTITY_CONFLICT \
  :app:printReleaseIdentity -Pdsha.rebirthCandidate=true -Pdsha.identity=upstream -Pdsha.unsignedPackage=true
# 负控 C：候选身份必须经候选开关进入。
run_case negative-candidate-switch-required failure REBIRTH_IDENTITY_REQUIRES_CANDIDATE_SWITCH \
  :app:printReleaseIdentity -Pdsha.identity=rebirth -Pdsha.unsignedPackage=true
# 负控 D/E/F：候选开关不得与 .test / .debug / .dev 测试变体混用。
run_case negative-sunset-test failure REBIRTH_CANDIDATE_VARIANT_CONFLICT \
  :app:printReleaseIdentity -Pdsha.rebirthCandidate=true -Pdsha.sunsetTest=true -Pdsha.unsignedPackage=true
run_case negative-debug-package failure REBIRTH_CANDIDATE_VARIANT_CONFLICT \
  :app:printReleaseIdentity -Pdsha.rebirthCandidate=true -Pdsha.debugPackage=true -Pdsha.unsignedPackage=true
run_case negative-dev-package failure REBIRTH_CANDIDATE_VARIANT_CONFLICT \
  :app:printReleaseIdentity -Pdsha.rebirthCandidate=true -Pdsha.devPackage=true -Pdsha.unsignedPackage=true
# 非unsigned以及非法布尔值必须在配置期拒绝。
run_case negative-signed failure REBIRTH_CANDIDATE_REQUIRES_UNSIGNED \
  :app:printReleaseIdentity -Pdsha.rebirthCandidate=true
run_case negative-boolean failure REBIRTH_CANDIDATE_INVALID \
  :app:printReleaseIdentity -Pdsha.rebirthCandidate=TRUE -Pdsha.unsignedPackage=true
run_case negative-key-input failure REBIRTH_CANDIDATE_FORBIDS_PUBLISH_CREDENTIALS \
  :app:printReleaseIdentity -Pdsha.rebirthCandidate=true -Pdsha.unsignedPackage=true -Pdsha.rebirth.keystore=forbidden

{
  echo "### Rebirth identity matrix (G0-2 / G0-4)"
  echo
  echo '```'
  cat out/identity-matrix/identity.txt
  echo '```'
  echo
  echo "合法组合通过；${negatives} 组负控均由 shell 断言命令失败。"
} >> "$GITHUB_STEP_SUMMARY"

