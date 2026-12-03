# F01-B：外接请求取消与桥/Web 生命周期交接

**Goal:** 使外接原生请求的取消、桥退出、Web 停止或换代在 Root 最终确认之前失效；取消一个请求不撤销其他请求。

**Architecture:** 在现有 RootRequestGate 内增加不可恢复的内存 Scope，可有同 owner 的父 Scope。桥、Web 代次和请求各持 Scope，撤销与最终 commit 共用 Root gate。最终外接检查改为不获取 LIFECYCLE/WebLifecycle 锁的快速谓词，保留目标和 consent revision 检查；既有完整准备检查继续用于普通桥路由。生命周期锁可短暂进入 Root gate，Root 最终外接回调不能反向进入生命周期锁。

**Tech Stack:** Java17 / Robolectric / GitHub Actions 源码模式，项目脚本与测试仅云端执行。

**Spec:** root01-v2-native-handover.md 的 F01 留项及用户要求继续独立推进。

## 设计裁定

沿用既有 Java/Root gate，不引入另一个串行器。把取消粗暴地实现为全局 Root 代次递增会导致普通 HTTP 请求收尾持续打断无关 Root 工作，因此使用请求 Scope；目标设置仍沿用 F01-A 的保守全局失效。WebLifecycle 的旧无参构造保持纯逻辑兼容，生产 HarnessSessionState 使用 ConfigStore 工厂绑定 Root gate。Scope 只绑定本进程生命周期，不绑定 payload，不授予 Root，不替代 broker，也不构成同 UID 沙箱。

## 文件职责

- util/RootRequestGate：Scope 创建、同 owner 校验、父 Scope 传递失效、幂等撤销；无 I/O/Android。
- core/ConfigStore：唯一生产 Scope 工厂/撤销/查询与绑定 WebLifecycle 的工厂。
- util/WebLifecycle：开始/认领换代新建 Scope，停止立即撤销，重复停止不复活；只在持原生命周期锁时进入 Root gate。
- core/HarnessSessionState、HarnessController、WebLifecycleController：生产绑定与只返回当前 Web Scope。
- HttpShellService：桥 Scope、请求 Scope（桥+Web 父域）、cancelScope/finishRun 撤销与外接快速谓词。
- 测试、格式清单、规范化工作流、文档：完整覆盖并按官方生成物审查。

## 执行

- [ ] 先提交生产取消与最终确认重叠的有效 RED；新增 Scope 接线契约通过反射报清晰断言，不能冒充既有竞态复现。
- [ ] 实现 Scope 与生产接线；在内存帧验证取消/父域失效、同级请求不受影响、Web 停止/换代/拒绝启动、桥退出、生命周期锁阻塞时最终检查可返回。
- [ ] 云端定向 GREEN，官方规范化与源码/文档门禁；专职全增量逐行审查。
- [ ] 更新现有 Draft PR5 的真实回执，不合并/发布/安装/授 Root。

## 留项

Scope 检查与最后一字节由同 Root gate 串行，但最后回调中的 Root/目标/consent 偏好读取仍有潜在等待，不能声明任意回调无 I/O；broker 最终 API、完整 payload、桥普通 Root 路由的请求域、guest/跨进程、已有 UID0 后代、D2/D3/Scene/MT/真机仍分别验收。运行时故障与恢复认领的所有细分状态须按实际接线声明，不把 beginStop/beginStart 的通过扩写成全部崩溃回收。
