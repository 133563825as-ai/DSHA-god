"""Insert finite console labels into an already pinned route response, for diagnostics only."""
import json
import re

KEYS = ('DELIVERY_FULFILLED','MODULE_FACTORY','MODULE_APPLY_DESKTOP_PRESENT','MODULE_APPLY_DESKTOP_ABSENT',
        'WELCOME_REGISTER_BEGIN','WELCOME_REGISTER_RETURNED','WELCOME_STATE_IDLE','WELCOME_STATE_LOADING',
        'WELCOME_STATE_ACK','WELCOME_STATE_SESSION','WELCOME_STATE_SHOW_CANDIDATE','WELCOME_STATE_OTHER')

# The listener is private to this diagnostic document. It never changes the registry.
REGISTRY_PROBE = r''' const sampleWelcomeRegistry = phase => {
    try {
      const key = "settings.onboarding";
      const raw = observedWelcomeRegistry.entries(key);
      const winners = observedWelcomeRegistry.entriesOfSlot(key);
      if (!Array.isArray(raw) || !Array.isArray(winners) || raw.length > 256 || winners.length > 256) throw new Error();
      const hasId = entry => entry.options.id === "welcome-notice";
      const exact = entry => hasId(entry) && entry.component === WelcomeNotice;
      const flags = [raw.some(hasId), raw.some(exact), winners.some(hasId), winners.some(exact)];
      console.info("DSHA_WEB_REGISTRY="+phase+":"+flags.map(Number).join(""));
    } catch (_) { try { console.info("DSHA_WEB_REGISTRY="+phase+":UNAVAILABLE"); } catch (_) {} }
  };
  try {
    sampleWelcomeRegistry("REGISTERED");
    globalThis.addEventListener("dsha-private-welcome-registry-sample", () => sampleWelcomeRegistry("WAIT_REJECTED"), {once:true});
  } catch (_) {}
'''
REGISTRY_AT_FAILURE = b'''   try {
     await page.locator('html').evaluate(() => {
       globalThis.dispatchEvent(new Event('dsha-private-welcome-registry-sample'));
     }, undefined, {timeout:1000});
   } catch (_) {}
'''

INJECT = r'''  const logWelcomeStage = statement => `try { console.info("DSHA_WEB_MODULE="+(${statement})); } catch (_) {}`;
  const rewriteWelcome = input => {
    const points = [
      ['const WELCOME_NOTICE_ACK_FIELD = "welcomeNoticeVersion";', '"MODULE_FACTORY"', false],
      ['if (!("dshDesktop" in globalThis)) ctx.slots.inject("settings.onboarding", () => ctx.slots.register({\n', '"dshDesktop" in globalThis ? "MODULE_APPLY_DESKTOP_PRESENT" : "MODULE_APPLY_DESKTOP_ABSENT"', false],
      ['const state = useWelcome((snapshot) => snapshot);', 'state.sessionOnly === true ? "WELCOME_STATE_SESSION" : state.acknowledged === true ? "WELCOME_STATE_ACK" : state.status === "idle" ? "WELCOME_STATE_IDLE" : state.status === "loading" ? "WELCOME_STATE_LOADING" : ["ready", "error", "saving"].includes(state.status) ? "WELCOME_STATE_SHOW_CANDIDATE" : "WELCOME_STATE_OTHER"', true],
    ];
    let result=input;
    for (const [anchor,term,after] of points) {
      assert.equal(result.split(anchor).length,2,'diagnostic module anchor must be unique');
      const mark=logWelcomeStage(term);
      result=result.replace(anchor,()=>after?anchor+'\n'+mark:mark+'\n'+anchor);
    }
    const original = 'if (!("dshDesktop" in globalThis)) ctx.slots.inject("settings.onboarding", () => ctx.slots.register({\n'
      +'\t\t\t\tname: "settings.onboarding",\n\t\t\t\tid: "welcome-notice",\n\t\t\t\torder: -100,\n\t\t\t\tinject: welcomeInjected\n\t\t\t}, WelcomeNotice));';
    assert.equal(result.split(original).length,2,'diagnostic registration anchor must be unique');
    const observed=original.replace('() => ctx.slots.register({','() => { '
      + logWelcomeStage('"WELCOME_REGISTER_BEGIN"')+' const observedWelcomeRegistry=ctx.slots; const observedWelcomeResult=observedWelcomeRegistry.register({')
      .replace('}, WelcomeNotice));','}, WelcomeNotice); '+logWelcomeStage('"WELCOME_REGISTER_RETURNED"')
        +@REGISTRY_PROBE@+' return observedWelcomeResult; });');
    return result.replace(original,()=>observed);
  };
'''.replace('@REGISTRY_PROBE@',json.dumps(REGISTRY_PROBE))

ROUTE = r'''     const bodyWithObservations = source.replace(servedCanonical,()=>rewriteWelcome(servedPatched));
     new Function(bodyWithObservations);
     patched++;
     const fulfilled = await route.fulfill({response,body:bodyWithObservations});
     console.log('DSHA_WEB_MODULE=DELIVERY_FULFILLED');
     return fulfilled;
'''
CONSOLE = r'''  page.on('console', message => {
    const tag=message.text();
    if (/^DSHA_WEB_MODULE=(?:MODULE_FACTORY|MODULE_APPLY_DESKTOP_(?:PRESENT|ABSENT)|WELCOME_REGISTER_(?:BEGIN|RETURNED)|WELCOME_STATE_(?:IDLE|LOADING|ACK|SESSION|SHOW_CANDIDATE|OTHER))$/.test(tag)
        || /^DSHA_WEB_REGISTRY=(?:REGISTERED|WAIT_REJECTED):(?:UNAVAILABLE|[01]{4})$/.test(tag)) console.log(tag);
  });
'''


def shape(log):
    prefix=b'DSHA_WEB_MODULE='
    rows=[row[len(prefix):] for row in log.splitlines() if row.startswith(prefix)]
    assert len(rows)<=4096
    fixed={k.encode('ascii') for k in KEYS}
    assert all(row in fixed for row in rows)
    return 'B368_WEB_READY_MODULE_SHAPE='+''.join('1' if k.encode('ascii') in rows else '0' for k in KEYS)


def registry(log, last):
    prefix=b'DSHA_WEB_REGISTRY='
    rows=[row[len(prefix):] for row in log.splitlines() if row.startswith(prefix)]
    assert len(rows)<=64
    state={b'REGISTERED':set(),b'WAIT_REJECTED':set()}
    for row in rows:
        phase,value=row.split(b':',1)
        assert phase in state and (value==b'UNAVAILABLE' or re.fullmatch(rb'[01]{4}',value))
        if value!=b'UNAVAILABLE':
            a,b,c,d=value
            assert (b==48 or a==49) and (c==48 or a==49) and (d==48 or (b==49 and c==49))
        state[phase].add(value)
    if state[b'WAIT_REJECTED']:
        assert last=='NAVIGATED' and state[b'REGISTERED']
    def summarize(values):
        return 'NONE' if not values else next(iter(values)).decode('ascii') if len(values)==1 else 'MIXED'
    return 'B368_WEB_READY_REGISTRY='+':'.join(summarize(v) for v in state.values())
