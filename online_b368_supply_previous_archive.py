"""Recover the pinned runtime member, never any historical APK."""
import hashlib
from pathlib import Path
import sys
import urllib.parse
import urllib.request
import zlib

URL='https://github.com/SunsetRNE/DSHA-Sunset-mod/releases/download/fixed-inputs-20261029/dsha-a-su-fixed-inputs-20261029.zip'
PIN='a02cc5a42727238491ee36d4b0b46461d035dd6f8fca22580eb19d8456fbefc3'
START, END, ZIP_SIZE, SIZE = 9951206, 137622652, 696355569, 127671447


def main(path):
    assert path.parent.resolve(strict=True)==path.parent and not path.exists()
    request=urllib.request.Request(URL, headers={'Range':f'bytes={START}-{END}','Accept-Encoding':'identity'})
    value=hashlib.sha256(); crc=count=0
    with urllib.request.urlopen(request,timeout=45) as response, path.open('xb') as out:
        host=urllib.parse.urlsplit(response.url)
        assert host.scheme=='https' and host.hostname in {'github.com','release-assets.githubusercontent.com'}
        assert response.status==206 and response.headers.get('Content-Range')==f'bytes {START}-{END}/{ZIP_SIZE}'
        assert response.headers.get('Content-Encoding','identity')=='identity'
        while block:=response.read(1024*1024):
            count+=len(block)
            assert count<=SIZE
            crc=zlib.crc32(block,crc)
            value.update(block);out.write(block)
    assert count==SIZE and value.hexdigest()==PIN and crc==0xc77d4fa8
    print(f'B368_HISTORY_ARCHIVE={count}:{PIN}',flush=True)


if __name__=='__main__':
    assert __debug__ and len(sys.argv)==2
    main(Path(sys.argv[1]))
