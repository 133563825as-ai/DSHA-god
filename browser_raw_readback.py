"""Check original host-runner results; publish only fixed case IDs and log digests."""
import hashlib
import json
from pathlib import Path
import re
import sys

CASES = {
    'tools/test-web-ready-host.mjs': 'web-ready-host',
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


def main(p, expected_raw, code):
    from browser_host_state import read_owned
    from web_ready_checkpoint import ack_markers, failure_shape, reached
    from web_ready_module_shapes import registry, shape
    from web_ready_shell import summarize
    from web_ready_session_sync import summarize as summarize_sync
    path = p / 'manifest.json'
    assert path.is_file() and not path.is_symlink() and 0 < path.stat().st_size < 2**20
    report = json.loads(path.read_bytes())
    markers = inspect(report, expected_raw, code)
    row, = report['tests']
    log = read_owned(p/'test-web-ready-host.mjs.log', 2**20)
    assert hashlib.sha256(log).hexdigest() == row['logSha256']
    last = reached(log, row['status']=='PASS')
    markers.append('B368_WEB_READY_LAST_STEP='+last)
    snapshot = failure_shape(log, last)
    if snapshot is not None:
        assert row['status']=='FAILED' and code!=0
        markers.append('B368_WEB_READY_FAILURE_SHAPE='+snapshot)
    markers.extend(ack_markers(log, last, snapshot))
    markers.append(shape(log))
    markers.append(registry(log, last))
    markers.append(summarize(log))
    markers.append(summarize_sync(log))
    print(*markers, sep='\n')


if __name__ == '__main__':
    try:
        assert __debug__ and len(sys.argv) == 4
        main(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]))
    except (AssertionError, OSError, ValueError, TypeError, KeyError):
        print('B368_BROWSER_RAW_RECEIPT=REFUSED')
        raise SystemExit(1) from None
