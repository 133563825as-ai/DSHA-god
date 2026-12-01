"""Produce a diagnostic copy; the frozen candidate and original assertions are not changed."""
import hashlib
import json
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


# Runs only after the original locator rejected, then rethrows that same error.
# Capture semantic indicators and text matches as booleans, never their values.
FAIL_OPEN = b' try {\n'
FAIL_CLOSE = r''' } catch (originalWaitError) {
   try {
     const fixed = await page.locator('html').evaluate(() => {
       const root = document.getElementById('root');
       const text = value => (value || '').replace(/\\s+/g, ' ').trim();
       const visible = element => !!element && element.getClientRects().length > 0
         && getComputedStyle(element).visibility === 'visible'
         && element.getBoundingClientRect().width > 0 && element.getBoundingClientRect().height > 0;
       const dialogs = [...document.querySelectorAll('[role="dialog"], dialog')];
       const buttons = [...document.querySelectorAll('button, [role="button"]')];
       if (dialogs.length > 32 || buttons.length > 256) throw new Error('SHAPE_LIMIT');
       const primary = buttons.filter(b => /^(Continue|继续)$/.test(text(b.getAttribute('aria-label') || b.textContent)));
       const notice = dialogs.filter(d => {
         const title = d.querySelector('h1, h2, h3, [role="heading"]');
         const label = (d.getAttribute('aria-labelledby') || '').split(/\\s+/).slice(0,4)
           .map(id => document.getElementById(id)?.textContent || '').join(' ');
         return /^(Preview Notice|预览版说明)$/.test(text(d.getAttribute('aria-label') || label || title?.textContent));
       });
       return {
         boot: !!document.querySelector('[data-dsh-boot]'),
         overlay: !!root?.querySelector('[data-shell-overlay]'),
         bottom: !!root?.querySelector('[data-shell-bottom]'),
         composer: !!document.querySelector('[data-composer-input]'),
         notice: notice.length !== 0,
         noticeVisible: notice.some(visible),
         action: primary.length !== 0,
         actionVisible: primary.some(visible),
       };
     }, undefined, {timeout:1000});
     console.log('DSHA_WEB_READY_FAILURE_SHAPE='+JSON.stringify({
       ...fixed, error: originalWaitError?.name === 'TimeoutError' ? 'TIMEOUT' : 'OTHER'
     }));
   } catch (_) { console.log('DSHA_WEB_READY_FAILURE_SHAPE=UNAVAILABLE'); }
   throw originalWaitError;
 }
'''.encode('utf8')
SHAPE_KEYS = ('boot','overlay','bottom','composer','notice','noticeVisible','action','actionVisible')

UNSET_ANCHOR = b"await rpc('settings/mutate',{ns:notice.ns,ops:[{op:'unset',path:['welcomeNoticeVersion']}],expectedRevision:after.revision});"
ACK_HELPER = b''' const sampleNoticeAck = async () => {
   try {
     const id = randomUUID();
     const response = await fetch(origin+'/api/settings/describe', {
       method:'POST', headers:{Cookie:cookie,Origin:origin,'Content-Type':'application/json'},
       body:JSON.stringify({type:'client-request',rpcId:id,method:'settings/describe',payload:{args:{}}}),
       redirect:'error', signal:AbortSignal.timeout(1000)
     });
     if (response.status !== 200) return 'UNAVAILABLE';
     const envelope = await response.json();
     if (envelope.rpcId !== id || envelope.result?.ok !== true) return 'UNAVAILABLE';
     const item = envelope.result.value.namespaces.find(row => row.ns === 'ui-settings-general');
     if (!item || !item.value || typeof item.value !== 'object' || Array.isArray(item.value)) return 'UNAVAILABLE';
     if (!Object.hasOwn(item.value, 'welcomeNoticeVersion')) return 'MISSING';
     return item.value.welcomeNoticeVersion === '2026-09-28.1' ? 'SAME' : 'DIFFERENT';
   } catch (_) { return 'UNAVAILABLE'; }
 };
 console.log('DSHA_WEB_READY_ACK_AFTER_UNSET='+await sampleNoticeAck());
'''
ACK_AT_FAILURE = b"   console.log('DSHA_WEB_READY_ACK_AT_FAILURE='+await sampleNoticeAck());\n"


def instrument(data):
    assert __debug__ and hashlib.sha256(data).hexdigest() == PIN
    lines = data.splitlines(keepends=True)
    for i, anchor in ANCHORS.items():
        assert lines[i-1].strip().startswith(anchor) and lines[i-1].endswith(b'\n')
    assert lines[78].strip()==ANCHORS[79] and lines[37].strip()==UNSET_ANCHOR
    throw = b'   throw originalWaitError;\n'
    assert FAIL_CLOSE.count(throw)==1
    close = FAIL_CLOSE.replace(throw,ACK_AT_FAILURE+throw)
    out = b''.join(
        FAIL_OPEN+line+close+checkpoint(POINTS[i]) if i==79 else
        line+ACK_HELPER if i==38 else line+checkpoint(POINTS[i]) if i in POINTS else line
        for i,line in enumerate(lines,1))
    wrapped = FAIL_OPEN+lines[78]+close
    assert out.count(wrapped)==1 and out.count(ACK_HELPER)==1
    original = out.replace(wrapped,lines[78]).replace(ACK_HELPER,b'')
    for mark in POINTS.values():
        marker = checkpoint(mark)
        assert original.count(marker) == 1
        original = original.replace(marker,b'')
    assert original == data
    return out


def with_module_observations(data):
    from web_ready_module_shapes import CONSOLE, INJECT, REGISTRY_AT_FAILURE, ROUTE
    original = instrument(data)
    hold = b' let patched=0,heldMutation=false,releaseMutation;\n'
    route = b'    patched++;return route.fulfill({response,body});\n'
    before = b" await page.addInitScript({content:'window.__DSHA_NATIVE_PLUGINS__=true;'});\n"
    pairs = [(hold,INJECT.encode('utf8')+hold),(route,ROUTE.encode('utf8')),
             (before,CONSOLE.encode('utf8')+before),
             (ACK_AT_FAILURE,REGISTRY_AT_FAILURE+ACK_AT_FAILURE)]
    updated = original
    for key,value in pairs:
        assert updated.count(key)==1
        updated=updated.replace(key,value)
    reverse=updated
    for key,value in reversed(pairs):
        assert reverse.count(value)==1
        reverse=reverse.replace(value,key)
    assert reverse==original
    return updated


def reached(log, passed):
    prefix = b'DSHA_WEB_READY_STEP='
    seen = [row[len(prefix):] for row in log.splitlines() if row.startswith(prefix)]
    expected = tuple(k.encode('ascii') for k in POINTS.values())
    assert tuple(seen) == expected[:len(seen)]
    assert not passed or len(seen) == len(expected)
    return seen[-1].decode('ascii') if seen else 'NONE'


def failure_shape(log, last):
    prefix = b'DSHA_WEB_READY_FAILURE_SHAPE='
    seen = [row[len(prefix):] for row in log.splitlines() if row.startswith(prefix)]
    assert len(seen)<=1
    if not seen:
        return None
    assert last=='NAVIGATED' and len(seen[0])<=300
    if seen[0]==b'UNAVAILABLE':
        return 'UNAVAILABLE'
    def unique(pairs):
        value = dict(pairs)
        assert len(pairs)==len(value)
        return value
    row=json.loads(seen[0],object_pairs_hook=unique)
    assert type(row) is dict and row.keys()==set(SHAPE_KEYS)|{'error'}
    assert row['error'] in ('TIMEOUT','OTHER') and all(type(row[key]) is bool for key in SHAPE_KEYS)
    assert not row['noticeVisible'] or row['notice']
    assert not row['actionVisible'] or row['action']
    return row['error']+':'+''.join('1' if row[k] else '0' for k in SHAPE_KEYS)


def ack_markers(log, last, shape):
    allowed = {b'SAME', b'DIFFERENT', b'MISSING', b'UNAVAILABLE'}
    prefix = b'DSHA_WEB_READY_ACK_'
    seen = [row[len(prefix):] for row in log.splitlines() if row.startswith(prefix)]
    values = {}
    for row in seen:
        key, sep, value = row.partition(b'=')
        assert sep and key in {b'AFTER_UNSET', b'AT_FAILURE'} and key not in values and value in allowed
        values[key] = value
    if last!='NONE':
        assert b'AFTER_UNSET' in values
    if b'AT_FAILURE' in values:
        assert list(values)==[b'AFTER_UNSET', b'AT_FAILURE'] and last=='NAVIGATED' and shape is not None
    return ['B368_WEB_READY_ACK_'+key.decode('ascii')+'='+value.decode('ascii') for key,value in values.items()]


def main():
    assert len(sys.argv)==3
    src,dst=map(Path,sys.argv[1:])
    assert src.is_file() and not src.is_symlink() and src.name=='test-web-ready-host.mjs'
    from web_ready_shell import instrument_shell
    from web_ready_session_sync import instrument as instrument_sync
    content=instrument_sync(instrument_shell(with_module_observations(src.read_bytes())))
    # The caller binds this private copy at the original path in a private mount namespace.
    # Running it from another directory would change import.meta paths and test inputs.
    with dst.open('xb') as f:
        f.write(content)
    print(hashlib.sha256(content).hexdigest())


if __name__=='__main__':
    main()
