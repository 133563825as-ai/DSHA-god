# Root-01 真机隔离验收

用户已提供真机并授权继续测试。手机已只读核对为 Android17/API37；既有 rebirth 包早于当前修复，不能充当本轮证据。

选择：使用现有 on-demand workflow 构建 upstream 的独立 debug 测试包 dsh.android.client.debug（手机当前未安装），只用测试证书，与现有正式/开发包数据隔离。这是原生代码验收载体，不是 Rebirth release APK 验收；不改变候选 release-only 契约。

- [x] 新增仅 debug、自身包名白名单的 Instrumentation；固定命令只有 id，无任意命令参数，不运行历史直接写prefs代替授权的audit。
- [x] 云端编译/签名/校验并核对 commit、APK SHA256、证书、包名；不使用正式密钥，不替换已有包。
- [x] 无Root模式：真实Android配置保存、关开旧许可、Scope/父域撤销、进程重启默认关闭+Strict；内存帧测试不冒充UID0。
- [x] 需要真实Root时，在具体测试包安装后确认该包临时KernelSU授权；只执行id。通过生产startHelper/awaitStaged/writeRootRequest，实际UID0暂存后撤Root/关开/改档/撤Scope/撤父域，核验未提交和helper退出。
- [x] 区分真实helper交付、逻辑父域模型和完整桥/Web生命周期；本轮单机单管理器，不扩写所有机型/管理器、GET断线、完整payload、D2/Scene/MT。
- [x] 测试结束关闭测试包Root授权、内部Root开关回关闭+Strict，确认helper退出后移除仅本轮新装包；私有日志不入Git，公开仅脱敏摘要。

所有构建与项目脚本仍在云端；本机只做设备操作、制品核验和记录。Root管理器临时授权按具体包落实，不静默扩大到已有正式包。

2026-12-10：源码 `c272c7a3eabc692b66fdcf98fd7a24ea0045d379` 的 Source 五任务成功；4567 项单测失败/错误/跳过均为 0，fast host 101 个唯一入口全部 PASS。独立 debug APK 构建 `48576703786` 成功，已核对摘要、签名与身份并首次安装。Android17/API37 真机 safe 9 项、seed-restart 3 项、全新进程 check-restart 5 项全部 PASS；无 Root 调用，最后内部 Root 关闭、Strict、helper active/lingering 均为 0。真实 Root 与最终移除待完成，不计整体验收通过。完整绑定见 [交接记录](../../root01-v2-native-handover.md#独立-debug-真机验收2026-12-10)。

2026-12-11 续验完成：用户明确授权后，仅给新包临时开启 KernelSU。相同 APK 的 root 模式 28 项检查全部 PASS：实际 id 返回 UID0，随后六种 UID0/STAGED 后的内部撤权场景均明确拒绝、完整退出。结束内部 Root 关闭、Strict、slot active/lingering 均为 0；关闭该包 KernelSU 开关并读回未选中后卸载，包管理器确认该包不再存在，既有包保留。这里的暂存后撤权是宿主设置/Scope 撤销，不是管理器在途撤权；本计划内有限设备验收结束，不等于完整 F01 或全部安全边界验收。详见 [续验结果](../../root01-v2-native-handover.md#真实-root-续验及清理2026-12-11)。
