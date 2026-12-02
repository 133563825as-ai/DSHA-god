"""Capture one already-reviewed gate privately and expose only fixed status and digest.

The calling workflow owns the command, timeouts, private retention, and upload
allowlists. This is an output boundary, not a sandbox or an admission decision.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess

GATES = ('host-fast', 'host-runtime', 'unit-run', 'unit-verify')
RUNNER_CHANNELS = ('GITHUB_OUTPUT', 'GITHUB_ENV', 'GITHUB_PATH', 'GITHUB_STEP_SUMMARY', 'GITHUB_STATE')


def run(directory, gate, command):
    if not directory.is_absolute() or directory.resolve(strict=True) != directory:
        raise ValueError('invalid capture root')
    if not stat.S_ISDIR(directory.stat().st_mode) or os.name != 'posix' or directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
        raise ValueError('capture root is not private')
    if gate not in GATES or not command:
        raise ValueError('capture command missing')
    env = {k:v for k,v in os.environ.items() if k not in RUNNER_CHANNELS}
    log = directory / (gate + '.log')
    receipt = directory / (gate + '.json')
    with receipt.open('x', encoding='ascii') as out, log.open('xb') as stream:
        completed = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, stdout=stream,
                                   stderr=subprocess.STDOUT, check=False)
        rc = completed.returncode if completed.returncode >= 0 else 128-completed.returncode
        if not 0 <= rc <= 255:
            raise ValueError('invalid exit code')
        digest = hashlib.sha256()
        with log.open('rb') as source:
            for block in iter(lambda: source.read(1024*1024), b''):
                digest.update(block)
        payload = {'schema':1, 'gate':gate, 'exitCode':rc, 'logSha256':digest.hexdigest()}
        json.dump(payload, out, separators=(',', ':'))
        out.write('\n')
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-directory', type=Path, required=True)
    parser.add_argument('--gate', choices=GATES, required=True)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if not args.command or args.command[0] != '--':
            raise ValueError('missing separator')
        os.umask(0o077)
        receipt = run(args.private_directory, args.gate, args.command[1:])
        print('DSHA_GATE_CAPTURE=' + json.dumps(receipt, separators=(',', ':')), flush=True)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise SystemExit('DSHA_GATE_CAPTURE_REFUSED') from None
    raise SystemExit(receipt['exitCode'])


if __name__ == '__main__':
    main()
