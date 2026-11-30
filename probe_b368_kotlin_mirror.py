"""Evidence-only probe for six public Kotlin 2.2.10 artifacts; never populates Gradle caches."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from xml.etree import ElementTree

LOCK = 'ecd1db829722c4c414e180e4839670e6fe905fb89d171bc53a1a4018d1a49d26'
MIRROR = 'maven-central.storage-download.googleapis.com'
BUCKET = 'storage-download.googleapis.com'
VERSION = '2.2.10'
NAMES = ('kotlin-build-tools-impl', 'kotlin-build-tools-api', 'kotlin-compiler-embeddable')


class Stop(ValueError):
    pass


class ManualRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def pins(raw):
    if hashlib.sha256(raw).hexdigest() != LOCK:
        raise Stop('LOCK_MISMATCH')
    xml = ElementTree.fromstring(raw)
    out = []
    for name in NAMES:
        matches = [c for c in xml.findall('./{*}components/{*}component')
                   if (c.get('group'), c.get('version'), c.get('name')) == ('org.jetbrains.kotlin', VERSION, name)]
        if len(matches) != 1:
            raise Stop('LOCK_COMPONENT')
        for ext in ('pom', 'jar'):
            basename = f'{name}-{VERSION}.{ext}'
            digest = [h.get('value', '') for a in matches[0].findall('{*}artifact') if a.get('name') == basename
                      for h in a.findall('{*}sha256')]
            if len(digest) != 1 or not re.fullmatch(r'[a-f0-9]{64}', digest[0]):
                raise Stop('LOCK_ARTIFACT')
            out.append((name, ext, digest[0], f'/maven2/org/jetbrains/kotlin/{name}/{VERSION}/{basename}'))
    return out


def allowed(url, path):
    return url in {f'https://{MIRROR}{path}', f'https://{BUCKET}/maven-central{path}'}


def wait_hint(headers):
    fields = headers.get_all('Retry-After') or []
    if not fields:
        return 'missing'
    if len(fields) != 1 or len(fields[0]) > 64:
        return 'invalid'
    value = fields[0].strip()
    try:
        if re.fullmatch(r'[0-9]{1,12}', value):
            secs = int(value)
        else:
            from math import ceil
            secs = max(0, ceil((parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds()))
        return str(secs) if secs <= 604800 else 'over_7d'
    except (TypeError, ValueError, OverflowError):
        return 'invalid'


def verify(row, request, emit):
    name, ext, want, path = row
    url = 'https://'+MIRROR+path
    visited = {url}
    while True:
        try:
            with request(Request(url, headers={'Accept-Encoding':'identity'}), timeout=35) as response:
                if response.status != 200 or response.url != url or response.headers.get('Content-Encoding','identity') != 'identity':
                    raise Stop('HTTP_SHAPE')
                cap = 512*1024 if ext=='pom' else 80*2**20
                h = hashlib.sha256(); size = 0
                for data in iter(lambda:response.read(1<<20), b''):
                    size += len(data)
                    if size>cap:
                        raise Stop('SIZE_LIMIT')
                    h.update(data)
                if not size or h.hexdigest()!=want:
                    raise Stop('DIGEST_MISMATCH')
                return size, len(visited)-1
        except HTTPError as error:
            with error:
                if error.code==429:
                    emit(f'B368_MIRROR_WAIT={wait_hint(error.headers)}')
                    raise Stop('HTTP_429') from None
                if error.code not in (301,302,303,307,308):
                    raise Stop('HTTP_OTHER') from None
                targets = error.headers.get_all('Location') or []
                if len(targets)!=1 or len(targets[0])>1200 or not re.fullmatch(r'[!-~]+',targets[0]):
                    raise Stop('REDIRECT_REFUSED') from None
                next_url = urljoin(url,targets[0])
                if not allowed(next_url,path) or next_url in visited or len(visited)>=2:
                    raise Stop('REDIRECT_REFUSED') from None
                visited.add(next_url); url=next_url
        except (URLError, TimeoutError, OSError) as error:
            raise Stop('TRANSPORT') from None


def main(lock):
    entries=pins(lock.read_bytes())
    request=build_opener(ProxyHandler({}),ManualRedirect()).open
    emit=lambda row: print(row,flush=True)
    for row in entries:
        name, ext, sha, _=row
        try:
            size,hops=verify(row,request,emit)
        except Stop as error:
            emit(f'B368_MIRROR_STOP={name}:{ext}:{error}')
            return 1
        emit(f'B368_MIRROR_MATCH={name}:{ext}:{size}:{sha}:{hops}')
    emit('B368_MIRROR_SCOPE=PHYSICAL_ONLY')
    return 0


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('USAGE')
    try:
        raise SystemExit(main(Path(sys.argv[1])))
    except (Stop,OSError):
        print('B368_MIRROR_PREFLIGHT=REFUSED',flush=True)
        raise SystemExit(1) from None
