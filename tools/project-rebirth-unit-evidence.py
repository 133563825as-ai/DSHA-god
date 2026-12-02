"""Reverify live full JVM evidence before projecting an allowlisted receipt."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

from unit_test_contract import BASELINE, REQUIRED_FIXTURES, SCHEMA, verify_run

ROOT = Path(__file__).resolve().parents[1]
REPO = '133563825as-ai/DSHA-god'


def require(ok):
    if not ok:
        raise ValueError('UNIT_EVIDENCE_INVALID')


def digest(value):
    require(type(value) is str and re.fullmatch(r'[0-9a-f]{64}', value))
    return value


def project(aggregate, commit, tree, run):
    require(re.fullmatch(r'[0-9a-f]{40}', commit) and re.fullmatch(r'[0-9a-f]{40}', tree)
            and re.fullmatch(r'[1-9][0-9]{0,19}', run))
    expected = dict(schema=SCHEMA, kind='dsha-unit-aggregate', mode='full', commit=commit,
                    runId=run, runAttempt='1', baselineStatus='matched', freshness='live-task-evidence',
                    failures=0, errors=0, skipped=0, requiredFixtureTestsPassed=len(REQUIRED_FIXTURES),
                    rustRequired=True)
    require(all(type(aggregate.get(k)) is type(v) and aggregate.get(k) == v for k, v in expected.items()))
    tasks = aggregate['tasks']
    require(type(tasks) is list and 0 < len(tasks) <= 1000)
    task_counts = []
    for task in tasks:
        require(type(task['tests']) is int and task['tests'] > 0
                and type(task['reports']) is list and task['reports'])
        task_counts.append(dict(tests=task['tests'], reportCount=len(task['reports']),
                                evidenceSha256=digest(task['evidenceSha256'])))
    require(type(aggregate['tests']) is int and aggregate['tests'] == sum(t['tests'] for t in task_counts))
    return dict(schema=1, kind='dsha-rebirth-unit-evidence-projection', repository=REPO,
                commit=commit, tree=tree, runId=run, runAttempt=1, admission=False,
                tests=aggregate['tests'], failures=0, errors=0, skipped=0,
                requiredFixtureTestsPassed=len(REQUIRED_FIXTURES), planSha256=digest(aggregate['planSha256']),
                rustSha256=digest(aggregate['rust']['sha256']), tasks=task_counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        require(os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
                and os.environ.get('GITHUB_RUN_ATTEMPT') == '1' and os.environ.get('GITHUB_REPOSITORY') == REPO)
        run = os.environ.get('GITHUB_RUN_ID', '')
        require(re.fullmatch(r'[1-9][0-9]{0,19}', run))
        commit, tree = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD', 'HEAD^{tree}'],
                                              cwd=ROOT, timeout=15).decode('ascii').split()
        require(commit == os.environ.get('GITHUB_SHA'))
        baseline = ROOT / BASELINE
        expected_baseline = subprocess.check_output(['git', '--no-replace-objects', 'cat-file', 'blob', commit+':'+BASELINE],
                                                    cwd=ROOT, timeout=15)
        require(baseline.read_bytes() == expected_baseline)
        # No aggregate supplied by the caller: the existing verifier must recheck
        # live tasks, complete XML, baseline and Rust evidence in this checkout.
        verified = verify_run(ROOT, ROOT/'out/unit-run', run_id=run, run_attempt='1', baseline=baseline)
        value = project(verified, commit, tree, run)
        with args.output.open('x', encoding='utf-8', newline='\n') as output:
            json.dump(value, output, indent=2)
            output.write('\n')
    except Exception:
        # Original verifier errors may contain test names, paths or exception text.
        raise SystemExit('UNIT_EVIDENCE_PROJECTION_REFUSED') from None


if __name__ == '__main__':
    main()
