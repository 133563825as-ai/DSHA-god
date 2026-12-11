package com.deepseekharness.app;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.os.Bundle;
import com.deepseekharness.app.core.ConfigStore;
import com.deepseekharness.app.util.Constants;
import com.deepseekharness.app.util.DeviceShellPolicy;
import com.deepseekharness.app.util.RootHelperSlots;
import com.deepseekharness.app.util.RootRequestWire;
import java.io.ByteArrayOutputStream;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.function.BooleanSupplier;
import org.json.JSONArray;
import org.json.JSONObject;

/** 仅独立 debug 包的固定 id/内存帧验收，不接受命令、目标路径或包名参数。 */
public final class Root01DeviceAudit extends Instrumentation {
  private String mode;
  private final JSONArray cases = new JSONArray();

  @Override
  public void onCreate(Bundle arguments) {
    super.onCreate(arguments);
    String requested = arguments == null ? "safe" : arguments.getString("mode", "safe");
    mode =
        requested != null
                && java.util.Set.of("safe", "seed-restart", "check-restart", "root")
                    .contains(requested)
            ? requested
            : "invalid";
    start();
  }

  private void check(String name, boolean passed) throws Exception {
    cases.put(new JSONObject().put("case", name).put("passed", passed));
    if (!passed) throw new AssertionError(name);
  }

  private static Object call(String name, Class<?>[] types, Object... values) throws Exception {
    Method method = RootShell.class.getDeclaredMethod(name, types);
    method.setAccessible(true);
    try {
      return method.invoke(null, values);
    } catch (InvocationTargetException error) {
      if (error.getCause() instanceof Exception) throw (Exception) error.getCause();
      throw new AssertionError(error.getCause());
    }
  }

  @Override
  public void onStart() {
    Bundle result = new Bundle();
    ConfigStore config = null;
    boolean seeded = false;
    try {
      Context app = getTargetContext();
      if (!BuildConfig.DEBUG
          || !BuildConfig.TEST_PACKAGE
          || !"dsh.android.client.debug".equals(app.getPackageName()))
        throw new SecurityException("ROOT_AUDIT_REQUIRES_ISOLATED_DEBUG_PACKAGE");
      if (!java.util.Set.of("safe", "seed-restart", "check-restart", "root").contains(mode))
        throw new IllegalArgumentException("ROOT_AUDIT_MODE");
      config = new ConfigStore(app);
      check("process_root_default_off", !config.isRootShellAllowed());
      check(
          "process_policy_default_strict",
          config.rootPolicyMode() == DeviceShellPolicy.Mode.STRICT);
      if (mode.equals("seed-restart")) {
        config.setRootShellAllowed(true);
        config.setRootPolicyMode(DeviceShellPolicy.Mode.FULL);
        config.beginRootSettingsChange(); // 只保留磁盘旧值，当前进程仍撤权。
        check("seed_saved_but_process_disarmed", !config.isRootShellAllowed());
      } else if (mode.equals("check-restart")) {
        var prefs = app.getSharedPreferences(Constants.PREFS, 0);
        check("disk_root_true_is_present", prefs.getBoolean(Constants.KEY_ALLOW_ROOT_SHELL, false));
        check(
            "disk_full_is_present",
            "full".equals(prefs.getString(Constants.KEY_ROOT_POLICY_MODE, "")));
        check("old_disk_values_cannot_arm_new_process", config.captureRootRequest() == null);
      } else if (mode.equals("root")) {
        realRoot(app, config);
      } else {
        safeFrames(config);
      }
      result.putString("result", "PASS");
      seeded = mode.equals("seed-restart");
    } catch (Throwable error) {
      result.putString("result", "FAIL");
      result.putString("failure_type", error.getClass().getSimpleName());
    } finally {
      try {
        String slots = RootShell.slotSnapshot();
        result.putString("helper_slots_after", slots);
        if (!slots.contains("active=0 lingering=0"))
          result.putString("result", "FAIL_HELPERS_UNCONFIRMED");
      } catch (Throwable unavailable) {
        result.putString("result", "FAIL_HELPERS_UNCONFIRMED");
      }
      if (config != null && !(seeded && "PASS".equals(result.getString("result")))) {
        try {
          config.setRootShellAllowed(false);
          config.setRootPolicyMode(DeviceShellPolicy.Mode.STRICT);
          result.putBoolean("internal_root_off", !config.isRootShellAllowed());
        } catch (Throwable cleanup) {
          result.putString("result", "FAIL_CLEANUP");
        }
      }
      result.putString("mode", mode);
      result.putString("cases", cases.toString());
      result.putInt("sdk", android.os.Build.VERSION.SDK_INT);
      result.putInt("pid", android.os.Process.myPid());
      finish(
          "PASS".equals(result.getString("result")) ? Activity.RESULT_OK : Activity.RESULT_CANCELED,
          result);
    }
  }

  private void safeFrames(ConfigStore config) throws Exception {
    config.setRootShellAllowed(true);
    var old = config.captureRootRequest();
    config.setRootShellAllowed(false);
    config.setRootShellAllowed(true);
    var bytes = new ByteArrayOutputStream();
    check(
        "android_root_aba_rejects_before_stage",
        !config.writeRootRequest(bytes, new byte[] {1}, old) && bytes.size() == 0);
    var bridge = ConfigStore.createRootScope();
    var request = ConfigStore.createRootScope(bridge);
    var sibling = ConfigStore.createRootScope(bridge);
    bytes = new ByteArrayOutputStream();
    boolean sent =
        config.writeRootRequest(
            bytes,
            new byte[] {1},
            config.captureRootRequest(),
            () -> ConfigStore.revokeRootScope(request),
            () -> ConfigStore.rootScopeCurrent(request));
    check("android_scope_revoked_staged_frame_not_committed", !sent && bytes.size() == 5);
    try {
      RootRequestWire.readCommitted(new java.io.ByteArrayInputStream(bytes.toByteArray()));
      throw new AssertionError("UNCOMMITTED_FRAME_ACCEPTED");
    } catch (java.io.EOFException expected) {
      check("android_frame_eof_refused", true);
    }
    check("sibling_scope_remains_live", ConfigStore.rootScopeCurrent(sibling));
    ConfigStore.revokeRootScope(bridge);
    check("parent_scope_revokes_sibling", !ConfigStore.rootScopeCurrent(sibling));
    var web = ConfigStore.createRootBoundWebLifecycle();
    long generation = web.beginStart(false, false);
    var scope = web.rootScope(generation);
    web.beginStop();
    check("web_lifetime_model_revokes_scope", !ConfigStore.rootScopeCurrent(scope));
    check(
        "strict_parser_rejects_system_mutation_without_execution",
        !DeviceShellPolicy.inspect("setenforce 0").allowed());
  }

  private void realRoot(Context app, ConfigStore config) throws Exception {
    config.setRootShellAllowed(true);
    check("real_root_id_uid0", RootShell.exec(app, "id", -1).contains("uid=0("));
    config.setRootShellAllowed(false);
    check(
        "internal_root_off_blocks_id", RootShell.exec(app, "id", -1).contains("[POLICY_BLOCKED]"));
    stagedRefusal(
        app,
        config,
        "root_off_after_uid0_staged",
        () -> config.setRootShellAllowed(false),
        () -> true);
    stagedRefusal(
        app,
        config,
        "root_aba_after_uid0_staged",
        () -> {
          config.setRootShellAllowed(false);
          config.setRootShellAllowed(true);
        },
        () -> true);
    config.setRootPolicyMode(DeviceShellPolicy.Mode.FULL);
    stagedRefusal(
        app,
        config,
        "full_to_strict_after_uid0_staged",
        () -> config.setRootPolicyMode(DeviceShellPolicy.Mode.STRICT),
        () -> true);
    var scope = ConfigStore.createRootScope();
    stagedRefusal(
        app,
        config,
        "request_scope_after_uid0_staged",
        () -> ConfigStore.revokeRootScope(scope),
        () -> ConfigStore.rootScopeCurrent(scope));
    var parent = ConfigStore.createRootScope();
    var child = ConfigStore.createRootScope(parent);
    stagedRefusal(
        app,
        config,
        "parent_scope_model_after_uid0_staged",
        () -> ConfigStore.revokeRootScope(parent),
        () -> ConfigStore.rootScopeCurrent(child));
    var web = ConfigStore.createRootBoundWebLifecycle();
    var webScope = web.rootScope(web.beginStart(false, false));
    stagedRefusal(
        app,
        config,
        "web_lifetime_model_after_uid0_staged",
        () -> web.beginStop(),
        () -> ConfigStore.rootScopeCurrent(webScope));
  }

  @SuppressWarnings("unchecked")
  private void stagedRefusal(
      Context app, ConfigStore config, String label, Runnable revoke, BooleanSupplier current)
      throws Exception {
    config.setRootShellAllowed(true);
    var permit = config.captureRootRequest();
    Field slotField = RootShell.class.getDeclaredField("SLOTS");
    slotField.setAccessible(true);
    var slots = (RootHelperSlots<Process>) slotField.get(null);
    var ticket = slots.tryAcquire("root01-device", android.os.SystemClock.elapsedRealtime());
    if (ticket == null) throw new AssertionError("ROOT_AUDIT_SLOT_UNAVAILABLE");
    Process helper = null;
    boolean[] staged = {false};
    try {
      String su = (String) call("executable", new Class<?>[0]);
      if (su == null) throw new AssertionError("ROOT_AUDIT_SU_UNAVAILABLE");
      String nonce = java.util.UUID.randomUUID().toString().replace("-", "");
      JSONObject request =
          new JSONObject()
              .put("command", "id")
              .put("smsUser", -1)
              .put("selfPackage", app.getPackageName())
              .put("selfUid", app.getApplicationInfo().uid)
              .put("handoverNonce", nonce);
      call("bindOwner", new Class<?>[] {JSONObject.class, long.class}, request, 20_000L);
      helper =
          (Process)
              call(
                  "startHelper",
                  new Class<?>[] {Context.class, String.class, RootHelperSlots.Ticket.class},
                  app,
                  su,
                  ticket);
      Process owned = helper;
      boolean sent =
          config.writeRootRequest(
              owned.getOutputStream(),
              request.toString().getBytes(StandardCharsets.UTF_8),
              permit,
              () -> {
                try {
                  call(
                      "awaitStaged",
                      new Class<?>[] {Process.class, String.class, long.class},
                      owned,
                      nonce,
                      20_000L);
                } catch (Exception error) {
                  throw new java.io.IOException("ROOT_AUDIT_STAGE_FAILED", error);
                }
                staged[0] = true;
                revoke.run();
              },
              current);
      check(label, staged[0] && !sent);
      var captured =
          com.deepseekharness.app.util.BoundedProcessRunner.collect(
              owned,
              10_000,
              65_536,
              process -> {
                try {
                  call("destroyQuietly", new Class<?>[] {Process.class}, process);
                } catch (Exception ignored) {
                  /* 由生产 finish 登记滞留，不把清理失败算通过。 */
                }
              });
      check(
          label + "_complete_helper_exit",
          !captured.timedOut && !captured.truncated && captured.exitCode == 0 && !owned.isAlive());
      // UID0 STAGED 在生产 helper 的真实 UID 检查之后；必须有完整明确拒绝，缺失结果保持失败。
      String text = captured.output;
      int marker = text.lastIndexOf(RootShellMain.RESULT);
      check(label + "_result_frame_present", marker >= 0);
      text =
          new String(
              android.util.Base64.decode(
                  text.substring(marker + RootShellMain.RESULT.length()).trim(),
                  android.util.Base64.DEFAULT),
              StandardCharsets.UTF_8);
      check(
          label + "_explicit_uncommitted_refusal",
          text.startsWith("[ROOT_EXEC_FAILED]")
              && text.contains("ROOT_REQUEST_NOT_COMMITTED")
              && com.deepseekharness.app.util.DeviceCommandResult.exitCode(text) == 126
              && !text.contains("uid=0("));
    } finally {
      call(
          "finish",
          new Class<?>[] {
            Context.class, RootHelperSlots.Ticket.class, Process.class, String.class, boolean.class
          },
          app,
          ticket,
          helper,
          "root01-device",
          false);
    }
  }
}
