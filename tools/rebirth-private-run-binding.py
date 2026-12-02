"""Bind public source and private controller checkouts, without granting admission.

Expected identities must come from the reviewed controller configuration, not
workflow_dispatch arguments. The controller separately verifies the public ref
against the remote before fetching its exact commit. Never rewrite GITHUB_*.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

SOURCE_REPOSITORY = '133563825as-ai/DSHA-god'
CONTROLLER_REPOSITORY = '133563825as-ai/DSHA-rebirth-private-retention'
CONTROLLER_WORKFLOW = '.github/workflows/rebirth-next-candidate.yml'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(root, *args):
    return subprocess.check_output(['git', '--no-replace-objects', '--no-optional-locks', *args],
                                   cwd=root, stderr=subprocess.DEVNULL, timeout=15)


def bind(env, source, controller, source_ref, source_sha, source_tree, controller_ref, controller_tree):
    controller_sha = env.get('GITHUB_WORKFLOW_SHA', '')
    require(all(re.fullmatch(r'[a-f0-9]{40}', v) for v in (source_sha, source_tree, controller_sha, controller_tree)), 'PRIVATE_BIND_OBJECT_ID')
    require(all(re.fullmatch(r'refs/heads/[a-zA-Z0-9][a-zA-Z0-9_/-]*', v) for v in (source_ref, controller_ref))
            and not source_ref.endswith('/') and not controller_ref.endswith('/')
            and '//' not in source_ref and '//' not in controller_ref, 'PRIVATE_BIND_REF')
    require(source_ref != 'refs/heads/main' and source_ref != 'refs/heads/sync/rebirth-latest-20261116', 'PRIVATE_BIND_SOURCE_REF')
    expected = {'GITHUB_REPOSITORY': CONTROLLER_REPOSITORY, 'GITHUB_EVENT_NAME': 'workflow_dispatch',
                'GITHUB_RUN_ATTEMPT': '1', 'GITHUB_SHA': controller_sha, 'GITHUB_REF': controller_ref,
                'GITHUB_WORKFLOW_REF': f'{CONTROLLER_REPOSITORY}/{CONTROLLER_WORKFLOW}@{controller_ref}'}
    require(all(env.get(k) == v for k, v in expected.items()), 'PRIVATE_BIND_CONTROLLER_TRANSPORT')
    run = env.get('GITHUB_RUN_ID', '')
    require(re.fullmatch(r'[1-9][0-9]{0,19}', run), 'PRIVATE_BIND_RUN_ID')
    source, controller = source.resolve(strict=True), controller.resolve(strict=True)
    require(source != controller and source_sha != controller_sha, 'PRIVATE_BIND_DISTINCT_CHECKOUTS')
    for root, sha, tree in ((source, source_sha, source_tree), (controller, controller_sha, controller_tree)):
        require(Path(os.fsdecode(git(root, 'rev-parse', '--show-toplevel').rstrip(b'\r\n'))).resolve() == root,
                'PRIVATE_BIND_CHECKOUT_ROOT')
        require(git(root, 'rev-parse', 'HEAD', 'HEAD^{tree}').decode('ascii').split() == [sha, tree], 'PRIVATE_BIND_CHECKOUT_ID')
        require(not git(root, 'status', '--porcelain=v1', '--untracked-files=all'), 'PRIVATE_BIND_DIRTY_CHECKOUT')
    git(controller, 'cat-file', '-e', f'{controller_sha}:{CONTROLLER_WORKFLOW}')
    return dict(schema=1, kind='dsha-rebirth-private-run-binding', runId=run, runAttempt=1, admission=False,
                source=dict(repository=SOURCE_REPOSITORY, ref=source_ref, commit=source_sha, tree=source_tree),
                controller=dict(repository=CONTROLLER_REPOSITORY, ref=controller_ref, commit=controller_sha,
                                tree=controller_tree, workflow=CONTROLLER_WORKFLOW))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'controller', 'output'):
        parser.add_argument('--'+name, type=Path, required=True)
    for name in ('source-ref', 'source-sha', 'source-tree', 'controller-ref', 'controller-tree'):
        parser.add_argument('--'+name, required=True)
    args = parser.parse_args()
    try:
        receipt = bind(os.environ, args.source, args.controller, args.source_ref, args.source_sha,
                       args.source_tree, args.controller_ref, args.controller_tree)
        with args.output.open('x', encoding='utf-8') as f:
            json.dump(receipt, f, indent=2)
            f.write('\n')
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        code = str(error)
        raise SystemExit(code if re.fullmatch(r'PRIVATE_BIND_[A-Z_]+', code) else 'PRIVATE_BIND_REFUSED') from None


if __name__ == '__main__':
    main()
