"""Check the original single recovery case; expose only fixed outcome labels."""
import hashlib
import json
from pathlib import Path
import sys

CASE = 'tools/test-welcome-notice-recovery-host.mjs'
RECIPE = 'd81ac1acbb44c6628df88887d8d87fa0fb36982972bfda82e59630df0e8d5126'
MODULE = 'e111ecefea8262e0426f528864b9681d818068042e93d053bcb0b6884b317278'
RAW = '8757b481e9a399967d5f5681f4c102202a3902554804184d275a55fbd1bed41d'
SCENARIOS = (
    ('lost-response-before-host-commit', 1, 1, True, True),
    ('refused-without-host-write', 1, 0, False, False),
    ('revision-conflict', 2, 2, True, True),
)


def read(p, limit):
    assert p.is_file() and p.resolve() == p and 0 < p.stat().st_size < limit
    return p.read_bytes()


def project(report):
    assert (report['status'], report['expected'], report['engine'], report['recipeSha256'],
            report['actualModuleSha256'], report['errors']) == ('PASS', 'fixed', 'chromium', RECIPE, MODULE, [])
    assert report['deviceValidation'] is False and type(report['modelRequests']) is int and report['modelRequests'] == 0
    rows = report['results']
    assert len(rows) == len(SCENARIOS)
    for row, exp in zip(rows, SCENARIOS):
        assert tuple(row[k] for k in ('scenario', 'mutations', 'forwarded', 'persisted', 'dismissed')) == exp
        assert row['expected'] == 'fixed' and row['patchCount'] == 1


def main(manifest, build, raw, code):
    data = json.loads(read(manifest, 2**20))
    assert data['requestedStage'] == 'runtime' and data['selectedStages'] == ['runtime']
    item, = data['tests']
    assert item['path'] == CASE and item['status'] in ('PASS', 'FAILED', 'TIMEOUT', 'FAILED_FIXTURE_INVALIDATED')
    log = read(manifest.parent / 'test-welcome-notice-recovery-host.mjs.log', 2**20)
    assert hashlib.sha256(log).hexdigest() == item['logSha256']
    seal, = data['runtimeFixtureVerification']
    sealed = (seal.get('status'), seal.get('kind'), seal.get('directory'), seal.get('contentDigest')) == ('PASS_FINAL_COMPLETE_BYTE_RECHECK', 'raw', raw, RAW)
    passed = item['status'] == 'PASS'
    assert (code == 0) == passed == (data['status'] == 'PASS_FOR_SELECTED_STAGES' and not data['failures'])
    print('DSHA_RECOVERY_CASE='+item['status'], flush=True)
    print('DSHA_RECOVERY_RAW_RESEAL='+('PASS' if sealed else 'FAIL'), flush=True)
    if passed:
        assert sealed and item.get('exitCode') == 0
        assert any((b['kind'], b['directory'], b['contentDigest']) == ('raw', raw, RAW) for b in item['fixtureBindings'])
        report, = build.glob('welcome-recovery-host-*/results.json')
        project(json.loads(read(report, 2**16)))
        print('DSHA_RECOVERY_FIXED=3_OF_3')


if __name__ == '__main__':
    try:
        assert __debug__ and len(sys.argv) == 5
        main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
    except (AssertionError, KeyError, OSError, ValueError, TypeError):
        print('DSHA_RECOVERY_RECEIPT=REFUSED')
        raise SystemExit(1) from None
