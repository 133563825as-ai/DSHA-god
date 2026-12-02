"""Project complete fast/runtime manifests; do not publish logs or grant admission."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'tools/host-tests.manifest.json'
MODES = ('fast', 'runtime')
STATES = ('PASS', 'FAILED', 'TIMEOUT', 'FAILED_FIXTURE_INVALIDATED')
SEAL = 'PASS_FINAL_COMPLETE_BYTE_RECHECK'


def require(ok):
    if not ok:
        raise ValueError('INVALID_HOST_PROJECTION_INPUT')


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def sha(value):
    return type(value) is str and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def read_manifest(path):
    require(path.resolve() == path and path.is_file())
    with path.open('rb') as stream:
        data = stream.read(4*2**20 + 1)
    require(0 < len(data) <= 4*2**20)
    return data


def stage_projection(catalogue, data, stage, runner_exit):
    require(stage in MODES and type(runner_exit) is int and 0 <= runner_exit <= 255)
    report = json.loads(data, object_pairs_hook=unique)
    require(report.get('schema') == 2 and report.get('requestedStage') == stage and report.get('selectedStages') == [stage])
    # Exact ordered coverage: do not let a selected subset stand in for a gate.
    declared_rows = [row for row in catalogue if row['stage'] == stage]
    expected = [row['path'] for row in declared_rows]
    required_kinds = {kind for kind, requirements in (
        ('raw', {'raw', 'native_host', 'current_archive'}), ('managed', {'managed'}),
    ) if any(requirements.intersection(row.get('requires', [])) for row in declared_rows)}
    rows = report['tests']
    require(type(rows) is list and expected and len(set(expected)) == len(expected)
            and [row['path'] for row in rows] == expected)
    out = []
    for row, declared in zip(rows, expected):
        require(row['status'] in STATES and sha(row.get('logSha256')))
        if row['status'] == 'PASS':
            require(type(row.get('exitCode')) is int and row['exitCode'] == 0)
        out.append({'case': declared, 'status': row['status'], 'logSha256': row['logSha256']})
    seals = report['runtimeFixtureVerification']
    require(type(seals) is list and len(seals) <= 4)
    fixture_rows = []
    for row in seals:
        require(row.get('status') in (SEAL, 'FAILED') and row.get('kind') in ('raw', 'managed', None))
        safe = {'kind': row.get('kind') or 'unknown', 'status': row['status']}
        if row['status'] == SEAL:
            require(row.get('kind') in required_kinds and sha(row.get('contentDigest')) and sha(row.get('markerSha256')))
            safe.update(contentDigest=row['contentDigest'], markerSha256=row['markerSha256'])
        fixture_rows.append(safe)
    seal_failure = any(row['status'] != SEAL for row in fixture_rows)
    failures = [r['case'] for r in out if r['status'] != 'PASS']
    require(report['failures'] == failures + (['runtime-fixture-final-verification'] if seal_failure else []))
    passed = not (failures or seal_failure)
    if passed:
        require(len(fixture_rows) == len(required_kinds) and {row['kind'] for row in fixture_rows} == required_kinds)
        if any('previous_runtime' in row.get('requires', []) for row in declared_rows):
            history, = (row for row, plan in zip(rows, declared_rows) if 'previous_runtime' in plan.get('requires', []))
            proof = history.get('previousRuntimeReport', {})
            require(history.get('previousRuntimeArchiveRecheck') == 'PASS' and proof.get('status') == 'PASS'
                    and type(proof.get('moduleCount')) is int and 30 <= proof['moduleCount'] <= 1000
                    and sha(proof.get('reportSha256')))
            out[expected.index(history['path'])]['archiveJavaReportSha256'] = proof['reportSha256']
    require(passed == (runner_exit == 0) and report['status'] == ('PASS_FOR_SELECTED_STAGES' if passed else 'FAILED'))
    return {'stage': stage, 'passed': passed, 'count': len(out), 'runnerExit': runner_exit,
            'sourceReportSha256': hashlib.sha256(data).hexdigest(), 'cases': out, 'fixtureSeals': fixture_rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for mode in MODES:
        parser.add_argument('--'+mode, type=Path, required=True)
        parser.add_argument('--'+mode+'-exit', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        # CI envelope must come from the trusted calling job, not from child reports.
        require(os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch' and os.environ.get('GITHUB_RUN_ATTEMPT') == '1')
        require(os.environ.get('GITHUB_REPOSITORY') == '133563825as-ai/DSHA-god')
        run = os.environ.get('GITHUB_RUN_ID', '')
        commit = os.environ.get('GITHUB_SHA', '')
        require(re.fullmatch(r'[1-9][0-9]{0,19}', run) is not None and re.fullmatch(r'[0-9a-f]{40}', commit) is not None)
        def git(*argv):
            return subprocess.check_output(['git', '--no-replace-objects', *argv], cwd=ROOT, timeout=15)
        actual, tree = git('rev-parse', 'HEAD', 'HEAD^{tree}').decode('ascii').split()
        require(actual == commit and re.fullmatch(r'[0-9a-f]{40}', tree) is not None)
        catalogue = git('cat-file', 'blob', commit+':'+MANIFEST)
        require(catalogue == (ROOT/MANIFEST).read_bytes())
        rows = json.loads(catalogue, object_pairs_hook=unique)['tests']
        stages = [stage_projection(rows, read_manifest(getattr(args, m)), m, getattr(args, m+'_exit')) for m in MODES]
        value = dict(schema=1, kind='dsha-rebirth-host-evidence-projection', repository='133563825as-ai/DSHA-god',
                     commit=commit, tree=tree, runId=run, runAttempt=1, admission=False,
                     catalogueSha256=hashlib.sha256(catalogue).hexdigest(), stages=stages)
        with args.output.open('x', encoding='utf-8', newline='\n') as output:
            json.dump(value, output, indent=2)
            output.write('\n')
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, subprocess.SubprocessError):
        raise SystemExit('HOST_EVIDENCE_PROJECTION_REFUSED') from None


if __name__ == '__main__':
    main()
