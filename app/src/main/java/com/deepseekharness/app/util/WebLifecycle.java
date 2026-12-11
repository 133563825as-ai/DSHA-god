package com.deepseekharness.app.util;

/** 进程级启停门控：只管单飞、用户停止意图和会话代次，不执行 IO。 */
public final class WebLifecycle {
  private long generation;
  private boolean starting;
  private boolean stopping;
  private boolean userStopped;
  private final RootRequestGate rootAuthority;
  private RootRequestGate.Scope rootScope;

  public WebLifecycle() {
    this(null);
  }

  public WebLifecycle(RootRequestGate rootAuthority) {
    this.rootAuthority = rootAuthority;
    if (rootAuthority != null) {
      rootScope = rootAuthority.createScope();
      rootAuthority.revokeScope(rootScope);
    }
  }

  public synchronized RootRequestGate.Scope rootScope() {
    return rootScope;
  }

  public synchronized RootRequestGate.Scope rootScope(long expected) {
    return isCurrent(expected) ? rootScope : null;
  }

  private void rotateRootScope() {
    if (rootAuthority == null) return;
    rootAuthority.revokeScope(rootScope);
    rootScope = rootAuthority.createScope();
  }

  /** 生命周期锁可进入 Root 门；Root 最后检查不得反向读取生命周期。 */
  public synchronized void revokeRootScope(long expected) {
    if (rootAuthority != null && isCurrent(expected)) rootAuthority.revokeScope(rootScope);
  }

  /** 仅未收到任何启停意图的宿主会话可认领完整核验的原Web，不执行命令。 */
  public synchronized boolean adoptRunning(long savedGeneration) {
    if (generation != 0
        || starting
        || stopping
        || userStopped
        || savedGeneration < 1
        || savedGeneration == Long.MAX_VALUE) return false;
    rotateRootScope();
    generation = savedGeneration;
    return true;
  }

  /** 返回新代次；忙碌或不允许自动拉起时返回 -1。 */
  public synchronized long beginStart(boolean automatic, boolean stopSentinelPresent) {
    if (starting || stopping || (automatic && (userStopped || stopSentinelPresent))) {
      return -1;
    }
    rotateRootScope();
    userStopped = false;
    starting = true;
    return ++generation;
  }

  /** 停止请求立即撤销旧代次，重复停止合并。 */
  public synchronized long beginStop() {
    if (!stopping) {
      if (rootAuthority != null) rootAuthority.revokeScope(rootScope);
      userStopped = true;
      starting = false;
      stopping = true;
      generation++;
    }
    return generation;
  }

  public synchronized boolean finishStart(long expected) {
    if (!isCurrent(expected) || !starting) return false;
    starting = false;
    return true;
  }

  public synchronized void finishStop(long expected) {
    if (isCurrent(expected)) stopping = false;
  }

  public synchronized boolean canAutoStart(boolean stopSentinelPresent) {
    return !starting && !stopping && !userStopped && !stopSentinelPresent;
  }

  public synchronized boolean isCurrent(long expected) {
    return expected > 0 && generation == expected;
  }

  public synchronized long generation() {
    return generation;
  }

  public synchronized boolean isStarting() {
    return starting;
  }

  public synchronized boolean isStopping() {
    return stopping;
  }

  public synchronized boolean isUserStopped() {
    return userStopped;
  }
}
