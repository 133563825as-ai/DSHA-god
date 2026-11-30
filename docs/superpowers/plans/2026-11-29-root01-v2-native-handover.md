# Root-01 V2 原生交付接线实施计划

> 执行方式：在当前隔离工作树按任务顺序实施；每项先有明确 RED，再修复、复测和负控。沿用用户批准的 V2 方案与原始 Root-01 授权，不合并、不发布、不执行危险真机命令。

**Goal:** 将原生 Root 请求从“helper 启动后直接写 JSON”升级为暂存、回执、最终确认，并使 Root / SMS 撤销与最终确认串行。

**Architecture:** 从旧候选 2a74ebf7e05d 的已审查协议中选择当前基线仍缺失的生产路径、设置状态机和测试。当前分支新增 CapabilityBroker 提交原语保留，业务/目标/bridge/Web owner 的统一绑定仍为独立 F01 工作；本阶段不把两个 owner 的局部串行误称为全局闭环。

**Tech Stack:** Java 17；Robolectric / JUnit；GitHub Actions 源码模式；官方格式化与 runtime descriptor 生成器。项目代码只在云端运行。

**Spec:** docs/root01-v2-authority-stage.md；用户批准的 Root-01 V2 改进方案。

## Global Constraints

- 目标仍为 DSHA-god / integration/sprout，当前远端 8870fd7cc2b3429ae4cf25a1eaf5756f35ce29b9。
- 不修改策略默认权限；新会话 Root 关闭、Strict，落盘失败不授权；保持历史偏好键名。
- 暂存或等待不得执行业务命令；匹配 nonce 后仍需最终确认与 EOF。
- 本轮 Root/SMS 自身的磁盘保存和暂存回执等待在最终提交锁外；外接 supplier 仍可能因 TARGET_LOCK 内保存而间接阻塞 Root gate，属于未关闭的 F01。提交后的异常为 UNKNOWN，不重放。
- 保留既有 broker、CI 缓存补丁及本轮工作；不整树覆盖旧候选，不恢复旧证据为当前 PASS。
- util 无 Android import；所有新 Java 源在格式清单登记；生成文件仅由官方生成器校验。

## Review Focus

- 新帧协议的所有 caller 是否同步升级，guest 跨进程路径不可被误称已覆盖。
- Root / SMS 关闭再开启，或旧保存回调迟到，旧许可不能复活。
- 保存失败、读取错误类型和进程新会话不产生 Root 授权。
- 虚拟屏 typed 入口在提交前拒绝时必须返回 NOT_SENT，不丢失 UNKNOWN 区别。
- 预写/回执等待/保存阻塞时可撤权，最终确认/EOF 错误不得重发。

## Task 1：冻结基线与生产反例

- [x] 同步目标分支，检查当前 HEAD / 工作树 / 活跃声明。
- [x] 恢复候选中的 RootShellRequestGateTest；直接执行当前 RootShell 的 8 条 helper-start 屏障反例，证明失败是缺失撤权交付检查，不能用缺类或下载错误算 RED。
- [x] 增补普通与 typed 虚拟屏启动路径的相同边界测试。
- [x] 9704f84 / run46278546515：10 项均到达 helper-start 屏障并因预期拒绝断言失败，0 errors、0 skipped。

## Task 2：恢复必要的原生协议与设置接线

Files: RootShell.java、RootShellMain.java、HttpShellService.java、core/ConfigStore.java、core/DeviceGrants.java、util/RootRequestGate.java、RootRequestWire.java、RootSettingsAuthority.java；设置 UI 两入口与四条保存状态文案。

- [x] 逐项对齐旧候选这些路径与当前基线，确认当前路径未含其他人新改动。
- [x] 加入 RootRequestGate / Wire 和 RootSettingsAuthority，接入普通、虚拟屏及外接三类原生请求；明确外接仍存在 F01 owner 间窗口。
- [x] Root 与短信变更失效旧许可；保存失败关闭，UI 保存异步并读回有效状态。
- [x] guest 的 devicePlan 查询使用有效会话 Root 授权，而非旧磁盘 true；不宣称 guest 派发已具跨进程撤销绑定。
- [x] 恢复关联 gate / wire / settings / ConfigStore / DeviceGrants / UI / devicePlan 测试，验证正向、异常和 ABA。

## Task 3：规范化、负控与交付证据

- [x] 云端规范化所有本阶段 Java 和官方描述符，完整检查工件差异后应用。
- [x] 定向用例 GREEN；去掉普通 / 虚拟屏最终 gate 的临时副本负控应命中对应测试。
- [x] 最终 Source 五任务、文档检查和已有 15 项 broker 回归通过；区分源码、构建和真机。
- [x] 独立逐行审查全部本阶段 diff，处理重要问题，更新活跃声明与阶段记录。

## 尚未关闭

F01 的外接目标、请求取消、bridge/Web owner 的统一提交；完整 payload 与审批绑定；guest/ADB+su 跨进程；已有 UID0 后代回收；D2 递归路径；Scene/MT 高风险操作接线；当前 APK 与真机矩阵。上述不得因本阶段通过而勾选完成。
