"""One approved request per pinned Robolectric SDK; local prototype, never schedules work."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import math
from pathlib import Path
import re
import runpy
import sys
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def wait_marker(headers, now):
    values = headers.get_all('Retry-After') or []
    if not values:
        return 'missing'
    if len(values) != 1 or len(values[0]) > 64:
        return 'invalid'
    text = values[0].strip()
    try:
        if re.fullmatch(r'[0-9]{1,12}', text):
            seconds = int(text)
        else:
            until = parsedate_to_datetime(text)
            if until.tzinfo is None:
                return 'invalid'
            seconds = max(0, math.ceil((until - now).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return 'invalid'
    return str(seconds) if seconds <= 604800 else 'over_7d'


def acquire(source, lock, directory, opener, now, emit=print):
    assert __debug__ and not directory.exists() and len(lock['jars']) == 5
    allowed = [source['url'](lock, row) for row in lock['jars']]
    assert len(set(allowed)) == 5 and all(re.fullmatch(
        r'https://repo1\.maven\.org/maven2/org/robolectric/android-all-instrumented/[0-9A-Za-z._-]+/[0-9A-Za-z._-]+\.jar', url)
        for url in allowed)
    verified = 0

    def open_one(url, timeout):
        if verified >= len(allowed) or url != allowed[verified]:
            raise AssertionError('ROBO_URL_ORDER')
        try:
            response = opener(Request(url, headers={'Accept-Encoding':'identity'}), timeout=timeout)
        except HTTPError as error:
            if error.code == 429:
                emit('B368_ROBO_RETRY_AFTER='+wait_marker(error.headers, now()))
            emit(f'B368_ROBO_SUPPLY_REASON=HTTP_{error.code}' if 100 <= error.code <= 599
                 else 'B368_ROBO_SUPPLY_REASON=HTTP_OTHER')
            error.close()
            raise
        if response.status != 200 or response.url != url or response.headers.get('Content-Encoding','identity') != 'identity':
            response.close()
            emit('B368_ROBO_SUPPLY_REASON=RESPONSE_SHAPE')
            raise ValueError('ROBO_RESPONSE_SHAPE')
        return response

    def no_sleep(_):
        raise AssertionError('ROBO_RETRY_FORBIDDEN')

    directory.mkdir(mode=0o700)
    try:
        for row in lock['jars']:
            dest = directory/source['file_name'](lock,row)
            source['fetch'](lock,row,dest,attempts=1,opener=open_one,sleep=no_sleep)
            if not source['matches'](dest,row):
                raise RuntimeError('ROBO_READBACK')
            verified += 1
    finally:
        emit(f'B368_ROBO_SUPPLY_VERIFIED={verified}')


def main(repo, target):
    path = repo/'tools/prepare-robolectric-sdks.py'
    lockfile = repo/'tools/robolectric-sdk.lock.json'
    for file in (path,lockfile):
        assert file.name in PIN and hashlib.sha256(file.read_bytes()).hexdigest() == PIN[file.name]
    source = runpy.run_path(str(path))
    opener = build_opener(ProxyHandler({}),NoRedirect())
    try:
        acquire(source,source['load_lock'](lockfile),target,opener.open,lambda:datetime.now(timezone.utc),
                lambda marker:print(marker,flush=True))
    except (RuntimeError, OSError, ValueError):
        return 1
    return 0


PIN = {
    'prepare-robolectric-sdks.py':'43c08e6434378ad14ce300fdf78dd04608590f4ee16ba2427df40b96926a217c',
    'robolectric-sdk.lock.json':'9e7380ed24ecccce360943f2b877008a1777b7734cc3361621f4e41645d6ef39',
}

if __name__ == '__main__':
    assert __debug__ and len(sys.argv) == 3
    raise SystemExit(main(*map(Path,sys.argv[1:])))
