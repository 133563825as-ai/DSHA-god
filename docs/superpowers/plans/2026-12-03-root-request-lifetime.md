# F01-B：外接请求取消与桥/Web 生命周期交接

**Goal:** 已进入 cancelScope 的原生取消发布，与 Root 最终确认串行；桥退出/Web 停止或换代通过父 Scope 撤销。取消一个请求不撤销其他请求。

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

- [x] 3e05c37 / 47124426213 / job144317235888：8 failures、0 errors/skips；1 项真实生产取消跨过最终 Root 门，7 项新增 API/字段契约缺失。
- [x] 实现 Scope 与生产接线；补充同代 scope 配对、生产 HarnessSessionState 绑定及过时代次失败不误伤新代，等待规范化后定向 GREEN。
- [ ] 云端定向 GREEN，官方规范化与源码/文档门禁；专职全增量逐行审查。
- [ ] 更新现有 Draft PR5 的真实回执，不合并/发布/安装/授 Root。

## 留项

Scope 检查与最后一字节由同 Root gate 串行，但最后回调中的 Root/目标/consent 偏好读取仍有潜在等待，不能声明任意回调无 I/O；broker 最终 API、完整 payload、桥普通 Root 路由的请求域、guest/跨进程、已有 UID0 后代、D2/D3/Scene/MT/真机仍分别验收。运行时故障与恢复认领的所有细分状态须按实际接线声明，不把 beginStop/beginStart 的通过扩写成全部崩溃回收。

现有 peer EOF 侦听仅用于 VSCREEN，外接 GET 未新增在途断线/半关闭检测；测试直接调用生产 cancelScope，不模拟外接传输断线。外接 GET 的明确取消信号和半关闭兼容仍开放。Scope 不含独立 TTL，也不绑定 payload 或 broker。生产 Web 未启动、已停止或已明确报告失败的 Scope 不可用，不能靠后来重新启动恢复旧请求。

规范化：ad879b9 的第一次与单 job 重试均因 Maven 工具 HTTP429中断；单测两次在旧 descriptor 的 DESCRIPTOR_LAUNCHER_BYTES:HttpShellService 处被拒绝，未启动测试，不计 RED/GREEN。b54309c 的 47342917769 使用锁文件已有官方发布资产并核验同一大小/SHA256/SHA1，规范化成功。工件只含排版与五个选择性 launcher 摘要及 runtimeId 更新；util/RootRequestGate、util/WebLifecycle 不在该选择性身份内，不能用 runtimeId 代表 APK 整体。
