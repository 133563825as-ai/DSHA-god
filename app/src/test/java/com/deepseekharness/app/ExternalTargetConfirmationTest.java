package com.deepseekharness.app;

import static org.junit.Assert.*;

import android.app.Application;
import android.content.Context;
import android.content.ContextWrapper;
import android.content.SharedPreferences;
import com.deepseekharness.app.extdev.ExternalDeviceHost;
import com.deepseekharness.app.util.ExternalTargetBinding;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.concurrent.atomic.AtomicBoolean;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

@RunWith(com.deepseekharness.app.core.PluginRepositoryQueryLifecycleTest.NoApkRunner.class)
@Config(sdk = 34, manifest = Config.NONE, application = Application.class)
public final class ExternalTargetConfirmationTest {
  private Context app;
  private SharedPreferences prefs;
  private ExternalDeviceHost settings;
  private final AtomicBoolean requestLive = new AtomicBoolean(true);

  @Before
  public void setUp() {
    app = RuntimeEnvironment.getApplication();
    prefs = app.getSharedPreferences("dsha_external_device_grants", Context.MODE_PRIVATE);
    settings = new ExternalDeviceHost(app);
    assertTrue(settings.setEnabled(true));
    bindFixture("first", "first-fingerprint", 7);
  }

  private void bindFixture(String serial, String fingerprint, long epoch) {
    assertTrue(
        prefs
            .edit()
            .putString("target_serial_v1", serial)
            .putString("target_product_v1", "product")
            .putString("target_fingerprint_v1", fingerprint)
            .putLong("target_epoch_v1", epoch)
            .commit());
  }

  private ExternalDeviceHost capture() {
    return new ExternalDeviceHost(app, requestLive::get);
  }

  /** 模拟 commit 已更新进程缓存、但仍在等待磁盘返回；不执行 Root 或外设命令。 */
  private Context blockedWrite(
      java.util.concurrent.CountDownLatch entered, java.util.concurrent.CountDownLatch release) {
    return new ContextWrapper(app) {
      @Override
      public Context getApplicationContext() {
        return this;
      }

      @Override
      public SharedPreferences getSharedPreferences(String name, int mode) {
        return (SharedPreferences)
            Proxy.newProxyInstance(
                SharedPreferences.class.getClassLoader(),
                new Class<?>[] {SharedPreferences.class},
                (self, method, args) -> {
                  if (!method.getName().equals("edit")) return method.invoke(prefs, args);
                  SharedPreferences.Editor editor = prefs.edit();
                  return Proxy.newProxyInstance(
                      SharedPreferences.Editor.class.getClassLoader(),
                      new Class<?>[] {SharedPreferences.Editor.class},
                      (editing, operation, values) -> {
                        if (operation.getName().equals("commit")) {
                          editor.apply();
                          entered.countDown();
                          if (!release.await(10, java.util.concurrent.TimeUnit.SECONDS))
                            throw new IllegalStateException("TEST_SAVE_NOT_RELEASED");
                          return true;
                        }
                        Object result = operation.invoke(editor, values);
                        return result == editor ? editing : result;
                      });
                });
      }
    };
  }

  @Test
  public void pendingTargetSaveCannotHoldRootRevocationBehindItsDiskWait() throws Exception {
    var config = new com.deepseekharness.app.core.ConfigStore(app);
    config.setRootShellAllowed(true);
    var host = capture();
    var entered = new java.util.concurrent.CountDownLatch(1);
    var release = new java.util.concurrent.CountDownLatch(1);
    var slow = new ExternalDeviceHost(blockedWrite(entered, release));
    var pool = java.util.concurrent.Executors.newFixedThreadPool(3);
    try {
      var saving = pool.submit(() -> slow.setEnabled(true));
      assertTrue(entered.await(5, java.util.concurrent.TimeUnit.SECONDS));
      var permit = config.captureRootRequest();
      var checking = new java.util.concurrent.CountDownLatch(1);
      var dispatch =
          pool.submit(
              () ->
                  config.writeRootRequest(
                      new ByteArrayOutputStream(),
                      new byte[] {1},
                      permit,
                      () -> {},
                      () -> {
                        checking.countDown();
                        return current(host);
                      }));
      assertTrue(checking.await(5, java.util.concurrent.TimeUnit.SECONDS));
      var revoke = pool.submit(() -> config.setRootShellAllowed(false));
      revoke.get(2, java.util.concurrent.TimeUnit.SECONDS);
      assertFalse(dispatch.get(2, java.util.concurrent.TimeUnit.SECONDS));
      release.countDown();
      assertTrue(saving.get(5, java.util.concurrent.TimeUnit.SECONDS));
    } finally {
      release.countDown();
      pool.shutdown();
      assertTrue(pool.awaitTermination(10, java.util.concurrent.TimeUnit.SECONDS));
      config.setRootShellAllowed(false);
    }
  }

  @Test
  public void requestCapturedDuringTargetSaveCannotBecomeLiveAfterSuccess() throws Exception {
    var entered = new java.util.concurrent.CountDownLatch(1);
    var release = new java.util.concurrent.CountDownLatch(1);
    var slow = new ExternalDeviceHost(blockedWrite(entered, release));
    var pool = java.util.concurrent.Executors.newFixedThreadPool(2);
    try {
      var saving = pool.submit(() -> slow.setEnabled(true));
      assertTrue(entered.await(5, java.util.concurrent.TimeUnit.SECONDS));
      var during = pool.submit(this::capture).get(2, java.util.concurrent.TimeUnit.SECONDS);
      assertFalse(current(during));
      release.countDown();
      assertTrue(saving.get(5, java.util.concurrent.TimeUnit.SECONDS));
      assertFalse(current(during));
      assertTrue(current(capture()));
    } finally {
      release.countDown();
      pool.shutdown();
      assertTrue(pool.awaitTermination(10, java.util.concurrent.TimeUnit.SECONDS));
    }
  }

  @Test
  public void targetChangeInvalidatesAlreadyStagedRootPermit() throws Exception {
    var config = new com.deepseekharness.app.core.ConfigStore(app);
    config.setRootShellAllowed(true);
    try {
      var permit = config.captureRootRequest();
      var sink = new ByteArrayOutputStream();
      assertFalse(
          config.writeRootRequest(
              sink,
              new byte[] {1},
              permit,
              () -> assertTrue(settings.setEnabled(false)),
              () -> true));
      assertEquals(5, sink.size()); // 仅暂存帧，没有确认字节。
      assertThrows(
          java.io.EOFException.class,
          () ->
              com.deepseekharness.app.util.RootRequestWire.readCommitted(
                  new java.io.ByteArrayInputStream(sink.toByteArray())));
    } finally {
      config.setRootShellAllowed(false);
    }
  }

  private boolean current(ExternalDeviceHost host) {
    try {
      Method method = ExternalDeviceHost.class.getDeclaredMethod("dispatchCurrent");
      method.setAccessible(true);
      return (boolean) method.invoke(host);
    } catch (ReflectiveOperationException e) {
      throw new AssertionError(e);
    }
  }

  private void assertNoRequestBytes(ExternalDeviceHost host) throws Exception {
    var sink = new ByteArrayOutputStream();
    assertFalse(RootShell.writeExternalRequest(sink, new byte[] {1}, () -> current(host)));
    assertEquals(0, sink.size());
    IOException refusal =
        assertThrows(IOException.class, () -> host.operate("reboot", "", "system", true));
    assertEquals("EXTERNAL_AUTHORITY_CHANGED_BEFORE_DISPATCH", refusal.getMessage());
  }

  @Test
  public void unchangedTargetCanHandOverOnlyTheCapturedCommand() throws Exception {
    var host = capture();
    ExternalTargetBinding target = host.confirmationTarget();
    assertEquals("first", target.serial);
    var sink = new ByteArrayOutputStream();
    byte[] payload = target.serial.getBytes(java.nio.charset.StandardCharsets.UTF_8);
    assertTrue(RootShell.writeExternalRequest(sink, payload, () -> current(host)));
    assertArrayEquals(payload, sink.toByteArray());
  }

  @Test
  public void confirmedFirstNeverDispatchesToReplacementOrChangedIdentity() throws Exception {
    var host = capture();
    bindFixture("second", "different-fingerprint", 8);
    assertEquals("first", host.confirmationTarget().serial);
    assertNoRequestBytes(host);
    bindFixture("first", "different-fingerprint", 7);
    assertNoRequestBytes(host);
    bindFixture("first", "first-fingerprint", 8);
    assertNoRequestBytes(host);
  }

  @Test
  public void forgetAndOffOnInvalidateEvenIfIdenticalBindingReturns() throws Exception {
    var forgotten = capture();
    assertTrue(settings.forgetTarget());
    bindFixture("first", "first-fingerprint", 7);
    assertNoRequestBytes(forgotten);
    var toggled = capture();
    assertTrue(settings.setEnabled(false));
    assertTrue(settings.setEnabled(true));
    assertNoRequestBytes(toggled);
  }

  @Test
  public void requestRevokedDuringPreparationCannotHandOffPayload() throws Exception {
    var host = capture();
    assertTrue(current(host));
    requestLive.set(false);
    assertNoRequestBytes(host);
  }

  @Test
  public void anUnboundRequestCannotSurviveAChangedPersistedEpoch() throws Exception {
    assertTrue(settings.forgetTarget());
    var host = capture();
    assertNull(host.confirmationTarget());
    assertTrue(current(host));
    assertTrue(prefs.edit().putLong("target_epoch_v1", 9).commit());
    assertNoRequestBytes(host);
  }

  @Test
  public void twoInspectedCandidatesCannotPublishTheSameNextEpoch() throws Exception {
    var first = capture();
    var second = capture();
    var commit =
        ExternalDeviceHost.class.getDeclaredMethod(
            "commitInspectedBinding", ExternalTargetBinding.class);
    commit.setAccessible(true);
    assertTrue(
        (boolean)
            commit.invoke(
                first, new ExternalTargetBinding("second", "product", "fingerprint-b", 8)));
    var denied =
        assertThrows(
            java.lang.reflect.InvocationTargetException.class,
            () ->
                commit.invoke(
                    second, new ExternalTargetBinding("third", "product", "fingerprint-c", 8)));
    assertTrue(denied.getCause() instanceof IOException);
    assertEquals("second", settings.binding().serial);
    assertEquals(8, settings.binding().epoch);
    assertNoRequestBytes(second);
  }

  @Test
  public void failedCommitCanPublishCacheButCannotAuthorizeAnyNewDispatch() throws Exception {
    ExternalDeviceHost original = capture();
    Context failedWrite =
        new ContextWrapper(app) {
          @Override
          public Context getApplicationContext() {
            return this;
          }

          @Override
          public SharedPreferences getSharedPreferences(String name, int mode) {
            return (SharedPreferences)
                Proxy.newProxyInstance(
                    SharedPreferences.class.getClassLoader(),
                    new Class<?>[] {SharedPreferences.class},
                    (self, method, args) -> {
                      if (!method.getName().equals("edit")) return method.invoke(prefs, args);
                      SharedPreferences.Editor editor = prefs.edit();
                      return Proxy.newProxyInstance(
                          SharedPreferences.Editor.class.getClassLoader(),
                          new Class<?>[] {SharedPreferences.Editor.class},
                          (editing, operation, values) -> {
                            if (operation.getName().equals("commit")) {
                              editor.apply();
                              return false;
                            }
                            Object result = operation.invoke(editor, values);
                            return result == editor ? editing : result;
                          });
                    });
          }
        };
    assertFalse(new ExternalDeviceHost(failedWrite).setEnabled(true));
    assertTrue(prefs.getBoolean("external_device_enabled_v1", false));
    assertFalse(settings.enabled());
    assertNoRequestBytes(original);
    assertNoRequestBytes(capture());
    assertTrue(settings.setEnabled(true));
    assertNull(settings.binding());
    assertNoRequestBytes(original);
  }
}
