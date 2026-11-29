"""Report the first real build failure without publishing the underlying logs."""
from pathlib import Path
import re
import sys

from online_b368_compile_diagnostics import locked, summarize


def main(log, repo):
    assert log.is_file() and log.stat().st_size <= 32 * 2**20
    text = log.read_text(encoding='utf-8', errors='replace')
    tasks = set((repo / 'build-logic/rebirth-standard-release-graph.txt').read_text().splitlines())
    tasks = {t for t in tasks if re.fullmatch(r':app:[A-Za-z0-9_]+', t)} | {':app:probeB368ActualOrigin'}
    failed, gavs, files = summarize(text, tasks, locked((repo / 'gradle/verification-metadata.xml').read_bytes()))
    for task in failed:
        print(f'B368_RELEASE_FAILED_TASK={task}')
    for gav in gavs:
        print(f'B368_RELEASE_COORDINATE={gav}')
    for gav, name in files:
        print(f'B368_RELEASE_LOCKED_FILE={gav}:{name}')
    if '> Task :app:assembleStandardRelease' in text.splitlines():
        print('B368_RELEASE_ASSEMBLE_TASK=true')
    if re.search(r'(?m)^BUILD SUCCESSFUL\b', text):
        print('B368_RELEASE_GRADLE_SUCCESS=true')
    for code, expression in {
        'HTTP_429': r'(?:status code|HTTP)[ :]+429\b',
        'HTTP_403': r'(?:status code|HTTP)[ :]+403\b',
        'OFFLINE_CACHE_MISS': r'available for offline mode|No cached version of',
        'DEPENDENCY_VERIFICATION': r'Dependency verification failed',
        'NEEDS_AUTHORIZED_RELEASE': r'REBIRTH_ADMISSION_[A-Z_]+|VERIFIED_FILE_REJECTED',
        'RESOLUTION': r'Could not resolve|Could not find|Could not get resource',
        'MANIFEST': r'Manifest merger failed',
        'PACKAGING': r'Unable to package|DuplicateRelativeFileException|ZipException',
        'COMPILER': r'(?m)^(?:e: file:|[^\r\n]*\.java:\d+: error:)',
        'BUILD_FAILED': r'(?m)^BUILD FAILED\b',
    }.items():
        if re.search(expression, text, re.IGNORECASE):
            print(f'B368_RELEASE_DIAG={code}')


if __name__ == '__main__':
    assert __debug__ and len(sys.argv) == 3
    main(*map(Path, sys.argv[1:]))
