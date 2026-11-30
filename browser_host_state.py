"""Project only fixed values from existing artifacts of two frozen Host tests."""
import hashlib
import json
import re
import stat

FILES = {
    'web-ready-host': ('test-web-ready-host.mjs', 'app/build/build190-fix11-web-ready', 'host-'),
    'welcome-notice-recovery-host': ('test-welcome-notice-recovery-host.mjs', 'app/build', 'welcome-recovery-host-'),
}


def read_owned(path, maximum):
    assert path.resolve(strict=True) == path and stat.S_ISREG(path.lstat().st_mode)
    with path.open('rb') as stream:
        data = stream.read(maximum + 1)
    assert len(data) <= maximum
    return data


def one_dir(path, prefix):
    if not path.exists():
        return None
    assert path.resolve(strict=True) == path and path.is_dir()
    found = [d for d in path.iterdir() if d.name.startswith(prefix)]
    if not found:
        return None
    assert len(found) == 1 and re.fullmatch(re.escape(prefix) + '[A-Za-z0-9]{6}', found[0].name)
    assert found[0].is_dir() and found[0].resolve(strict=True) == found[0]
    return found[0]


def inspect_web(log, snapshot):
    hit = re.compile(rb'\{"status":"PASS","stage":"real-host-settings-mutate","elapsedMs":[0-9]{1,8},"version":"0\.2\.1-rc\.2","deviceValidation":false\}')
    marks = sum(bool(hit.fullmatch(row)) for row in log.splitlines())
    assert marks <= 1
    if snapshot is None:
        return f'PERSIST_{"SEEN" if marks else "NOT_SEEN"}:SNAPSHOT_ABSENT'
    keys = {'patched','reports','errors','consoleErrors','document'}
    assert type(snapshot) is dict and snapshot.keys() == keys
    assert isinstance(snapshot['document'], dict) and snapshot['document'].keys() <= {'path','text','root'}
    count = snapshot['patched']
    assert type(count) is int and 0 <= count <= 9999
    reports = snapshot['reports']
    assert type(reports) is list and len(reports) <= 10000 and all(type(row) is dict for row in reports)
    assert all(type(snapshot[k]) is list and all(type(v) is str for v in snapshot[k]) for k in ('errors','consoleErrors'))
    ready = any(row.get('type') == 'ready' for row in reports)
    errors = bool(snapshot['errors'])
    patches = '0' if count == 0 else '1' if count == 1 else 'MANY'
    return f'PERSIST_{"SEEN" if marks else "NOT_SEEN"}:SNAPSHOT_PRESENT:PATCH_{patches}:READY_{int(ready)}:PAGE_ERRORS_{int(errors)}'


def receipt(repo, output, case, expected_sha):
    log_name, parent, prefix = FILES[case]
    data = read_owned(output / (log_name + '.log'), 2**20)
    assert hashlib.sha256(data).hexdigest() == expected_sha
    private = one_dir(repo / parent, prefix)
    if private is None:
        return f'B368_BROWSER_HOST_STATE={case}:FIXTURE_DIR_ABSENT'
    tail = private / 'host.log'
    host = read_owned(tail, 2**21) if tail.exists() else None
    # The original tests replace the synthetic auth token before writing host.log.
    url = bool(host and re.search(rb'http://127\.0\.0\.1:[1-9][0-9]{0,4}/\?token=\[REDACTED\]', host))
    host_shape = f'HOST_LOG_{"ABSENT" if host is None else "AUTH_URL_SEEN" if url else "AUTH_URL_NOT_SEEN"}'
    if case == 'web-ready-host':
        path = private / 'browser-observed.json'
        snap = json.loads(read_owned(path, 2**20)) if path.exists() else None
        state = inspect_web(data, snap)
    else:
        # Presence is only artifact evidence, not proof that a later assertion passed.
        results = private / 'results.json'
        screenshot = private / 'chromium-unsaved-error.png'
        for artifact in (results, screenshot):
            if artifact.exists():
                assert artifact.resolve(strict=True) == artifact and stat.S_ISREG(artifact.lstat().st_mode)
        state = f'RESULT_{"PRESENT" if results.exists() else "ABSENT"}:UNSAVED_CAPTURE_{"PRESENT" if screenshot.exists() else "ABSENT"}'
    return f'B368_BROWSER_HOST_STATE={case}:{host_shape}:{state}'
