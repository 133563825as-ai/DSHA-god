# Root-01 真机隔离验收

用户已提供真机并授权继续测试。手机已只读核对为 Android17/API37；既有 rebirth 包早于当前修复，不能充当本轮证据。

选择：使用现有 on-demand workflow 构建 upstream 的独立 debug 测试包 dsh.android.client.debug（手机当前未安装），只用测试证书，与现有正式/开发包数据隔离。这是原生代码验收载体，不是 Rebirth release APK 验收；不改变候选 release-only 契约。

- [ ] 新增仅 debug、自身包名白名单的 Instrumentation；固定命令只有 id，无任意命令参数，不运行历史直接写prefs代替授权的audit。
- [ ] 云端编译/签名/校验并核对 commit、APK SHA256、证书、包名；不使用正式密钥，不替换已有包。
- [ ] 无Root模式：真实Android配置保存、关开旧许可、Scope/父域撤销、进程重启默认关闭+Strict；内存帧测试不冒充UID0。
- [ ] 需要真实Root时，在具体测试包安装后确认该包临时KernelSU授权；只执行id。通过生产startHelper/awaitStaged/writeRootRequest，实际UID0暂存后撤Root/关开/改档/撤Scope/撤父域，核验未提交和helper退出。
- [ ] 区分真实helper交付、逻辑父域模型和完整桥/Web生命周期；本轮单机单管理器，不扩写所有机型/管理器、GET断线、完整payload、D2/Scene/MT。
- [ ] 测试结束关闭测试包Root授权、内部Root开关回关闭+Strict，确认helper退出后移除仅本轮新装包；私有日志不入Git，公开仅脱敏摘要。

所有构建与项目脚本仍在云端；本机只做设备操作、制品核验和记录。Root管理器临时授权按具体包落实，不静默扩大到已有正式包。
