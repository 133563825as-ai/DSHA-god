package com.deepseekharness.app.util;

import java.io.IOException;
import java.io.OutputStream;
import java.util.function.BooleanSupplier;

/**
 * 普通 Root 请求交付前的进程内代次许可；不替代 Root 管理器授权。
 * 请求可在锁外预写；helper 只暂存，直到收到锁内的一字节确认及 EOF 才执行。
 * 撤销与最终确认串行，预写阻塞不妨碍撤销。
 */
public final class RootRequestGate {
  private long generation;
  private boolean settingsUnavailable;

  /** 仅绑定进程内生命周期，不授予命令权限；父域一旦撤销，子域永不复活。 */
  public static final class Scope {
    private final RootRequestGate owner;
    private final Scope[] ancestors;
    private boolean revoked;

    private Scope(RootRequestGate owner, Scope[] ancestors, boolean revoked) {
      this.owner = owner;
      this.ancestors = ancestors;
      this.revoked = revoked;
    }
  }

  /** 创建时展开有限祖先集，最终检查不递归、不进入任何业务锁或回调。 */
  public synchronized Scope createScope(Scope... parents) {
    var ancestors = new java.util.LinkedHashSet<Scope>();
    if (parents == null || parents.length > 32) return new Scope(this, new Scope[0], true);
    for (Scope parent : parents) {
      if (parent == null || parent.owner != this) return new Scope(this, new Scope[0], true);
      ancestors.add(parent);
      java.util.Collections.addAll(ancestors, parent.ancestors);
      if (ancestors.size() > 32) return new Scope(this, new Scope[0], true);
    }
    return new Scope(this, ancestors.toArray(new Scope[0]), false);
  }

  public synchronized boolean scopeCurrent(Scope scope) {
    if (scope == null || scope.owner != this || scope.revoked) return false;
    for (Scope ancestor : scope.ancestors) {
      if (ancestor.owner != this || ancestor.revoked) return false;
    }
    return true;
  }

  /** 与最终 commit/EOF 同门；重复撤销无副作用，不影响其他请求或 Root 设置。 */
  public synchronized void revokeScope(Scope scope) {
    if (scope != null && scope.owner == this) scope.revoked = true;
  }

  public static final class Permit {
    private final RootRequestGate owner;
    private final long generation;
    private boolean consumed;

    private Permit(RootRequestGate owner) {
      this.owner = owner;
      this.generation = owner.generation;
    }
  }

  @FunctionalInterface
  public interface AwaitStaged {
    void await() throws IOException, InterruptedException;
  }

  public synchronized Permit capture(BooleanSupplier enabled) {
    return !settingsUnavailable && allowed(enabled) ? new Permit(this) : null;
  }

  public synchronized void update(Runnable save) {
    settingsUnavailable = true;
    if (generation == Long.MAX_VALUE)
      throw new IllegalStateException("ROOT_AUTHORITY_GENERATION_EXHAUSTED");
    generation++;
    save.run();
    settingsUnavailable = false;
  }

  public synchronized boolean current(Permit permit, BooleanSupplier enabled) {
    return !settingsUnavailable
        && permit != null
        && permit.owner == this
        && permit.generation == generation
        && !permit.consumed
        && allowed(enabled);
  }

  private static boolean allowed(BooleanSupplier enabled) {
    try {
      return enabled.getAsBoolean();
    } catch (RuntimeException unavailable) {
      return false;
    }
  }

  public boolean write(OutputStream input, byte[] payload, Permit permit, BooleanSupplier enabled)
      throws IOException, InterruptedException {
    return write(input, payload, permit, enabled, () -> {});
  }

  public boolean write(
      OutputStream input,
      byte[] payload,
      Permit permit,
      BooleanSupplier enabled,
      AwaitStaged staged)
      throws IOException, InterruptedException {
    boolean closed = false;
    try {
      synchronized (this) {
        if (!current(permit, enabled)) return false;
        permit.consumed = true;
      }
      RootRequestWire.stage(input, payload);
      staged.await();
      synchronized (this) {
        if (settingsUnavailable
            || permit.owner != this
            || permit.generation != generation
            || !allowed(enabled)) return false;
        // 确认字节或 EOF 失败可能已经派发：许可已消费，调用方报告 UNKNOWN。
        RootRequestWire.commit(input);
        input.close();
        closed = true;
        return true;
      }
    } finally {
      if (!closed) input.close();
    }
  }
}
