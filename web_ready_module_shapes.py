"""Insert finite console labels into an already pinned route response, for diagnostics only."""
import re

KEYS = ('DELIVERY_FULFILLED','MODULE_FACTORY','MODULE_APPLY_DESKTOP_PRESENT','MODULE_APPLY_DESKTOP_ABSENT',
        'WELCOME_REGISTER_BEGIN','WELCOME_REGISTER_RETURNED','WELCOME_STATE_IDLE','WELCOME_STATE_LOADING',
        'WELCOME_STATE_ACK','WELCOME_STATE_SESSION','WELCOME_STATE_SHOW_CANDIDATE','WELCOME_STATE_OTHER')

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
      + logWelcomeStage('"WELCOME_REGISTER_BEGIN"')+' const observedWelcomeResult=ctx.slots.register({')
      .replace('}, WelcomeNotice));','}, WelcomeNotice); '+logWelcomeStage('"WELCOME_REGISTER_RETURNED"')+' return observedWelcomeResult; });');
    return result.replace(original,()=>observed);
  };
'''

ROUTE = r'''     const bodyWithObservations = source.replace(servedCanonical,()=>rewriteWelcome(servedPatched));
     new Function(bodyWithObservations);
     patched++;
     const fulfilled = await route.fulfill({response,body:bodyWithObservations});
     console.log('DSHA_WEB_MODULE=DELIVERY_FULFILLED');
     return fulfilled;
'''
CONSOLE = r'''  page.on('console', message => {
    const tag=message.text();
    if (/^DSHA_WEB_MODULE=(?:MODULE_FACTORY|MODULE_APPLY_DESKTOP_(?:PRESENT|ABSENT)|WELCOME_REGISTER_(?:BEGIN|RETURNED)|WELCOME_STATE_(?:IDLE|LOADING|ACK|SESSION|SHOW_CANDIDATE|OTHER))$/.test(tag)) console.log(tag);
  });
'''


def shape(log):
    prefix=b'DSHA_WEB_MODULE='
    rows=[row[len(prefix):] for row in log.splitlines() if row.startswith(prefix)]
    assert len(rows)<=4096
    fixed={k.encode('ascii') for k in KEYS}
    assert all(row in fixed for row in rows)
    return 'B368_WEB_READY_MODULE_SHAPE='+''.join('1' if k.encode('ascii') in rows else '0' for k in KEYS)
