"""Observe the existing event handshake and first list pull; no new requests."""
import json

KEYS = ('EVENT_OPEN', 'EVENT_READY', 'CONNECTED', 'LIST_START', 'HTTP_SENT', 'HTTP_OK', 'HTTP_ERROR',
        'HTTP_FAILED', 'RPC_OK', 'RPC_ERROR', 'RPC_THROW', 'STALE', 'LIST_READY', 'GATEWAY_SERVED', 'CONTROLLER_SERVED')
PATCHES = {
    '@deepseek-ai/dsh-api-gateway/lib/client.browser.js': (
        '97aab2a5482b8f8b3c30092e54750427adb07828ee2c985a038a4534da29c779',
        [('const source = this.openStream(REMOTE_EVENT_STREAM_ENDPOINT, REMOTE_EVENT_STREAM_PAYLOAD, generationSignal);', 'before', 'EVENT_OPEN'),
         ('ready(opening.host);', 'before', 'EVENT_READY')]),
    '@deepseek-ai/dsh-api-session-controller/lib/client.js': (
        '13a1b441f7fe7fa7698a3352b1904e5645fd844e6f63a7c1c5fcef415cfcae4c',
        [('sessions.handleConnected();', 'before', 'CONNECTED'),
         ('const result = await this.remote.session.list({});\n\t\t\t\t\t\tif (this.listMutations !== mutations) return;', 'list', 'LIST_START'),
         ('this.listPhase = "ready";', 'after', 'LIST_READY'),
         ('if (!(0, _deepseek_ai_dsh_api_gateway_client.isRemoteFailure)(error)) throw error;\n\t\t\t\t\t\tif (this.listMutations !== mutations) return;', 'before', 'RPC_THROW')]),
}

SETUP = r''' const syncMark = key => 'try { console.info("DSHA_WEB_SYNC="+'+key+'); } catch (_) {}';
 const syncSources = Object.entries(@PATCHES@).map(([file,[pin,points]]) => {
   const original = fs.readFileSync(path.join(runtime,'node_modules',file),'utf8');
   assert.equal(createHash('sha256').update(original).digest('hex'),pin);
   const canonical = comboSource(original);
   let changed = canonical;
   for (const [key,where,tag] of points) {
     assert.equal(changed.split(key).length,2,'sync diagnostic anchor must be unique');
     const mark = syncMark(JSON.stringify(tag));
     changed = changed.replace(key,()=> {
       if (where === 'list') {
         const n=key.indexOf('\n');
         return mark+'\n'+key.slice(0,n)+'\n'+syncMark('result.ok ? "RPC_OK" : "RPC_ERROR"')
           +'\nif (this.listMutations !== mutations) { '+syncMark('"STALE"')+' return; }';
       }
       return where === 'before' ? mark+'\n'+key : key+'\n'+mark;
     });
   }
   return [canonical,changed,file.includes('/dsh-api-gateway/')?'GATEWAY_SERVED':'CONTROLLER_SERVED'];
 });
'''.replace('@PATCHES@', json.dumps(PATCHES))
ROUTE = r'''    const syncServed=[];
    for (const [canonical,changed,label] of syncSources) {
      if (!source.includes(canonical)) continue;
      assert.equal(source.split(canonical).length,2,'served sync module must be unique');
      source=source.replace(canonical,()=>changed);
      syncServed.push(label);
    }
'''
LISTEN = r'''  const isSessionList = request => {
     try { const u=new URL(request.url()); return request.method()==='POST' && u.origin===origin && u.pathname==='/api/session/list'; } catch (_) { return false; }
   };
   page.on('request', request => { if(isSessionList(request)) console.log('DSHA_WEB_SYNC=HTTP_SENT'); });
   page.on('response', response => {
     if(isSessionList(response.request())) console.log('DSHA_WEB_SYNC='+(response.ok()?'HTTP_OK':'HTTP_ERROR'));
   });
   page.on('requestfailed', request => { if(isSessionList(request)) console.log('DSHA_WEB_SYNC=HTTP_FAILED'); });
   page.on('console', message => {
     if(message.type()==='info' && /^DSHA_WEB_SYNC=(?:EVENT_OPEN|EVENT_READY|CONNECTED|LIST_START|RPC_OK|RPC_ERROR|RPC_THROW|STALE|LIST_READY)$/.test(message.text())) console.log(message.text());
   });
'''


def instrument(data):
    setup = b' const shellSource = '
    route = b'    let source=await response.text();\n'
    returned = b'    if(shellMatched){\n      new Function(source);\n'
    before = b" await page.addInitScript({content:'window.__DSHA_NATIVE_PLUGINS__=true;'});\n"
    report = b"      for (const label of syncServed) console.log('DSHA_WEB_SYNC='+label);\n"
    shell = b"      console.log('DSHA_WEB_SHELL=RESPONSE_FULFILLED');\n"
    combined = b"     console.log('DSHA_WEB_MODULE=DELIVERY_FULFILLED');\n"
    pairs = ((setup, SETUP.encode()+setup), (route, route+ROUTE.encode()),
             (returned, b'    if(shellMatched||syncServed.length){\n      new Function(source);\n'),
             (b'\n'+shell, b'\n'+report+b"      if(shellMatched) console.log('DSHA_WEB_SHELL=RESPONSE_FULFILLED');\n"),
             (b'\n'+combined, b'\n'+report+combined), (before, LISTEN.encode()+before))
    out = data
    for old, new in pairs:
        assert out.count(old) == 1
        out = out.replace(old, new)
    check = out
    for old, new in reversed(pairs):
        assert check.count(new) == 1
        check = check.replace(new, old)
    assert check == data
    return out


def summarize(log):
    prefix = b'DSHA_WEB_SYNC='
    rows = [x[len(prefix):] for x in log.splitlines() if x.startswith(prefix)]
    allowed = {k.encode() for k in KEYS}
    assert len(rows) <= 4096 and all(x in allowed for x in rows)
    seen = set(rows)
    assert b'LIST_READY' not in seen or b'RPC_OK' in seen
    return 'B368_WEB_READY_SYNC=' + ''.join(str(int(k.encode() in seen)) for k in KEYS)
