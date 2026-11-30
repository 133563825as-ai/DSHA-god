"""Check original host-runner results; publish only fixed case IDs and log digests."""
import hashlib
import json
from pathlib import Path
import re
import sys

CASES = {
    'tools/file-transfer/test-host-browser.mjs': 'file-transfer-host',
    'tools/test-web-ready-host.mjs': 'web-ready-host',
    'tools/test-welcome-notice-recovery-host.mjs': 'welcome-notice-recovery-host',
    'tools/test-plugin-management-probe.mjs': 'plugin-management-probe',
}
RAW = '8757b481e9a399967d5f5681f4c102202a3902554804184d275a55fbd1bed41d'


def inspect(report, expected_raw, code):
    assert report['requestedStage'] == 'runtime' and report['selectedStages'] == ['runtime']
    items = report['tests']
    assert len(items) == len(CASES) and {row['path'] for row in items} == CASES.keys()
    seals = report['runtimeFixtureVerification']
    valid = len(seals) == 1 and (seals[0].get('status'), seals[0].get('kind'),
        seals[0].get('directory'), seals[0].get('contentDigest')) == (
        'PASS_FINAL_COMPLETE_BYTE_RECHECK', 'raw', expected_raw, RAW)
    statuses = {'PASS', 'FAILED', 'TIMEOUT', 'FAILED_FIXTURE_INVALIDATED'}
    marks = []
    for row in items:
        assert row['status'] in statuses
        sha = row['logSha256']
        assert re.fullmatch('[0-9a-f]{64}', sha)
        if row['status'] == 'PASS':
            assert row.get('exitCode') == 0 and valid
            assert any(b['kind'] == 'raw' and b['directory'] == expected_raw and b['contentDigest'] == RAW
                       for b in row.get('fixtureBindings', []))
        marks.append(f"B368_BROWSER_RAW_CASE={CASES[row['path']]}:{row['status']}:{sha}")
    passed = valid and all(row['status'] == 'PASS' for row in items)
    assert (code == 0) == passed == (report['status'] == 'PASS_FOR_SELECTED_STAGES' and not report['failures'])
    return marks + [f"B368_BROWSER_RAW_RUNNER_RESEAL={'PASS' if valid else 'FAIL'}"]


RECOVERY_PHASES = frozenset('''FIXTURE_SETUP PROFILE_START PROFILE_READY AUTH_URL AUTH_HANDSHAKE
    AUTH_HTML BROWSER_LAUNCH BROWSER_CONTEXT BROWSER_NAVIGATE WORKBENCH_DISMISS WORKSPACE_TITLE_WAIT
    TITLE_PROBE_FAILED TITLE_NONE TITLE_FIRST_VISIBLE TITLE_FIRST_HIDDEN_OTHER_VISIBLE TITLE_FIRST_HIDDEN_ONLY
    WORKSPACE_EMPTY_ASSERT COMPOSER_EDIT SESSION_OBSERVATION REQUEST_EXTENSION CLIENT_ERRORS REPORT_WRITE
    TEMP_BROWSER_STORAGE NORMAL_STOP NO_MODEL_REQUEST TEMP_FILESYSTEM CLEANUP COMPLETE'''.split())


def recovery_marker(data):
    prefix = b'DSHA_TEST_DIAGNOSTIC '
    found = [line[len(prefix):] for line in data.splitlines() if line.startswith(prefix)]
    if not found:
        return 'UNAVAILABLE'
    if len(found) != 1 or len(found[0]) > 230:
        return 'REFUSED'
    try:
        row = json.loads(found[0])
    except (ValueError, UnicodeError):
        return 'REFUSED'
    if not isinstance(row, dict) or row.keys() != {'test','phase','reason'} or row['test'] != 'RECOVERY_PROFILE':
        return 'REFUSED'
    phase, reason = row['phase'], row['reason']
    if not isinstance(phase, str) or phase not in RECOVERY_PHASES:
        return 'REFUSED'
    if (phase,reason)==('COMPLETE','COMPLETED') or (phase,reason)==('CLEANUP','CLEANUP_FAILED') or (phase not in {'CLEANUP','COMPLETE'} and reason=='STEP_FAILED'):
        return f'{phase}:{reason}'
    return 'REFUSED'


def main(p, expected_raw, code):
    path = p / 'manifest.json'
    assert path.is_file() and not path.is_symlink() and 0 < path.stat().st_size < 2**20
    report = json.loads(path.read_bytes())
    markers = inspect(report, expected_raw, code)
    selected = next((row for row in report['tests'] if row['path']=='tools/test-recovery-profile-boot.mjs'), None)
    if selected is not None:
        assert p.is_absolute() and p.resolve(strict=True) == p
        log = p/'test-recovery-profile-boot.mjs.log'
        assert log.is_file() and not log.is_symlink() and log.resolve(strict=True)==log
        with log.open('rb') as f:
            data = f.read(2**20+1)
        assert len(data) <= 2**20 and hashlib.sha256(data).hexdigest()==selected['logSha256']
        state = recovery_marker(data)
        assert state != 'COMPLETE:COMPLETED' or selected['status']=='PASS'
        markers.append('B368_BROWSER_RECOVERY_PHASE='+state)
    print(*markers, sep='\n')


if __name__ == '__main__':
    try:
        assert __debug__ and len(sys.argv) == 4
        main(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]))
    except (AssertionError, OSError, ValueError, TypeError, KeyError):
        print('B368_BROWSER_RAW_RECEIPT=REFUSED')
        raise SystemExit(1) from None
