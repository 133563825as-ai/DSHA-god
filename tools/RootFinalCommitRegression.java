import com.deepseekharness.app.capabilities.CapabilityBroker;
import com.deepseekharness.app.capabilities.CapabilityRequest;
import com.deepseekharness.app.core.RuntimeSnapshot;
import java.io.IOException;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Proxy;
import java.util.LinkedHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

/** Pure Java regression against production broker classes; not a Root/device acceptance test. */
public final class RootFinalCommitRegression {
  interface Check { void run() throws Exception; }

  static final class Fixture {
    final AtomicLong clock = new AtomicLong(1);
    final CapabilityBroker broker = new CapabilityBroker(clock::get);
    final CapabilityRequest request = new CapabilityRequest(
        "request", "root", "fixture:id", new RuntimeSnapshot.Epoch("owner", 1, "web"),
        "owner", "bridge", () -> "fixture", 1, broker.epoch("root"), 100);

    CapabilityBroker.DispatchPermit permit() {
      require(broker.authorize(request), "authorize");
      var permit = broker.claimDispatch(request);
      require(permit != null, "claim");
      return permit;
    }
  }

  static void require(boolean value, String message) {
    if (!value) throw new AssertionError(message);
  }

  static void alreadyCommittingSerializesRevocation(String kind) throws Exception {
    var f = new Fixture(); var permit = f.permit(); var pool = Executors.newFixedThreadPool(2);
    var entered = new CountDownLatch(1); var release = new CountDownLatch(1);
    var attempted = new CountDownLatch(1); var revoked = new CountDownLatch(1);
    var committer = new java.util.concurrent.atomic.AtomicReference<Thread>();
    var revoker = new java.util.concurrent.atomic.AtomicReference<Thread>();
    try {
      var committing = pool.submit(() -> commit(f.broker, permit, "fixture:id", () -> {
        committer.set(Thread.currentThread()); entered.countDown();
        require(release.await(5, TimeUnit.SECONDS), "callback release timeout");
      }));
      require(entered.await(5, TimeUnit.SECONDS), "callback not entered");
      var revoking = pool.submit(() -> {
        revoker.set(Thread.currentThread()); attempted.countDown();
        switch (kind) {
          case "cancel" -> f.broker.cancel(f.request);
          case "revoke" -> f.broker.revoke("root");
          case "all" -> f.broker.revokeAll();
          default -> throw new AssertionError("bad revoke kind");
        }
        revoked.countDown();
      });
      require(attempted.await(5, TimeUnit.SECONDS), "revoker not started");
      boolean blockedByCommit = false;
      long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(3);
      var threads = java.lang.management.ManagementFactory.getThreadMXBean();
      while (System.nanoTime() < deadline && revoked.getCount() != 0) {
        var info = threads.getThreadInfo(revoker.get().getId());
        if (info != null && info.getThreadState() == Thread.State.BLOCKED
            && info.getLockOwnerId() == committer.get().getId()
            && info.getLockInfo() != null
            && info.getLockInfo().getIdentityHashCode() == System.identityHashCode(f.broker)) {
          blockedByCommit = true; break;
        }
        Thread.yield();
      }
      require(blockedByCommit, "revocation was not serialized with final callback");
      require(revoked.getCount() == 1, "revocation returned before prior commit finished");
      release.countDown();
      require(committing.get(5, TimeUnit.SECONDS), "prior commit failed");
      revoking.get(5, TimeUnit.SECONDS);
      require(revoked.getCount() == 0, "revocation not completed");
      require(!commit(f.broker, permit, "fixture:id", () -> { throw new AssertionError("resent"); }), "old permit");
    } finally { release.countDown(); pool.shutdownNow(); }
  }

  // Reflection lets the RED version compile against the actual baseline without a fake broker.
  static boolean commit(CapabilityBroker broker, CapabilityBroker.DispatchPermit permit,
      String action, Check callback) throws Exception {
    Class<?> callbackType;
    try {
      callbackType = Class.forName(CapabilityBroker.class.getName() + "$CommitAction");
    } catch (ClassNotFoundException missing) {
      throw new AssertionError("M1_FINAL_COMMIT_API_MISSING", missing);
    }
    var method = CapabilityBroker.class.getMethod("commitDispatch",
        CapabilityBroker.DispatchPermit.class, String.class, callbackType);
    Object adapter = Proxy.newProxyInstance(callbackType.getClassLoader(),
        new Class<?>[] {callbackType}, (proxy, called, args) -> { callback.run(); return null; });
    try {
      return (boolean) method.invoke(broker, permit, action, adapter);
    } catch (InvocationTargetException wrapped) {
      if (wrapped.getCause() instanceof Exception error) throw error;
      if (wrapped.getCause() instanceof Error error) throw error;
      throw wrapped;
    }
  }

  public static void main(String[] args) throws Exception {
    var tests = new LinkedHashMap<String, Check>();
    tests.put("valid-permit-commits-once", () -> {
      var f = new Fixture(); var permit = f.permit(); var calls = new AtomicInteger();
      require(commit(f.broker, permit, "fixture:id", calls::incrementAndGet), "first commit");
      require(!commit(f.broker, permit, "fixture:id", calls::incrementAndGet), "replay denied");
      require(calls.get() == 1, "one callback");
    });
    tests.put("cancel-before-commit", () -> {
      var f = new Fixture(); var permit = f.permit(); f.broker.cancel(f.request);
      require(!commit(f.broker, permit, "fixture:id", () -> { throw new AssertionError("sent"); }), "cancel");
    });
    tests.put("capability-revoke-before-commit", () -> {
      var f = new Fixture(); var permit = f.permit(); f.broker.revoke("root");
      require(!commit(f.broker, permit, "fixture:id", () -> { throw new AssertionError("sent"); }), "revoke");
    });
    tests.put("global-revoke-before-commit", () -> {
      var f = new Fixture(); var permit = f.permit(); f.broker.revokeAll();
      require(!commit(f.broker, permit, "fixture:id", () -> { throw new AssertionError("sent"); }), "global");
    });
    tests.put("expiry-at-deadline-denied", () -> {
      var f = new Fixture(); var permit = f.permit(); f.clock.set(100);
      require(!commit(f.broker, permit, "fixture:id", () -> { throw new AssertionError("sent"); }), "expired");
    });
    tests.put("foreign-owner-denied", () -> {
      var f = new Fixture(); var other = new Fixture(); var permit = f.permit();
      require(!commit(other.broker, permit, "fixture:id", () -> { throw new AssertionError("sent"); }), "foreign");
      require(commit(f.broker, permit, "fixture:id", () -> {}), "owner preserved");
    });
    tests.put("different-action-denied", () -> {
      var f = new Fixture(); var permit = f.permit();
      require(!commit(f.broker, permit, "fixture:delete", () -> { throw new AssertionError("sent"); }), "action");
    });
    tests.put("null-permit-denied", () -> {
      var f = new Fixture();
      require(!commit(f.broker, null, "fixture:id", () -> { throw new AssertionError("sent"); }), "null");
    });
    tests.put("io-failure-does-not-replay", () -> {
      var f = new Fixture(); var permit = f.permit(); var calls = new AtomicInteger();
      try {
        commit(f.broker, permit, "fixture:id", () -> { calls.incrementAndGet(); throw new IOException("partial"); });
        throw new AssertionError("exception lost");
      } catch (IOException expected) { require(expected.getMessage().equals("partial"), "same failure"); }
      require(!commit(f.broker, permit, "fixture:id", calls::incrementAndGet), "retry denied");
      require(calls.get() == 1, "no second callback");
    });
    tests.put("runtime-failure-does-not-replay", () -> {
      var f = new Fixture(); var permit = f.permit();
      try {
        commit(f.broker, permit, "fixture:id", () -> { throw new IllegalStateException("partial"); });
        throw new AssertionError("exception lost");
      } catch (IllegalStateException expected) { require(expected.getMessage().equals("partial"), "same failure"); }
      require(!commit(f.broker, permit, "fixture:id", () -> { throw new AssertionError("resent"); }), "retry denied");
    });
    tests.put("unrelated-capability-not-revoked", () -> {
      var f = new Fixture(); var permit = f.permit(); f.broker.revoke("camera");
      require(commit(f.broker, permit, "fixture:id", () -> {}), "unrelated");
    });
    tests.put("two-submitters-only-one-callback", () -> {
      var f = new Fixture(); var permit = f.permit(); var calls = new AtomicInteger();
      var start = new CountDownLatch(1); var pool = Executors.newFixedThreadPool(2);
      try {
        java.util.concurrent.Callable<Boolean> attempt = () -> {
          require(start.await(5, TimeUnit.SECONDS), "start timeout");
          return commit(f.broker, permit, "fixture:id", calls::incrementAndGet);
        };
        var first = pool.submit(attempt); var second = pool.submit(attempt); start.countDown();
        boolean a = first.get(5, TimeUnit.SECONDS), b = second.get(5, TimeUnit.SECONDS);
        require(a != b && calls.get() == 1, "single winner");
      } finally { pool.shutdownNow(); }
    });
    tests.put("commit-before-cancel-is-serialized", () -> alreadyCommittingSerializesRevocation("cancel"));
    tests.put("commit-before-revoke-is-serialized", () -> alreadyCommittingSerializesRevocation("revoke"));
    tests.put("commit-before-global-revoke-is-serialized", () -> alreadyCommittingSerializesRevocation("all"));
    int failed = 0;
    for (var entry : tests.entrySet()) {
      try { entry.getValue().run(); System.out.println("PASS " + entry.getKey()); }
      catch (Throwable error) { failed++; System.out.println("FAIL " + entry.getKey() + " " + error); }
    }
    System.out.println("RESULT cases=" + tests.size() + " failed=" + failed);
    if (failed != 0) throw new AssertionError("FINAL_COMMIT_REGRESSION_FAILURES=" + failed);
  }
}
