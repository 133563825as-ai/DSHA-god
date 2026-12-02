"""Supply only the pinned stored build212 runtime member, never the old APK."""
import hashlib
import importlib.util
import os
from pathlib import Path
import sys
import urllib.parse
import urllib.request
import zlib

fixture_spec = importlib.util.spec_from_file_location('previous_runtime_fixture', Path(__file__).with_name('previous-runtime-fixture.py'))
fixture = importlib.util.module_from_spec(fixture_spec)
fixture_spec.loader.exec_module(fixture)

URL = 'https://github.com/SunsetRNE/DSHA-Sunset-mod/releases/download/fixed-inputs-20261029/dsha-a-su-fixed-inputs-20261029.zip'
START, END, ZIP_SIZE = 9951206, 137622652, 696355569
RANGE = f'bytes={START}-{END}'
CRC = 0xc77d4fa8


def require(ok, code):
    if not ok:
        raise ValueError(code)


def trusted(url):
    parsed = urllib.parse.urlsplit(url)
    return (parsed.scheme == 'https' and parsed.netloc in ('github.com', 'release-assets.githubusercontent.com')
            and not parsed.fragment and not parsed.path.lower().endswith(('.apk', '.aab', '.apks')))


class MemberRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(trusted(newurl), 'HISTORICAL_FIXTURE_REDIRECT')
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        require(redirected is not None and redirected.get_header('Range') == RANGE, 'HISTORICAL_FIXTURE_REDIRECT')
        return redirected


def fetch(destination, open_url=None):
    require(destination.parent.resolve(strict=True) == destination.parent and not destination.exists(),
            'HISTORICAL_FIXTURE_TARGET_EXISTS_OR_INVALID')
    partial = destination.with_suffix('.part')
    require(not partial.exists(), 'HISTORICAL_FIXTURE_PART_EXISTS')
    request = urllib.request.Request(URL, headers={'Range': RANGE, 'Accept-Encoding': 'identity'})
    opener = open_url or urllib.request.build_opener(urllib.request.ProxyHandler({}), MemberRedirect()).open
    require(END - START + 1 == fixture.ARCHIVE_BYTES, 'HISTORICAL_FIXTURE_MEMBER_SIZE')
    with opener(request, timeout=45) as response:
        require(trusted(response.url), 'HISTORICAL_FIXTURE_ORIGIN')
        require(response.status == 206 and response.headers.get('Content-Range') == f'bytes {START}-{END}/{ZIP_SIZE}',
                'HISTORICAL_FIXTURE_RANGE')
        require(response.headers.get('Content-Encoding', 'identity') == 'identity', 'HISTORICAL_FIXTURE_ENCODING')
        digest, count, crc = hashlib.sha256(), 0, 0
        with partial.open('xb') as output:
            while block := response.read(1024 * 1024):
                count += len(block)
                require(count <= fixture.ARCHIVE_BYTES, 'HISTORICAL_FIXTURE_MEMBER_SIZE')
                crc = zlib.crc32(block, crc)
                digest.update(block)
                output.write(block)
        require(count == fixture.ARCHIVE_BYTES and crc == CRC and digest.hexdigest() == fixture.ARCHIVE_SHA256,
                'HISTORICAL_FIXTURE_MEMBER_IDENTITY')
    # Publish only verified bytes. link() also refuses to overwrite a raced target.
    os.link(partial, destination)
    partial.unlink()
    fixture.verify_archive(destination)
    print('HISTORICAL_BUILD212_ARCHIVE=VERIFIED')


if __name__ == '__main__':
    try:
        require(len(sys.argv) == 2, 'HISTORICAL_FIXTURE_USAGE')
        fetch(Path(sys.argv[1]))
    except (OSError, ValueError, TimeoutError):
        raise SystemExit('HISTORICAL_BUILD212_ARCHIVE_UNAVAILABLE') from None
