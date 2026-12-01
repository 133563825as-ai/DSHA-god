"""Load a pinned settings shell and report only fixed diagnostic stages."""
import re

SHELL_SETUP = r''' const shellSource = fs.readFileSync(path.join(runtime,'node_modules/@deepseek-ai/dsh-client-ui-settings-general/lib/client.js'),'utf8');
 assert.equal(createHash('sha256').update(shellSource).digest('hex'), '91f464ea8a6193df07c72aa359c3fa6f167a5420aadaccbd7d93b880e2c3149e');
 const shellCanonical = comboSource(shellSource);
 const shellMark = expr => `try { console.info("DSHA_WEB_SHELL="+(${expr})); } catch (_) {}`;
 const shellPoints = [
   ['function SettingsRoot(props) {', shellMark('"ROOT"'), 'after'],
   ['const onboardingStep = requestedOnboarding !== void 0 ? onboardingSteps.find((step) => step.id === requestedOnboarding) : onboardingActive ? onboardingSteps.find((step) => !completedOnboarding.has(step.id)) : void 0;',
     shellMark('onboardingStep === void 0 ? "SELECT_NONE" : onboardingStep.id === "welcome-notice" ? "SELECT_WELCOME" : "SELECT_OTHER"'), 'after'],
 ];
 let shellPatched = shellCanonical;
 for (const [anchor, mark, side] of shellPoints) {
   assert.equal(shellPatched.split(anchor).length, 2, 'shell diagnostic anchor must be unique');
   shellPatched = shellPatched.replace(anchor, () => side === 'after' ? anchor+'\n'+mark+'\n' : mark+'\n'+anchor);
 }
 const gateAnchor = 'return state.phase === "ready" && (main === void 0 || main.blank);';
 assert.equal(shellPatched.split(gateAnchor).length, 2, 'shell gate anchor must be unique');
 shellPatched = shellPatched.replace(gateAnchor, () => {
   const gateMark = shellMark('state.phase !== "ready" ? "GATE_NOT_READY" : main === void 0 ? "GATE_NO_MAIN" : shellGatePassed ? "GATE_BLANK" : "GATE_NONBLANK"');
   return 'const shellGatePassed = '+gateAnchor.slice(7)+'\n'+gateMark+'\nreturn shellGatePassed;';
 });
 const renderAnchor = 'onboardingStep !== void 0 && renderSlot("settings.onboarding", {';
 assert.equal(shellPatched.split(renderAnchor).length, 2, 'shell render anchor must be unique');
 shellPatched = shellPatched.replace(renderAnchor, () => 'onboardingStep !== void 0 && ((() => {'
   + shellMark('onboardingStep.id === "welcome-notice" ? "RENDER_WELCOME" : "RENDER_OTHER"')
   + '})(), undefined) === undefined && renderSlot("settings.onboarding", {');
'''
SHELL_ROUTE = r'''    let source=await response.text();
    const shellMatched=source.includes(shellCanonical);
    if(shellMatched){
      assert.equal(source.split(shellCanonical).length,2,'served shell must be unique');
      source=source.replace(shellCanonical,()=>shellPatched);
    }
'''
SHELL_RETURN = r'''    if(shellMatched){
      new Function(source);
      const fulfilled=await route.fulfill({response,body:source});
      console.log('DSHA_WEB_SHELL=RESPONSE_FULFILLED');
      return fulfilled;
    }
    return route.fulfill({response});
'''
SHELL_LISTENER = r'''  page.on('console', message => {
     if (message.type() === 'info' && /^DSHA_WEB_SHELL=(?:ROOT|GATE_(?:NOT_READY|NO_MAIN|BLANK|NONBLANK)|SELECT_(?:NONE|WELCOME|OTHER)|RENDER_(?:WELCOME|OTHER))$/.test(message.text())) console.log(message.text());
   });
'''


def instrument_shell(data):
    pairs = (
        (b' let patched=0,heldMutation=false,releaseMutation;\n', SHELL_SETUP.encode() + b' let patched=0,heldMutation=false,releaseMutation;\n'),
        (b'\n   const response=await route.fetch();const source=await response.text();\n', b'\n   const response=await route.fetch();\n' + SHELL_ROUTE.encode()),
        (b"\n     console.log('DSHA_WEB_MODULE=DELIVERY_FULFILLED');\n", b"\n     if(shellMatched) console.log('DSHA_WEB_SHELL=RESPONSE_FULFILLED');\n     console.log('DSHA_WEB_MODULE=DELIVERY_FULFILLED');\n"),
        (b'\n   return route.fulfill({response});\n', b'\n' + SHELL_RETURN.encode()),
        (b" await page.addInitScript({content:'window.__DSHA_NATIVE_PLUGINS__=true;'});\n", SHELL_LISTENER.encode() + b" await page.addInitScript({content:'window.__DSHA_NATIVE_PLUGINS__=true;'});\n"),
    )
    out = data
    for old, new in pairs:
        assert out.count(old) == 1
        out = out.replace(old, new)
    restored = out
    for old, new in reversed(pairs):
        assert restored.count(new) == 1
        restored = restored.replace(new, old)
    assert restored == data
    return out


KEYS = ('RESPONSE_FULFILLED', 'ROOT', 'GATE_NOT_READY', 'GATE_NO_MAIN', 'GATE_BLANK',
        'GATE_NONBLANK', 'SELECT_NONE', 'SELECT_WELCOME', 'SELECT_OTHER', 'RENDER_WELCOME', 'RENDER_OTHER')


def summarize(log):
    rows = [row for row in log.splitlines() if row.startswith(b'DSHA_WEB_SHELL=')]
    assert len(rows) <= 4096
    values = set()
    for row in rows:
        m = re.fullmatch(rb'DSHA_WEB_SHELL=([A-Z_]{1,32})', row)
        assert m and m[1].decode('ascii') in KEYS
        values.add(m[1].decode('ascii'))
    assert not values - {'RESPONSE_FULFILLED', 'ROOT'} or 'ROOT' in values
    for suffix in ('WELCOME', 'OTHER'):
        assert 'RENDER_' + suffix not in values or 'SELECT_' + suffix in values
    return 'B368_WEB_READY_SHELL=' + ''.join(str(int(k in values)) for k in KEYS)
