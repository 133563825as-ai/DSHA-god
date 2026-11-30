"""Manual runner-side recheck of one pinned Robolectric candidate; no download to disk or dispatch."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from robo_supply_once import NoRedirect, PIN, wait_marker

NOT_BEFORE = 1796126809
VERSION = '13-robolectric-9030017-i7'
LENGTH = 163233590
ARTIFACT = 'android-all-instrumented'
BASE = f'https://repo1.maven.org/maven2/org/robolectric/{ARTIFACT}'
URL = f'{BASE}/{VERSION}/{ARTIFACT}-{VERSION}.jar'


def result(state, called=False, status=None, wait=None, started=None):
    return dict(state=state, requestAttempted=called, httpStatus=status, retryAfter=wait,
                probeStartedUtc=started.isoformat(timespec='seconds') if started else None,
                verifiedArtifacts=0, cacheProduced=False, dispatchAuthorized=False)


def response_field(headers, name, expected):
    return headers.get_all(name) == [expected]


def probe(lock, now, send):
    if now.utcoffset() != timezone.utc.utcoffset(now):
        return result('BAD_CLOCK')
    if now.timestamp() < NOT_BEFORE:
        return result('HOLD')
    if hashlib.sha256(lock).hexdigest() != PIN['robolectric-sdk.lock.json']:
        return result('LOCK_DRIFT')
    data = json.loads(lock)
    row = data['jars'][2]
    if (data['repository'], data['group'], data['artifact'], row['version'], row['size']) != (
        'https://repo1.maven.org/maven2', 'org.robolectric', ARTIFACT, VERSION, LENGTH):
        return result('LOCK_TARGET_MISMATCH')
    req = Request(URL, headers={'Range': 'bytes=0-0', 'Accept-Encoding': 'identity'}, method='GET')
    try:
        with send(req, timeout=15) as response:
            status = response.status
            state = 'RANGE_RESPONSE_REFUSED'
            if (status == 206 and response.geturl() == URL
                    and response_field(response.headers, 'Content-Range', f'bytes 0-0/{LENGTH}')
                    and response_field(response.headers, 'Content-Length', '1')
                    and response.headers.get_all('Content-Encoding') in (None, ['identity'])
                    and response.headers.get_all('Transfer-Encoding') is None):
                state = 'RANGE_PRESENT' if response.read(1) == b'P' else 'RANGE_BYTE_REFUSED'
            return result(state, True, status if type(status) is int and 100 <= status <= 599 else None, started=now)
    except HTTPError as error:
        try:
            status = error.code
            wait = wait_marker(error.headers, datetime.now(timezone.utc)) if status in (429, 503) else None
            return result('HTTP_STOP', True, status if type(status) is int and 100 <= status <= 599 else None, wait, now)
        finally:
            error.close()
    except (OSError, ValueError):
        return result('TRANSPORT_OR_RESPONSE_STOP', True, started=now)


def main():
    # No network path before the live time/lock guard. The caller must first run the separate GitHub preflight.
    if len(sys.argv) != 2 or not __debug__:
        raise SystemExit('EXPECTED_ONE_FROZEN_LOCK_PATH')
    now = datetime.now(timezone.utc)
    if now.timestamp() < NOT_BEFORE:
        out = result('HOLD')
    elif sys.platform != 'linux' or os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('RUNNER_OS') != 'Linux':
        out = result('RUNNER_REQUIRED')
    else:
        path = Path(sys.argv[1])
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 4096:
            out = result('LOCK_REFUSED')
        else:
            opener = build_opener(ProxyHandler({}), NoRedirect())
            out = probe(path.read_bytes(), now, opener.open)
    print(json.dumps(out))
    return 0 if out['state'] in {'HOLD', 'RANGE_PRESENT'} else 1


if __name__ == '__main__':
    raise SystemExit(main())
