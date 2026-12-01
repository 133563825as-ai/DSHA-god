"""Translate the original supplier's five pinned reads to one independent GCS copy."""
import re
import sys
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.request import Request

import robo_supply_once

ORIGINAL = 'https://repo1.maven.org/maven2/'
MIRROR = 'https://maven-central.storage-download.googleapis.com/maven2/'
PATH = re.compile(r'org/robolectric/android-all-instrumented/([0-9A-Za-z._-]+)/android-all-instrumented-\1\.jar')


def projected_opener(open_request, emit=print, now=lambda: datetime.now(timezone.utc)):
    attempted = 0

    def transmit(request, timeout):
        nonlocal attempted
        uri = request.full_url
        assert uri.startswith(ORIGINAL) and request.get_method() == 'GET' and request.data is None
        suffix = uri.removeprefix(ORIGINAL)
        assert PATH.fullmatch(suffix) and '..' not in suffix
        assert request.header_items() == [('Accept-encoding', 'identity')]
        url = MIRROR + suffix
        attempted += 1
        assert attempted <= 5
        try:
            response = open_request(Request(url, headers={'Accept-Encoding': 'identity'}), timeout=timeout)
        except HTTPError as error:
            code = error.code if 100 <= error.code <= 599 else 'OTHER'
            emit(f'B368_ROBO_GCS_EVENT={attempted}:HTTP_{code}')
            if code == 503:
                emit('B368_ROBO_GCS_WAIT='+robo_supply_once.wait_marker(error.headers, now()))
            raise
        except OSError:
            emit(f'B368_ROBO_GCS_EVENT={attempted}:TRANSPORT')
            raise
        if (response.geturl() != url or response.status != 200
                or response.headers.get_all('Content-Encoding') not in (None, ['identity'])):
            response.close()
            emit(f'B368_ROBO_GCS_EVENT={attempted}:RESPONSE_SHAPE')
            raise ValueError('ROBO_GCS_RESPONSE')
        emit(f'B368_ROBO_GCS_EVENT={attempted}:HTTP_200')
        # The immutable original helper independently checks the logical URL,
        # response coding and SHA/size. Expose only the already-verified identity.
        class LogicalResponse:
            status = response.status
            headers = response.headers

            @property
            def url(self):
                return uri

            def read(self, amount):
                return response.read(amount)

            def __enter__(self):
                return self

            def close(self):
                response.close()

            def __exit__(self, *_):
                self.close()
        return LogicalResponse()
    return transmit


def main(repo, directory):
    import hashlib
    import runpy
    from urllib.request import ProxyHandler, build_opener

    tools = repo/'tools'
    for name, digest in robo_supply_once.PIN.items():
        path = tools/name
        assert path.is_file() and not path.is_symlink() and hashlib.sha256(path.read_bytes()).hexdigest()==digest
    source = runpy.run_path(str(tools/'prepare-robolectric-sdks.py'))
    lock = source['load_lock'](tools/'robolectric-sdk.lock.json')
    opener = build_opener(ProxyHandler({}), robo_supply_once.NoRedirect())
    try:
        robo_supply_once.acquire(source, lock, directory, projected_opener(opener.open),
                               lambda: datetime.now(timezone.utc), lambda x: print(x, flush=True))
    except (OSError, ValueError, RuntimeError):
        return 1
    return 0


def event_receipt(log, code):
    prefix = b'B368_ROBO_GCS_'
    lines = [row for row in log.splitlines() if row.startswith(prefix)]
    events = []
    wait = None
    for row in lines:
        m = re.fullmatch(rb'B368_ROBO_GCS_EVENT=([1-5]):(HTTP_[1-5][0-9]{2}|HTTP_OTHER|RESPONSE_SHAPE|TRANSPORT)', row)
        if m:
            assert wait is None and int(m[1]) == len(events)+1
            events.append(m[2])
        else:
            m = re.fullmatch(rb'B368_ROBO_GCS_WAIT=(missing|invalid|over_7d|[0-9]{1,6})', row)
            assert m and wait is None and events and events[-1]==b'HTTP_503'
            wait = m[1]
            assert not wait.isdigit() or int(wait)<=604800
    assert all(x==b'HTTP_200' for x in events[:-1])
    if code==0:
        assert events==[b'HTTP_200']*5
    return [row.decode('ascii') for row in lines]


if __name__=='__main__':
    from pathlib import Path
    assert __debug__ and sys.platform=='linux'
    if len(sys.argv)==4 and sys.argv[1]=='--events':
        with Path(sys.argv[2]).open('rb') as f:
            log=f.read(2**20+1)
        assert len(log)<=2**20
        try:
            print(*event_receipt(log,int(sys.argv[3])),sep='\n')
        except (AssertionError,ValueError):
            raise SystemExit('ROBO_GCS_EVENT_RECEIPT_REFUSED') from None
    else:
        assert len(sys.argv)==3
        raise SystemExit(main(*map(Path, sys.argv[1:])))
