"""Check original host-runner results; publish only fixed case IDs and log digests."""
import json
from pathlib import Path
import re
import sys

CASES = {
    'tools/test-welcome-notice.mjs': 'welcome-notice-managed',
    'tools/test-deepseek-account-requests.mjs': 'deepseek-account-requests',
}
RAW = '8757b481e9a399967d5f5681f4c102202a3902554804184d275a55fbd1bed41d'

MANAGED = "58d47bf06270e7e0028ce22828a5314e8486f3af1852143b705254cc0ac67129"


def inspect(report, expected_raw, expected_managed, code):
    assert report['requestedStage'] == 'runtime' and report['selectedStages'] == ['runtime']
    items = report['tests']
    assert len(items) == len(CASES) and {row['path'] for row in items} == CASES.keys()
    seals = report['runtimeFixtureVerification']
    expected = {'raw': (expected_raw, RAW), 'managed': (expected_managed, MANAGED)}
    def bound(row, kind):
        return (row.get('kind'), row.get('directory'), row.get('contentDigest')) == (kind, *expected[kind])
    valid = len(seals) == 2 and all(sum(bound(x, k) and x.get('status') == 'PASS_FINAL_COMPLETE_BYTE_RECHECK'
                                      for x in seals) == 1 for k in expected)
    statuses = {'PASS', 'FAILED', 'TIMEOUT', 'FAILED_FIXTURE_INVALIDATED'}
    marks = []
    for row in items:
        assert row['status'] in statuses
        sha = row['logSha256']
        assert re.fullmatch('[0-9a-f]{64}', sha)
        if row['status'] == 'PASS':
            assert row.get('exitCode') == 0 and valid
            needed = ('raw', 'managed') if CASES[row['path']] == 'welcome-notice-managed' else ('raw',)
            assert all(any(bound(b, kind) for b in row.get('fixtureBindings', [])) for kind in needed)
        marks.append(f"B368_BROWSER_RAW_CASE={CASES[row['path']]}:{row['status']}:{sha}")
    passed = valid and all(row['status'] == 'PASS' for row in items)
    assert (code == 0) == passed == (report['status'] == 'PASS_FOR_SELECTED_STAGES' and not report['failures'])
    return marks + [f"B368_BROWSER_RAW_RUNNER_RESEAL={'PASS' if valid else 'FAIL'}"]


def main(p, raw, managed, code):
    path = p / 'manifest.json'
    assert path.is_file() and not path.is_symlink() and 0 < path.stat().st_size < 2**20
    print(*inspect(json.loads(path.read_bytes()), raw, managed, code), sep='\n')


if __name__ == '__main__':
    try:
        assert __debug__ and len(sys.argv) == 5
        main(Path(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4]))
    except (AssertionError, OSError, ValueError, TypeError, KeyError):
        print('B368_BROWSER_RAW_RECEIPT=REFUSED')
        raise SystemExit(1) from None
