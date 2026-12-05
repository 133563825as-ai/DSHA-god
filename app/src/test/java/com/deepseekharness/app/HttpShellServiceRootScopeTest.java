package com.deepseekharness.app;

import static org.junit.Assert.*;

import android.content.Context;
import com.deepseekharness.app.core.ConfigStore;
import com.deepseekharness.app.core.DeviceGrants;
import com.deepseekharness.app.util.RootRequestWire;
import com.deepseekharness.app.util.WebLifecycle;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.lang.reflect.*;
import java.util.ArrayList;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

/** 内存帧及生产取消/生命周期接线；不启动监听、不申请 Root、不执行设备命令。 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34, manifest = Config.NONE, application = HttpShellServiceRootScopeTest.App.class)
public final class HttpShellServiceRootScopeTest {
  public static final class App extends DshaApp {
    @Override
    public void onCreate() {}
  }

  private Context context;
  private ConfigStore config;
  private HttpShellService service;
  private final ArrayList<Object> runs = new ArrayList<>();
  private Field coordinatorSlot, expansionSlot;
  private Object previousCoordinator, previousExpansion;

  @Before
  public void prepare() throws Exception {
    // finishRun 会触及真实屏幕撤销链；隔离进程级 owner，不让测试 App 留给后续用例。
    coordinatorSlot =
        com.deepseekharness.app.control.PhoneControlCoordinator.class.getDeclaredField("instance");
    coordinatorSlot.setAccessible(true);
    previousCoordinator = coordinatorSlot.get(null);
    expansionSlot =
        com.deepseekharness.app.control.OwnedScreenOverlay.class.getDeclaredField(
            "expansionListener");
    expansionSlot.setAccessible(true);
    previousExpansion = expansionSlot.get(null);
    coordinatorSlot.set(null, null);
    context = RuntimeEnvironment.getApplication();
    config = new ConfigStore(context);
    config.setRootShellAllowed(true);
    service = new HttpShellService(context);
  }

  @After
  public void close() throws Exception {
    try {
      for (Object run : runs) {
        ((ExecutorService) field(run, "pool")).shutdownNow();
        ((ExecutorService) field(run, "cancellationPool")).shutdownNow();
      }
      config.setRootShellAllowed(false);
    } finally {
      coordinatorSlot.set(null, previousCoordinator);
      expansionSlot.set(null, previousExpansion);
    }
  }

  private static Object field(Object owner, String name) throws Exception {
    try {
      Field field = owner.getClass().getDeclaredField(name);
      field.setAccessible(true);
      return field.get(owner);
    } catch (NoSuchFieldException missing) {
      throw new AssertionError("ROOT_LIFETIME_FIELD_MISSING: " + name, missing);
    }
  }

  private static Object invoke(Object owner, String name, Object... args) throws Exception {
    Class<?> type = owner instanceof Class ? (Class<?>) owner : owner.getClass();
    for (Method method : type.getDeclaredMethods()) {
      if (method.getName().equals(name) && method.getParameterCount() == args.length) {
        method.setAccessible(true);
        try {
          return method.invoke(owner instanceof Class ? null : owner, args);
        } catch (InvocationTargetException failure) {
          if (failure.getCause() instanceof Exception) throw (Exception) failure.getCause();
          throw new AssertionError(failure.getCause());
        }
      }
    }
    throw new AssertionError("ROOT_LIFETIME_API_MISSING: " + name);
  }

  private Object run(long generation) throws Exception {
    Class<?> type = Class.forName(HttpShellService.class.getName() + "$BridgeRun");
    Constructor<?> constructor = type.getDeclaredConstructor(long.class);
    constructor.setAccessible(true);
    Object result = constructor.newInstance(generation);
    runs.add(result);
    return result;
  }

  private Object request(Object run) throws Exception {
    Class<?> type = Class.forName(HttpShellService.class.getName() + "$RequestScope");
    Constructor<?> constructor =
        type.getDeclaredConstructor(
            run.getClass(), long.class, String.class, long.class, long.class);
    constructor.setAccessible(true);
    return constructor.newInstance(
        run, 0L, "synthetic", new DeviceGrants(context).consentPolicy().revision(), 0L);
  }

  private boolean live(Object scope) throws Exception {
    return (boolean) invoke(ConfigStore.class, "rootScopeCurrent", scope);
  }

  private boolean scopeLive(Object request) {
    try {
      return live(field(request, "rootScope"));
    } catch (Exception failure) {
      throw new AssertionError(failure);
    }
  }

  @Test
  public void cancelCannotReturnBetweenFinalRootCheckAndCommit() throws Exception {
    Object request = request(run(1));
    var checked = new CountDownLatch(1);
    var release = new CountDownLatch(1);
    var attempting = new CountDownLatch(1);
    var finalPhase = new AtomicBoolean();
    var pool = Executors.newFixedThreadPool(2);
    var sink = new ByteArrayOutputStream();
    try {
      var permit = config.captureRootRequest();
      var dispatch =
          pool.submit(
              () ->
                  config.writeRootRequest(
                      sink,
                      new byte[] {1},
                      permit,
                      () -> finalPhase.set(true),
                      () -> {
                        if (finalPhase.get()) {
                          checked.countDown();
                          try {
                            if (!release.await(5, TimeUnit.SECONDS))
                              throw new AssertionError("COMMIT_NOT_RELEASED");
                          } catch (InterruptedException e) {
                            throw new AssertionError(e);
                          }
                        }
                        return true;
                      }));
      assertTrue(checked.await(5, TimeUnit.SECONDS));
      var canceled =
          pool.submit(
              () -> {
                attempting.countDown();
                invoke(service, "cancelScope", request);
                return true;
              });
      assertTrue(attempting.await(5, TimeUnit.SECONDS));
      assertThrows(
          "撤销完成不能跨过正在提交的 Root 临界区",
          TimeoutException.class,
          () -> canceled.get(200, TimeUnit.MILLISECONDS));
      release.countDown();
      assertTrue(dispatch.get(5, TimeUnit.SECONDS));
      assertTrue(canceled.get(5, TimeUnit.SECONDS));
      assertArrayEquals(
          new byte[] {1},
          RootRequestWire.readCommitted(new ByteArrayInputStream(sink.toByteArray())));
    } finally {
      release.countDown();
      pool.shutdown();
      assertTrue(pool.awaitTermination(10, TimeUnit.SECONDS));
    }
  }

  @Test
  public void canceledRequestCannotCommitItsStagedFrame() throws Exception {
    Object request = request(run(1));
    assertTrue(scopeLive(request));
    var sink = new ByteArrayOutputStream();
    assertFalse(
        config.writeRootRequest(
            sink,
            new byte[] {1},
            config.captureRootRequest(),
            () -> {
              try {
                invoke(service, "cancelScope", request);
              } catch (Exception e) {
                throw new AssertionError(e);
              }
            },
            () -> scopeLive(request)));
    assertEquals(5, sink.size());
    assertThrows(
        java.io.EOFException.class,
        () -> RootRequestWire.readCommitted(new ByteArrayInputStream(sink.toByteArray())));
  }

  @Test
  public void cancelingOneRequestLeavesSiblingLive() throws Exception {
    Object run = run(1);
    Object first = request(run), sibling = request(run);
    invoke(service, "cancelScope", first);
    invoke(service, "cancelScope", first);
    assertFalse(scopeLive(first));
    assertTrue(scopeLive(sibling));
  }

  private WebLifecycle web() throws Exception {
    return (WebLifecycle) invoke(ConfigStore.class, "createRootBoundWebLifecycle");
  }

  @Test
  public void generationAndScopeMustBelongToTheSameWebRun() throws Exception {
    WebLifecycle web = web();
    long first = web.beginStart(false, false);
    Object old = invoke(web, "rootScope", first);
    assertTrue(live(old));
    web.finishStart(first);
    web.beginStart(false, false);
    assertNull(invoke(web, "rootScope", first));
    assertFalse(live(old));
    assertTrue(live(invoke(web, "rootScope", web.generation())));
  }

  @Test
  public void productionSessionStateActuallyBindsItsWebLifecycle() throws Exception {
    Object state = new com.deepseekharness.app.core.HarnessSessionState();
    try {
      WebLifecycle web = (WebLifecycle) field(state, "lifecycle");
      assertNotNull(invoke(web, "rootScope"));
      web.beginStart(false, false);
      Object scope = invoke(web, "rootScope");
      assertTrue(live(scope));
      web.beginStop();
      assertFalse(live(scope));
    } finally {
      ((ExecutorService) field(state, "io")).shutdownNow();
    }
  }

  @Test
  public void staleFailureCannotRevokeReplacementWebScope() throws Exception {
    WebLifecycle web = web();
    long first = web.beginStart(false, false);
    web.finishStart(first);
    long second = web.beginStart(false, false);
    Object scope = invoke(web, "rootScope");
    invoke(web, "revokeRootScope", first);
    assertTrue(live(scope));
    invoke(web, "revokeRootScope", second);
    assertFalse(live(scope));
  }

  @Test
  public void webStopAndRestartCannotReviveOldScope() throws Exception {
    WebLifecycle web = web();
    assertFalse(live(invoke(web, "rootScope")));
    web.beginStart(false, false);
    Object old = invoke(web, "rootScope");
    assertTrue(live(old));
    web.finishStart(web.generation());
    long stopping = web.beginStop();
    assertFalse(live(old));
    assertFalse(live(invoke(web, "rootScope")));
    web.beginStop();
    web.finishStop(stopping);
    web.beginStart(false, false);
    assertFalse(live(old));
    assertTrue(live(invoke(web, "rootScope")));
  }

  @Test
  public void rejectedStartDoesNotRevokeCurrentScope() throws Exception {
    WebLifecycle web = web();
    web.beginStart(false, false);
    Object old = invoke(web, "rootScope");
    assertEquals(-1, web.beginStart(false, false));
    assertTrue(live(old));
  }

  @Test
  public void adoptingWebThenStartingAnotherGenerationRevokesOldScope() throws Exception {
    WebLifecycle web = web();
    assertTrue(web.adoptRunning(7));
    Object old = invoke(web, "rootScope");
    assertTrue(live(old));
    web.beginStart(false, false);
    assertFalse(live(old));
    assertTrue(live(invoke(web, "rootScope")));
  }

  private void installRun(Object run) throws Exception {
    Field active = HttpShellService.class.getDeclaredField("activeRun");
    active.setAccessible(true);
    active.set(service, run);
    Field running = HttpShellService.class.getDeclaredField("running");
    running.setAccessible(true);
    running.set(service, true);
  }

  @Test
  public void finishingBridgeRevokesCapturedRequest() throws Exception {
    var lifecycle = (com.deepseekharness.app.util.BridgeLifecycle) staticField("LIFECYCLE");
    long generation = lifecycle.beginStart();
    Object run = run(generation), request = request(run);
    assertTrue(scopeLive(request));
    installRun(run);
    invoke(service, "finishRun", run, null);
    assertFalse(scopeLive(request));
  }

  private static Object staticField(String name) throws Exception {
    Field field = HttpShellService.class.getDeclaredField(name);
    field.setAccessible(true);
    return field.get(null);
  }

  @Test
  public void finalExternalCheckDoesNotWaitForBridgeLifecycleLock() throws Exception {
    Object run = run(1), request = request(run);
    installRun(run);
    assertTrue(new com.deepseekharness.app.extdev.ExternalDeviceHost(context).setEnabled(true));
    Class<?> bridgeRequestType = Class.forName(HttpShellService.class.getName() + "$BridgeRequest");
    Constructor<?> constructor = bridgeRequestType.getDeclaredConstructors()[0];
    constructor.setAccessible(true);
    Object bridgeRequest =
        constructor.newInstance(
            "/app/extdev/operate", "/app/extdev/operate", "", false, null, null, null, request);
    Object host = invoke(service, "externalOperation", bridgeRequest);
    Object lifecycle = staticField("LIFECYCLE");
    var entered = new CountDownLatch(1);
    var release = new CountDownLatch(1);
    var pool = Executors.newFixedThreadPool(2);
    try {
      var holder =
          pool.submit(
              () -> {
                synchronized (lifecycle) {
                  entered.countDown();
                  try {
                    release.await();
                  } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                  }
                }
              });
      assertTrue(entered.await(5, TimeUnit.SECONDS));
      var checking = pool.submit(() -> invoke(host, "dispatchCurrent"));
      assertEquals(Boolean.TRUE, checking.get(2, TimeUnit.SECONDS));
      release.countDown();
      holder.get(5, TimeUnit.SECONDS);
    } finally {
      release.countDown();
      pool.shutdown();
      assertTrue(pool.awaitTermination(10, TimeUnit.SECONDS));
    }
  }
}
