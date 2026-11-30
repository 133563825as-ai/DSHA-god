"""Produce a diagnostic copy; the frozen candidate and original assertions are not changed."""
import hashlib
import sys
from pathlib import Path

PIN = '21f11615f38f9b9a4dedb3c9337050babd827eb6c8ffe5b16fec1b14eee0df1b'
# Insert a synchronous fixed log after each existing operation, never before its assertion.
POINTS = {
    77: 'NAVIGATED', 79: 'WELCOME_VISIBLE', 80: 'OVERLAY_MOUNTED', 81: 'BOOT_GONE',
    82: 'PATCH_COUNT_OK', 84: 'LATE_SCRIPT_RETURNED', 85: 'READY_RECEIVED',
    86: 'WELCOME_CLICK_RETURNED', 88: 'HOST_REPLY_HELD',
}
ANCHORS = {
    77: b'await page.goto(auth);', 79: b'await enter.waitFor({timeout:45000});',
    80: b"await page.waitForFunction(()=>!!document.querySelector('#root [data-shell-overlay]'));",
    81: b"await page.waitForFunction(()=>!document.querySelector('[data-dsh-boot]'));",
    82: b"assert.equal(patched,1,'production notice recipe served to actual client');",
    84: b'await page.addScriptTag({content:',
    85: b"assert(reports.some(row=>row.type==='ready'),'mounted first notice must report ready');",
    86: b'await enter.click();', 88: b"assert(heldMutation,'actual mutate response is still held after Host persisted/pushed');",
}


def checkpoint(name):
    return b" console.log('DSHA_WEB_READY_STEP=" + name.encode('ascii') + b"');\n"


def instrument(data):
    assert __debug__ and hashlib.sha256(data).hexdigest() == PIN
    lines = data.splitlines(keepends=True)
    for i, anchor in ANCHORS.items():
        assert lines[i-1].strip().startswith(anchor) and lines[i-1].endswith(b'\n')
    out = b''.join(line+checkpoint(POINTS[i]) if i in POINTS else line for i,line in enumerate(lines,1))
    original = out
    for mark in POINTS.values():
        marker = checkpoint(mark)
        assert original.count(marker) == 1
        original = original.replace(marker,b'')
    assert original == data
    return out


def reached(log, passed):
    prefix = b'DSHA_WEB_READY_STEP='
    seen = [row[len(prefix):] for row in log.splitlines() if row.startswith(prefix)]
    expected = tuple(k.encode('ascii') for k in POINTS.values())
    assert tuple(seen) == expected[:len(seen)]
    assert not passed or len(seen) == len(expected)
    return seen[-1].decode('ascii') if seen else 'NONE'


def main():
    assert len(sys.argv)==3
    src,dst=map(Path,sys.argv[1:])
    assert src.is_file() and not src.is_symlink() and src.name=='test-web-ready-host.mjs'
    content=instrument(src.read_bytes())
    # The caller binds this private copy at the original path in a private mount namespace.
    # Running it from another directory would change import.meta paths and test inputs.
    with dst.open('xb') as f:
        f.write(content)
    print(hashlib.sha256(content).hexdigest())


if __name__=='__main__':
    main()
