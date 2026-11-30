"""Project a verified private log to one finite diagnostic label. Never print log text."""
import hashlib
import re

# Freeze these ranges against the b368 source blobs; a stack location is not a root cause.
SITES = {
    'web-ready-host': ('test-web-ready-host.mjs', (
        (9, 24, 'FIXTURE_SETUP'), (25, 27, 'HOST_BOOT'), (28, 29, 'AUTH_EXCHANGE'),
        (30, 38, 'SETTINGS_RPC'), (39, 43, 'BROWSER_LAUNCH'), (44, 49, 'CANONICAL_INPUT'),
        (50, 71, 'ROUTE_SETUP_OR_INTERCEPT'), (72, 77, 'BROWSER_NAVIGATE'),
        (78, 79, 'WELCOME_BUTTON'), (80, 81, 'SHELL_OVERLAY_OR_BOOT'),
        (82, 82, 'RECIPE_DELIVERY'), (83, 85, 'LATE_READY'), (86, 90, 'HELD_MUTATION'),
        (91, 97, 'PERSISTENCE_RELOAD'), (98, 99, 'REPORT_WRITE'), (100, 107, 'CLEANUP'))),
    'welcome-notice-recovery-host': ('test-welcome-notice-recovery-host.mjs', (
        (10, 18, 'FIXTURE_SETUP'), (19, 23, 'CANONICAL_INPUT'), (24, 35, 'FIXTURE_SETUP'),
        (36, 38, 'HOST_BOOT'), (39, 40, 'AUTH_EXCHANGE'), (41, 46, 'SETTINGS_RPC'),
        (47, 49, 'BROWSER_LAUNCH'), (50, 56, 'SCENARIO_SETUP'),
        (57, 88, 'ROUTE_SETUP_OR_INTERCEPT'), (89, 91, 'BROWSER_NAVIGATE'),
        (92, 93, 'WELCOME_BUTTON_OR_RECIPE'), (94, 103, 'SCENARIO_DELIVERY'),
        (104, 118, 'PERSISTENCE_RELOAD'), (119, 120, 'REPORT_WRITE'), (121, 123, 'CLEANUP'))),
}


def locate(data, case, script_url):
    file, sites = SITES[case]
    assert script_url.endswith('/' + file)
    # Use the first frame in this exact frozen file; ignore excerpts, other files and messages.
    frame = re.compile(rb'^\s+at (?:[^\r\n]*? \()?'+re.escape(script_url.encode('ascii'))+rb':([1-9][0-9]{0,3}):[1-9][0-9]{0,3}\)?\s*$')
    for line in data.splitlines():
        found = frame.fullmatch(line)
        if found:
            number = int(found[1])
            return next((phase for first, last, phase in sites if first <= number <= last), 'UNMAPPED_FRAME')
    return 'NO_BOUND_FRAME'


def receipt(repo, output, case, expected_sha):
    file, _ = SITES[case]
    log = output / (file + '.log')
    script = repo / 'tools' / file
    assert log.is_file() and not log.is_symlink() and log.resolve(strict=True) == log
    assert script.is_file() and not script.is_symlink() and script.resolve(strict=True) == script
    with log.open('rb') as stream:
        data = stream.read(2**20 + 1)
    assert len(data) <= 2**20 and hashlib.sha256(data).hexdigest() == expected_sha
    return f'B368_BROWSER_HOST_SITE={case}:{locate(data, case, script.as_uri())}'
