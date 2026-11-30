"""b368 online input preparation/verification. Only the acquisition subcommand uses the network."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess as sp
import sys
import tarfile
import urllib.error
import urllib.request

C='382f42032b1ef4e3aacc996b4ecf8c844158643b'
T='887ce301ebe075dd25f6c99a8928ef4ae3dae57e'
RUNTIME='c1bd68330a10776f304a92a19d8f82c184c1abf523275a9e28dbb2c2e764e4fe'
BASELINE_TAR='f6d3a99c15eb75b5e1f6335aea0a4611203ee3409884fc32d77b9933f5d2262f'
DESCRIPTOR='app/src/main/assets/runtime-descriptor.json'
BASELINE_DESCRIPTOR='4a9e5b69bc5c3a0bc895d7b3f9b48f144498d1ad36bea2d19540dae88c1fb3a3'
NEW_DESCRIPTOR='d81d53a901eb819691ac729411b2f7f7bd8763a352b4d6caee0225defeacf6ea'
LOCK='tools/dsh-runtime/package-lock.json'
SKIP={'node_modules/@img/sharp-wasm32','node_modules/@emnapi/runtime'}


def digest(p,algo='sha256'):
    with p.open('rb') as f:return hashlib.file_digest(f,algo).hexdigest()


def git(root,*args):return sp.check_output(['git','--no-replace-objects','-c','core.hooksPath=/dev/null','-C',root,*args],timeout=30)


def platform_ok(r,key,want):
    a=r.get(key,[])
    return ('!'+want) not in a and (not any(not x.startswith('!') for x in a) or want in a)


def expected(root,cpu='arm64'):
    packages=json.loads((root/LOCK).read_bytes())['packages']
    for n in SKIP:assert packages[n]['optional'] is True
    installed={n:r for n,r in packages.items() if n and n not in SKIP and all(platform_ok(r,k,v) for k,v in [('os','linux'),('cpu',cpu),('libc','glibc')])}
    assert len(installed)==682 and len({r['integrity'] for r in installed.values()})==668
    return installed


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def acquire(p,cpu='arm64',src=None):
    want=expected(src or p/'src',cpu); qualified=re.compile(r'https://registry\.npmjs\.org/(?:@[\w.+-]+/)?[\w.+-]+/-/[\w.+-]+\.tgz',re.ASCII)
    registry={}
    for r in want.values():
        url=r['resolved']; pin=r['integrity']; assert qualified.fullmatch(url) and re.fullmatch(r'sha512-[A-Za-z0-9+/]{86}==',pin)
        assert registry.setdefault(url,pin)==pin
    assert len(registry)==668
    def get(item):
        url,pin=item; raw=base64.b64decode(pin[7:],validate=True); key=raw.hex(); dest=p/'sri/_cacache/content-v2/sha512'/key[:2]/key[2:4]/key[4:]
        dest.parent.mkdir(parents=True,exist_ok=True)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        request=urllib.request.Request(url,headers={'Accept-Encoding':'identity'})
        partial=dest.with_name(dest.name+'.part')
        assert not dest.exists()
        with partial.open('xb') as f, opener.open(request,timeout=25) as r:
            assert r.status==200 and r.url==url and r.headers.get('Content-Encoding','identity')=='identity'
            h=hashlib.sha512(); total=0
            while chunk:=r.read(1024*1024):
                total+=len(chunk);assert total<=48080284;h.update(chunk);f.write(chunk)
            assert h.digest()==raw and total>0
        os.link(partial,dest)
        partial.unlink()
        return total
    def classify(item):
        try:return ('OK',get(item))
        except urllib.error.HTTPError as x:
            if x.code==429:
                from datetime import datetime, timezone
                from email.utils import parsedate_to_datetime
                values=x.headers.get_all('Retry-After') or []
                value='missing' if not values else 'invalid'
                if len(values)==1 and len(values[0])<=64:
                    raw=values[0].strip()
                    try:
                        if re.fullmatch(r'[0-9]{1,12}',raw):
                            seconds=int(raw)
                        else:
                            until=parsedate_to_datetime(raw)
                            if until.tzinfo is None: raise ValueError
                            now=datetime.now(timezone.utc)
                            seconds=max(0,int((until-now).total_seconds())+1)
                        value=str(seconds) if seconds<=604800 else 'over_7d'
                    except (TypeError,ValueError,OverflowError):
                        pass
                print('B368_NPM_RETRY_AFTER='+value,flush=True)
            return ('HTTP_'+str(x.code) if x.code in (302,403,404,429,500,502,503,504) else 'HTTP_OTHER',0)
        except urllib.error.URLError:return ('TRANSPORT',0)
        except TimeoutError:return ('TIMEOUT',0)
        except AssertionError:return ('RESPONSE_OR_SRI',0)
        except (OSError, ValueError):return ('LOCAL_OR_FORMAT',0)
    out=[]
    for item in registry.items():
        outcome=classify(item)
        out.append(outcome)
        if outcome[0] != 'OK':
            break
    from collections import Counter
    codes=Counter(k for k,n in out); total=sum(n for k,n in out)
    (p/'npm-status').write_text(''.join('B368_NPM_'+k+'='+str(v)+'\n' for k,v in sorted(codes.items())),encoding='ascii')
    assert codes=={'OK':668} and total=={'arm64':156673237,'x64':153584072}[cpu]


def offline(p):
    status=Path('/proc/self/status').read_text()
    assert os.getuid()!=0 and socket.if_nameindex()==[(1,'lo')] and 'CapEff:\t0000000000000000\n' in status and 'NoNewPrivs:\t1\n' in status
    src=p/'src'; assets=src/'app/src/main/assets'; recv=p/'receiver'; hd=p/'handoff';work=src/'app/build/locked-dsh-runtime'
    assert git(src,'rev-parse','HEAD','HEAD^{tree}').decode().split()==[C,T]
    want=expected(src); assert not work.exists()
    def run(root,*a):return sp.check_output(list(a),cwd=root,timeout=500)
    def py(root,*a):return run(root,sys.executable,'-sB',*a)
    assert run(src,'node','--version').strip()==b'v24.19.0' and run(src,'npm','--version').strip()==b'11.17.0'
    seed=json.loads(run(src,'node',p/'seed.cjs',src/LOCK,p/'sri',p/'arm-npm',p/'node-v24.19.0-linux-x64/lib/node_modules/npm/bin/npm-cli.js'))
    assert (seed['lockSha256'],seed['count'],seed['bytes'],len(seed['missing']))==(digest(src/LOCK),668,156673237,82)
    py(src,'tools/prepare-dsh-runtime.py','--cache',str(p/'arm-npm'),'--offline')
    built=json.loads((work/'build-report.json').read_bytes());arc=assets/'dsh-runtime.bin'
    assert digest(arc)==built['sha256']==RUNTIME and arc.stat().st_size==built['archive_bytes']==131056363
    got=json.loads((work/'node_modules/.package-lock.json').read_bytes())['packages'];assert set(want)==set(got) and digest(work/'package-lock.json')==digest(src/LOCK)
    for n,x in got.items():
        assert (x['integrity'],x['resolved'],x['version'])==tuple(want[n][k] for k in ('integrity','resolved','version'))
        assert json.loads((work/n/'package.json').read_bytes())['version']==x['version']
    for path in ('tools/prepare-backup-assets.py','tools/prepare-runtime-descriptor.py'):
        py(src,path,'--write');py(src,path,'--check')
    py(src,'tools/verify-runtime-descriptor-source.py')
    assert not git(src,'status','--porcelain=v1','--untracked-files=all')
    result=json.loads(py(src,'tools/ci-handoff.py','pack','--commit',C,'--dir',str(hd)));assert result['status']=='PASS_HANDOFF_PACK' and result['files']==14 and result['tarSha256']==digest(hd/'handoff.tar')!=BASELINE_TAR
    git(p,'clone','--no-hardlinks','--no-checkout',src,recv);git(recv,'remote','remove','origin');git(recv,'checkout','--detach',C)
    unpack=json.loads(py(recv,'tools/ci-handoff.py','unpack','--commit',C,'--dir',str(hd)));assert unpack['status']=='PASS_HANDOFF_UNPACK' and unpack['tarSha256']==result['tarSha256'] and unpack['files']==14
    py(recv,'tools/verify-runtime-descriptor-source.py')
    m=json.loads((hd/'handoff.json').read_bytes()); rows={x['path']:x for x in m['files']};assert len(rows)==14 and m['commit']==C and digest(hd/'handoff.tar')==result['tarSha256']
    assert rows[DESCRIPTOR]['sha256']==NEW_DESCRIPTOR
    offset=None
    with tarfile.open(hd/'handoff.tar','r|') as tar:
        seen=set()
        for f in tar:
            x=rows[f.name];assert f.name not in seen and f.isreg() and f.mtime==0 and f.size==x['bytes'] and f.mode==(0o755 if x['executable'] else 0o644);seen.add(f.name)
            if f.name==DESCRIPTOR: offset=f.offset_data
            with tar.extractfile(f) as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==x['sha256']
            for r in (src,recv):
                local=r/f.name;assert local.resolve()==local and local.stat().st_size==x['bytes'] and digest(local)==x['sha256'] and bool(local.stat().st_mode&0o111)==x['executable']
        assert seen==rows.keys()
    # Project only the already validated descriptor member to its previous public bytes.
    # A streaming match to the frozen TAR pin anchors every other byte, header and padding.
    prev=(p/'baseline-runtime-descriptor.json').read_bytes()
    assert offset is not None and len(prev)==rows[DESCRIPTOR]['bytes'] and hashlib.sha256(prev).hexdigest()==BASELINE_DESCRIPTOR
    projected=hashlib.sha256()
    with (hd/'handoff.tar').open('rb') as f:
        remaining=offset
        while remaining:
            block=f.read(min(remaining,1024*1024)); assert block; projected.update(block); remaining-=len(block)
        assert hashlib.sha256(f.read(len(prev))).hexdigest()==NEW_DESCRIPTOR
        projected.update(prev)
        while block:=f.read(1024*1024): projected.update(block)
    assert projected.hexdigest()==BASELINE_TAR
    print('B368_FACADE_BASELINE_PROJECTION=PASS')
    print('B368_FACADE_HANDOFF_TAR='+result['tarSha256'])
    body=(hd/'handoff.json').read_bytes()
    assert json.loads(body)['commit']==C and body.count(C.encode())==1
    projected=body.replace(C.encode(),b'3ab5159eb7fe2667aebe197ad879c121c998caed',1)
    assert hashlib.sha256(projected).hexdigest()=='d8fbba4d5e9d226690c903869836b8469de03320c2ecc5bf0cf16c67910d945f'
    assert hashlib.sha256(body).hexdigest()!='d8fbba4d5e9d226690c903869836b8469de03320c2ecc5bf0cf16c67910d945f'
    print('B368_PINNED_MANIFEST_PROJECTION=PASS')
    print('B368_FACADE_HANDOFF_MANIFEST='+digest(hd/'handoff.json'))
    print('B368_FACADE_HANDOFF_DESCRIPTOR='+NEW_DESCRIPTOR)
    for r in (src,recv):assert git(r,'rev-parse','HEAD','HEAD^{tree}').decode().split()==[C,T] and not git(r,'status','--porcelain=v1','--untracked-files=all')


if __name__=='__main__':
    assert __debug__ and len(sys.argv)==3 and sys.argv[1] in ('acquire','acquire-x64','offline')
    p=Path(sys.argv[2]); mode=sys.argv[1]
    if mode=='acquire-x64': acquire(p/'x64','x64',p/'src')
    elif mode=='acquire': acquire(p)
    else: offline(p)
