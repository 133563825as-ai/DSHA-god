# Root-01 V2：原生 Root 交付与设置恢复

状态：本页分别记录原生接线、F01-A 外设保存、F01-B 生命周期及独立 debug 真机子阶段，已延续交付 Draft PR5；各阶段证据分别列出。真机仅覆盖文末明确列出的项目，不是完整 Root 安全验收。

## 本轮来源和边界

目标 `DSHA-god/integration/sprout` 仍为 `8870fd7cc2b3429ae4cf25a1eaf5756f35ce29b9`。
本分支已有 broker 一次性提交基础 API 与已通过的 4496 单测 / 100 宿主入口；这些旧结果只属于 `0b313d5`，不作为本轮新增接线通过凭据。

本轮从 `2a74ebf7e05d1fd0bd1675c7eabad1c4892f72be` 逐项移入 RootShell / RootShellMain、有效设置状态、短信变更围栏、guest 计划的授权查询、两处设置 UI 与关联测试。保留当前 broker 与 CI 缓存修复；不整树复制旧候选，不复制其历史验收结论或设备原始材料。

## 行为

- 普通、虚拟屏和三类外接原生入口在初始检查前捕获一次性 Root 许可；关闭再开启、档位更新与短信变更都会使旧许可失效。
- helper 先按长度帧暂存请求，真实 UID0 检查后返回对应 nonce 的 STAGED；收到最终确认及 EOF 后才处理业务命令。
- Root gate 将最后授权核验、确认和 EOF 与 Root/SMS 撤销串行；帧预写、回执等待、Root/SMS 自身的磁盘保存和 broker 通知在该门锁之外。2026-12-03 的 F01-A 又将外设设置的编辑器准备与磁盘提交移出 Root/目标状态锁；偏好读取和其他 owner 限制见下文。
- Root 设置的磁盘旧 true / Full 不自动恢复新进程权限；保存成功后才在当前进程授权。保存失败保持关闭，设置 UI 显示保存中 / 失败并回读有效状态。
- 本进程短信保存中、保存失败或通知异常时短信不可用；短信变更保守失效全部尚未派发的旧 Root 许可，但新普通 Root 请求不受该短信持久保存阻塞。
- typed 虚拟屏在最终提交前拒绝时为 NOT_SENT；确认或 EOF 异常可能已有副作用，保持 UNKNOWN，不自动重放。

## 本轮 RED

提交 `9704f84`，run [46278546515](https://github.com/133563825as-ai/DSHA-god/actions/runs/46278546515)。
实际编译、运行生产 RootShell，在真实 ProcessBuilder 启动后用槽位登记屏障暂停；将 su 候选替换为不执行设备命令的宿主 Java，仅隔离候选和屏障等外围条件。测试不取得 UID0，也不证明真实短信查询或 su 管理器兼容性。

10 项全部为预期拒绝断言失败，0 errors、0 skipped；全部到达 helper 启动后的屏障，失败位于返回结果断言而非屏障超时或下载失败。

| 类别 | 场景 |
| --- | --- |
| 普通 | 关闭 Root；关闭再开启；Full 改 Strict |
| 虚拟屏 | 普通入口撤权；typed 入口关闭再开启仍应 NOT_SENT |
| 外接原生 | argv、adb session、adb steps 等待期间 Root 关闭再开启 |
| 短信 | 关闭短信授权；短信关闭再开启 |

## 本阶段回归与审查

定向 GREEN：[46279676114](https://github.com/133563825as-ai/DSHA-god/actions/runs/46279676114)，精确源码 b87fa6d，73 项、0 failures/errors/skips。包含生产 RootShell 的10项屏障回归及 ConfigStore、DeviceGrants、gate/wire/settings、guest计划和UI关联类；不合并到历史4545项计数。

规范化 run [46279284694](https://github.com/133563825as-ai/DSHA-god/actions/runs/46279284694) 全任务成功。工件已逐文件审阅：新增虚拟屏测试的排版及对应 launcher 描述符更新，runtimeId 为 `3a6f9ac29efa3da51f3319e650ca531b3d975b8df68b17a87d41ba9347aeb399`。它不是 APK 全字节身份，后续验收仍须绑定 commit、APK SHA256 与证书。

以下结果绑定生产源码提交 `f1cda4b6333fadf759ad23d0dd4fbeb8aa87d743`，2026-11-30 核验；后续纯文档提交不改变该源码身份。

| 检查 | 实际结果与凭据 |
| --- | --- |
| 完整 Source，attempt 2 | [46280154771](https://github.com/133563825as-ai/DSHA-god/actions/runs/46280154771)：五个任务全部成功；源码模式 JVM 4547 项，失败、错误、跳过均为 0；宿主 100 个入口全部 PASS |
| 原生接线负控，attempt 2 | [46280150554](https://github.com/133563825as-ai/DSHA-god/actions/runs/46280150554)：仅 runner 临时副本移除普通/虚拟屏最终门控，10 项中准确命中预期 7 项失败，0 errors/skips；3 项外接场景仍通过，校验器 PASS |
| 文档检查 | [46280158716](https://github.com/133563825as-ai/DSHA-god/actions/runs/46280158716)：成功；后续文档修改另行检查 |
| 独立 AI 逐行审查 | 全部原始 diff、规范化产物及截至 f1cda4b 的增量均为本阶段范围内 APPROVE；不是维护者批准、合并或发布批准 |

负控不返回修改后的 Java 或 APK，不用于设备安装。历史 f1cda4b 的工具没有强制 CI 环境守卫。2026-12-02 的 2e1c09d 增加 hosted Linux 环境、临时目录、正常工作区排除、源码软硬链接与提交/摘要证明检查；工作流先建立独立临时副本，后续变异、测试及日志回收都使用该副本。环境和证明可被同 UID 代码伪造，这只是防误用护栏，不是恶意代码沙箱。以上不包含 APK 构建、签名或当前真机验收。

## F01-A：外设保存与 Root 许可交接（2026-12-03）

生产改动 `4bf237f48ddc73914934a77082fe4fb844ba6a06`：开关、解绑、确认绑定均由专用写锁串行，按 Root gate → TARGET_LOCK 顺序先发布目标失效，再在两锁之外准备编辑器并保存。变更保守失效所有尚未提交的 Root 许可，包括其他 Root 业务；需要用户重新发起，不自动重放。失败保持外设关闭，保存中捕获的 scoped 请求不会在成功后复活。既有默认 host 仍可在设置成功后复用。

RED：`d64200a54d398694176e095e8244ab3766ba20cb` / [47069921570](https://github.com/133563825as-ai/DSHA-god/actions/runs/47069921570)，外设测试 10 项、3 failures、0 errors/skips。两项精确超时于保存等待阻塞撤权/新请求捕获，一项证明目标变更未拒绝已经暂存的 Root 许可；其余 7 项通过。这些有意超时用于复现同步阻塞，不是环境下载或 helper 启动失败。

GREEN：[47070848435](https://github.com/133563825as-ai/DSHA-god/actions/runs/47070848435)，job `144129824149` XML：外设 10、ConfigStore 15、RootShell 10，共 35 项，失败/错误/跳过均为 0。该运行亦产出官方规范化工件，仅两个 Java 文件有排版变化，runtime descriptor 字节未变；选择性 launcher 输入不覆盖 ExternalDeviceHost，仍需以 commit 和后续 APK 整体摘要绑定源码。

规范化后的源码与文档提交 `5a5030a9b4d4f9cbb68ab3787b5350f7b9da39e4`：[Source 47120998194](https://github.com/133563825as-ai/DSHA-god/actions/runs/47120998194) 五任务成功，源码模式单测 job `144305599816` 共 4550 项，失败/错误/跳过均为 0；host job `144305599814` 的逐入口回执为 101 个唯一入口全部 PASS；完整 Java 格式、固定输入和契约检查成功。[文档 47120997981](https://github.com/133563825as-ai/DSHA-god/actions/runs/47120997981) 成功。专职 AI 已逐行审查 `2e6a4d5..5a5030a` 全部增量和相关调用链，APPROVE，无未处理 P0/P1/P2；不是维护者批准。本段后续补记仅改文档，不改变上述源码身份。

此为源码/Robolectric 回归，不连接 Root，不执行外设命令，不证明真实磁盘、手机或全管理器兼容性。实施计划见 [F01-A](superpowers/plans/2026-12-03-root-external-save-handover.md)。

## F01-B：已发布取消与桥/Web 生命周期（2026-12-04）

首轮源码 `1065b5d1d86915d4cbbb278a6601ee714cec0d24` 为 externalOperation 创建的外接 bind、operate（含专用 install）、watch host 内的 execExternal / execExternalAdbSession / execExternalAdbSteps 三类结构化 helper 最终交付加入 Root gate 持有的内存 Scope，后续归属修订与全量回归如下。桥与 Web 代次是父 Scope，请求是独立子 Scope；父域撤销会传递失效，取消一个请求不撤销同级请求或普通 Root 许可。Scope 不授予 Root，也不绑定完整 payload、独立 TTL 或 broker。

`cancelScope` 一旦被上层调用，先在 Root 最终确认所用的同一门内撤 Scope，再发布 canceled 和通知 broker。Root 已进入最终提交时，取消等待该提交离开；取消先发布时，旧暂存帧不能提交。它不撤回已经发出的命令，不代替 UID0 后代回收。桥 `finishRun` 在连接关闭和状态保存前先撤父域；Web 的开始/认领换代创建新域，停止和当前代次明确报告失败会撤旧域，过代失败不误伤新代。初始/已停止的 Web Scope 不可用，后续重启不复活旧请求；这里不把它扩写为全部崩溃与恢复状态已验收。

上述 externalOperation 路径的最终谓词改为 Scope、volatile 状态及 consent revision 检查，不再获取桥/Web 生命周期锁；Root 与目标偏好读取仍有潜在等待。请求捕获的 Web generation 与 Scope 必须匹配，否则构造不可用父域，避免两次读取拼接不同代次。生产 HarnessSessionState 使用绑定 Root gate 的生命周期工厂，原无参纯逻辑构造保持兼容。

RED：`3e05c37` / [47124426213](https://github.com/133563825as-ai/DSHA-god/actions/runs/47124426213)，8 failures、0 errors/skips。其中 1 项实际调用生产取消方法，复现其在最终 Root 临界区仍未结束时提前返回；其余 7 项是新增 API/字段契约断言，不冒充 7 个既有竞态。

GREEN：[47344297473](https://github.com/133563825as-ai/DSHA-god/actions/runs/47344297473)，job `145080331427` XML：HttpShellServiceRootScope 11、RootRequestGate 16、WebLifecycle 3、ExternalTargetConfirmation 10、RootShellRequestGate 10、ConfigStoreRootRequest 15，共 65 项，失败/错误/跳过均为 0。测试为内存帧、Robolectric 和既有宿主 Java helper 隔离回归，不取得真实 Root、不执行外设命令。

规范化 [47342917769](https://github.com/133563825as-ai/DSHA-god/actions/runs/47342917769) 成功，官方工具验证 Java token 不变；生成差异仅为五个 launcher 摘要及 runtimeId `a2f0b6dd82c7b1e40e8d24fa8df99477247a0e548a20c1c9319ee4fcf6f1d61f`。新增 util 仍不在选择性 launcher 身份内。早先两次工具下载 HTTP429 和旧 descriptor 阻止测试启动的结果均不计 RED/GREEN，详细过程见 [F01-B 计划](superpowers/plans/2026-12-03-root-request-lifetime.md)。

全量暴露的两项问题均保留记录：1065b5d 的 Source 4566 项中 1 项屏幕策略断言失败，host 的 Facade 行数门禁失败。查询已在 ae7c8bd 归回实际持有生命周期的 HarnessSessionState，HarnessController 恢复为 300 行，未放宽门槛。屏幕失败由新增桥退出测试用普通 Application 初始化并留下全局 PhoneControlCoordinator 引起；b8fe8cd 的直接失效调用用例显示 `DSHA_APPLICATION_SCOPE_UNAVAILABLE`，并非生产策略应当允许绕过归属检查。f040f9f 的测试改用 DshaApp 子类，并成对快照/恢复 coordinator 与 overlay callback；生产检查和 HANDOFF 断言均未放宽。

联合 GREEN：[47502397518](https://github.com/133563825as-ai/DSHA-god/actions/runs/47502397518)，f040f9f 的 RootScope 11 + 屏幕设置 4 = 15 项，失败/错误/跳过均为 0；该运行的规范化只改变一份测试排版，已在 1ee374d 应用。最新生产 runtimeId 为 `d334cc45b76a0cc572c8a6b39c2327e068a502168630a68a6dd95d005884522e`，来自 [47345953726](https://github.com/133563825as-ai/DSHA-god/actions/runs/47345953726) 官方生成，HarnessController 摘要已回到原值。

f040f9f 的 [Source 47502397528](https://github.com/133563825as-ai/DSHA-god/actions/runs/47502397528) 中，unit job `145619526298` 实际执行 4567 项，失败/错误/跳过均为 0；host job `145619526340` 的逐入口回执为 101 个唯一入口全部 PASS。该 run 的格式任务尚未通过，不记为全部门禁成功；1ee374d 只应用上述官方测试排版，后续当前检查另行核对。该阶段仍不是 APK、签名或真机验收。

最终源码/测试提交 `1ee374d5733720140e3b4a47a917f6769b4bc064` 的 [PR Source 47503139484](https://github.com/133563825as-ai/DSHA-god/actions/runs/47503139484) 五任务全部成功：unit `145621789970` 共 4567 项，失败/错误/跳过均为 0；host `145621789900` 的 101 个唯一入口全部 PASS；完整格式、契约和固定输入均成功。[文档 47503139639](https://github.com/133563825as-ai/DSHA-god/actions/runs/47503139639) 成功。同源码另一次 push Source `47503135296` 的格式下载 HTTP429 失败保留为环境失败，不改写为通过。后续文档补记不改变该源码身份。专职 AI 已完整逐行审查本阶段代码、规范化、测试隔离及相关上下文；最终纯文档增量另做绑定复核，不以 CI 代替审查。

现有 peer EOF 侦听仅在 VSCREEN；外接 GET 未新增在途断线/半关闭检测。上述取消测试直接调用生产 cancelScope，不模拟外接传输断线。外接 GET 明确取消信号与合法半关闭兼容仍开放，不能写成“所有断线均即时撤销”。默认 status/discover/inspect host 的 Root 探测未接入这条请求 Scope；即使是上述 scoped host，其 requireReady→rootVerified→普通 RootShell.exec("id") 探测也未绑定 Scope，不能把准备阶段全部 Root 调用算作已完成。桥普通 Root 路由与 guest 的请求域同样未覆盖。

## 未关闭

externalOperation host 的三类结构化外接 helper 最终交付已用同 Root 门串行已发布取消、目标变更与桥/Web 父域撤销；status/discover/inspect、requireReady 中普通 Root id 探测、桥普通 Root、broker、完整操作与审批绑定及其他入口仍未统一，F01 整体仍开放。
F01-A 已移出外设 commit 的磁盘等待，F01-B 移除了此外接最终谓词中的桥/Web 生命周期锁；外接 supplier 仍会进入 TARGET_LOCK 并读取偏好。偏好初始化、读取等待、外接传输取消检测与其他入口的最终提交窗口尚未关闭，不能承诺任意 supplier 都无阻塞或完整 F01 已完成。
Root 新进程关闭与 Strict 已有本轮源码状态机；短信 smsUnavailable 是进程内状态，新进程仍读取磁盘 sms_read。短信保存失败后的跨进程 / 新会话恢复尚未关闭，不能概括为完整 D3 已完成。
前一阶段 broker API 尚未接入该 Root gate，不宣称两者已经组成一个全局授权 owner。
guest/ADB+su 跨进程派发、完整操作与审批绑定、真实 su 等待、全部 UID0 后代回收、D2 递归路径、Scene/MT 高风险操作接线、发布 APK 与完整真机矩阵均未因上述源码测试完成。后续独立 debug 包的有限设备证据见下节，不补齐这些边界。

实现步骤与剩余门槛见 [本轮计划](superpowers/plans/2026-11-29-root01-v2-native-handover.md)。

## 实施裁定

Ruling: 不在本阶段扩改 managed-runtime-inputs.json 的 launcherSources。仓库架构明确 launcherInputs 为选择性启动输入，非完整 Java 摘要；新增三个 util 也不在 runtimeId 的覆盖中。该 manifest 本身参与 DSH archive recipe，修改会引入新的归档/夹具身份。当前源码以 commit 绑定，后续发布必须再绑定整个 APK SHA256/证书；不能拿 runtimeId 替代。若仅改这三个 util，runtimeId 不随之变化是保留风险，后续“关键 Root 源身份覆盖”任务需连同归档证据处理。

## 独立 debug 真机验收（2026-12-10）

源码 `c272c7a3eabc692b66fdcf98fd7a24ea0045d379` 的 [PR Source 48576677894](https://github.com/133563825as-ai/DSHA-god/actions/runs/48576677894) 五任务全部成功：unit `149260464431` 的 713 份 JUnit XML 合计 4567 项，失败/错误/跳过均为 0；host `149260464463` 的 fast 阶段 101 个唯一入口全部 PASS。云端规范化 `48576042968` 成功，独立全 diff 审查 APPROVE；API30 的 `ByteArrayOutputStream.toString(Charset)` 改为等价的字节数组构造，发布 lint 已通过。

[独立测试包构建 48576703786](https://github.com/133563825as-ai/DSHA-god/actions/runs/48576703786) 成功；quick 模式明确跳过完整运行时 patch-chain 和该工作流内的单测，不能以另一个 source-only 流程代替这些发布验证。

| 绑定项 | 实际值 |
|---|---|
| 包名 / 变体 | `dsh.android.client.debug` / debuggable，独立首次安装 |
| 版本 | build359 / `0.2.1-rc.5-20261111.1200-dsh0.2.2-rc.1-SunsetDebug` |
| APK SHA256 | `014ae1ff107863bbfd2b420dad533218a2f43573be1c8dccfcf13c95a22b9161` |
| 测试证书 SHA256 | `257b6b1dd4b5b90e37b0a8275c59980dcd08cd13147e76dd71319db147a25a58`，本次临时测试证书 |
| 设备范围 | Xiaomi 17 Pro Max / Android17 / API37，一台实机 |

本机核对 APK 摘要、aapt2 包身份与 apksigner 签名后安装，未覆盖既有包。`safe` 9 项、`seed-restart` 3 项及 force-stop 后全新进程 `check-restart` 5 项全部 PASS；三个执行 PID 不同。验证磁盘仍保存旧 Root=true/Full 时，新进程有效 Root 仍关闭、策略 Strict，旧值不能生成许可；结束时内部 Root 关闭、Strict，helper 记录 `active=0 lingering=0`。

12 月 10 日阶段未调用 su；当时真实 UID0/STAGED 撤权、管理器授权回收及测试包移除待完成，续验结果见下一节。Scope、父域和 WebLifetime 是生产原语/生命周期模型检查，不是实际桥断线或完整 Web 会话验收；Strict 系统写命令仅交给解析器拒绝，没有执行。上述身份仅用于原生代码测试载体，不代表 Rebirth 正式包验收、全管理器兼容或完整 F01 闭环；原始设备日志不提交仓库。

## 真实 Root 续验及清理（2026-12-11）

用户明确授权仅对上述新测试包临时开启 Root，结束关闭并移除。沿用同一 `c272c7a` APK、设备和证书；KernelSU 管理器 `v3.2.2 (32425)`，只更改 `dsh.android.client.debug`。`Root01DeviceAudit` 的 root 模式共 28 项检查全部 PASS，先由实际生产 `RootShell.exec("id")` 返回 `uid=0`，并验证内部关闭后 id 被策略阻止。

六个场景均经生产 helper 的实际 UID0 检查及 nonce STAGED 握手后，才触发下列失效条件；每场景四项检查通过：已暂存且未提交、完整退出、存在完整结果帧、明确的 `ROOT_REQUEST_NOT_COMMITTED` / exit126 且无业务 `uid=0` 输出。收集无超时、无截断，helper 进程正常退出。

| 场景 | 实测边界 |
|---|---|
| 关闭内部 Root | 旧会话许可不能提交 |
| 内部 Root 关后再开 | 旧许可不能随重新开启复活 |
| Full 切回 Strict | 旧档位许可失效 |
| 撤销请求 Scope | 当前请求拒绝交付 |
| 撤销父 Scope | 实际 helper 配合逻辑父域模型拒绝交付 |
| 停止 WebLifetime | 实际 helper 配合生命周期模型拒绝交付 |

结束回执为 PASS、内部 Root 关闭，清理代码恢复 Strict，helper 记录 `capacity=3 active=0 lingering=0`。随后在 KernelSU 同包详情页关闭超级用户开关并读回未选中，再卸载临时包；卸载返回 Success，包清单精确核对 `dsh.android.client.debug` 不再存在。卸载前后可见进程清单未匹配本轮包或 RootShellMain；既有正式/开发包均保留，未做正式包覆盖安装。

本轮完成的是同一手机、同一管理器、固定 id 的最终交付撤权和临时授权回收。暂存后撤销的是宿主内部授权或 Scope；管理器开关在测试全部结束后才关闭，没有测试管理器在途撤权、su 授权等待或任意 UID0 后代树回收。父域/Web 是模型触发，不是完整桥断线或真实 Web 停止链路；D2/D3、Scene/MT、高风险命令和正式发布验收仍开放，不据此关闭完整 F01。
