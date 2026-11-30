"""Patch only the verified Gradle ZIP's HTTP component in a new disposable directory."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
DIST = 'b266d5ff6b90eada6dc3b20cb090e3731302e553a27c5d3e4df1f0d76beaff06'
JAR = '6b8e8ed4ca2a4231dc24457579380715b8bea7c6b751d242ae938cba02781f26'
PKG = 'org/gradle/internal/resource/transport/http/'
HTTP = 'gradle-9.3.1/lib/gradle-resources-http-9.3.1.jar'


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def prepare(distribution, java_home, root):
    assert __debug__ and digest(distribution)==DIST
    root.mkdir()
    stage=root/'stage'; stage.mkdir()
    with ZipFile(distribution) as z:
        assert z.testzip() is None
        z.extractall(root)
        if os.name != 'nt':
            entry=z.getinfo('gradle-9.3.1/bin/gradle')
            mode=(entry.external_attr >> 16) & 0o777
            assert entry.create_system==3 and mode & 0o100
            runner=root/entry.filename
            # ZipFile.extractall does not transfer Unix permission bits.
            runner.chmod(mode)
            assert os.access(runner,os.X_OK)
    dist=root/'gradle-9.3.1'; lib=dist/'lib'
    http=root/HTTP; assert digest(http)==JAR
    exe=lambda n: java_home/'bin'/(n+('.exe' if sys.platform=='win32' else ''))
    subprocess.run([exe('javac'),'--release','17','-cp',str(lib/'*'),'-d',stage,
                    HERE/'PatchGradleTransport.java',HERE/'B368WireGuard.java'],check=True,timeout=45)
    with ZipFile(http) as old:
        entry=PKG+'HttpClientConfigurer.class'
        original=stage/'original.class'; original.write_bytes(old.read(entry))
        patched=stage/'patched.class'
        subprocess.run([exe('java'),'-cp',os.pathsep.join(map(str,(stage,lib/'asm-9.9.jar'))),
                        'PatchGradleTransport',original,patched],check=True,timeout=30)
        product=stage/'guarded.jar'
        with ZipFile(product,'x') as new:
            for info in old.infolist():
                assert not info.filename.startswith('META-INF/') or not info.filename.endswith(('.SF','.RSA','.DSA','.EC'))
                new.writestr(info,patched.read_bytes() if info.filename==entry else old.read(info))
            guard=PKG+'B368WireGuard.class'; new.writestr(guard,(stage/guard).read_bytes())
    product.replace(http)
    return dist


if __name__=='__main__':
    assert len(sys.argv)==4
    print(prepare(*map(Path,sys.argv[1:])))
