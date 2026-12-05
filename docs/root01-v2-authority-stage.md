# Root-01 V2：原生请求最终提交原语

历史阶段：截至 0b313d5，M0 与 broker 基础 API 完成，15 项纯 JVM 契约和去同步保护负控通过。该阶段未接入 Root helper，不关闭 F01。后续原生 Root 接线见 [原生交付记录](root01-v2-native-handover.md)。

## 基线与范围

- 目标遵循原任务：DSHA-god / integration/sprout，8870fd7cc2b3429ae4cf25a1eaf5756f35ce29b9。
- main b2ed231b165c90339a297e136e476e98ade67f11 是另一个来源基线；不混用测试结果。
- 开始本阶段时，此 integration 基线不含旧 PR4 的 RootRequestGate；不能直接照搬候选的调用假设。
- 截至 0b313d5，RootShell 普通、虚拟屏入口只有入口开关检查；外接 writeExternalRequest 仍是 BooleanSupplier 查询后写 payload。
- 截至 0b313d5，ConfigStore 的 Root 开关和档位使用 apply；相关持久化与新会话默认归到后续原生接线阶段。
- ExternalDeviceHost 的目标状态由 TARGET_LOCK 持有；请求 / bridge / Web 和 Root 又有不同 owner。

## 本阶段契约

给现有 CapabilityBroker 增加 commitDispatch(DispatchPermit, String expectedAction, CommitAction)；CommitAction.commit() throws IOException。
同一 broker 的 cancel / revoke / revokeAll 与最终 callback 串行；许可仅一次消费，foreign / null / expired / wrong action 拒绝。callback 开始后抛异常也不可重试。

这是受信原生适配器 API。callback 只允许短小的最终提交，不包含准备、磁盘保存、网络等待、su 审批、或获取其他 owner 锁。
expectedAction 只匹配既有 request.action；尚未实现完整 payload 摘要 / 目标身份绑定，不能当成任意脚本或同 UID 不可信代码的沙箱。

## 后续接线门槛

1. 原 Root gate/wire 与当前基线逐项对齐，不能把旧候选全盘覆盖进来。
2. 目标、取消、bridge / Web 生命周期 owner 在返回撤销完成前，必须使对应 broker 许可失效；不能回退到 late BooleanSupplier 查询。
3. 写明锁顺序，保证 disk / network / helper 等待在提交临界区之外。
4. 在生产 Root 路径验证 A01-A07，另做去保护负控；本阶段原 12 项、扩充后 15 项只属于 broker API 级验证。
5. D2 / D3 / Scene / MT 接线另交付，遵循已批准 V2 的操作确认及硬拒绝规则。

## 执行记录

- [x] 同步目标分支与创建隔离工作树，保留旧脏工作树。
- [x] 编写 12 项直接编译生产 broker 的纯 Java 回归；RED 以缺少提交 API 的明确断言为预期，编译 / 下载错误不计有效 RED。
- [x] 云端 RED：fbd786f3d49a24869d295354b7fc06dd8a46cc44，run 46275334873；编译成功，12 项均以 M1_FINAL_COMMIT_API_MISSING 失败，0 项通过。不是既有竞态的复现证明，只是新增 API 的契约反例。
- [x] 最小 API 实现：6e17bff5193c4f8aee22af0b7d8a8bd41b35f169，定向 run 46275469639 的原 12 项通过。
- [x] c14ce7d6b6072e02834c930f31006350d934ec57，定向 run 46275812325：扩充后 15 项通过；去掉最终提交方法的同步保护，3 项提交/撤销重叠用例精确失败。变异仅在 runner 临时副本，不修改检出与设备。
- [x] tools/test-root-final-commit.py 登记进 host-tests.manifest.json fast 阶段；失败时先输出逐例证据再传播退出码。
- [x] 独立复核提出两项 P2：缺少重叠竞态测试、wrapper 丢失败 stdout；已在 c14ce7d 补齐测试与日志传播并通过云端。复核原结论为 REQUEST_CHANGES，不改写为未经复核的 APPROVE。
- [x] 0b313d5 / Source46276871492 五任务全部通过：源码模式4496项、0失败/错误/跳过；host fast100个入口PASS。先前6e17bff的摘要失败不记通过。
- [x] 云端规范化 run 46276014609 全任务成功；逐项核对产物，仅 commitDispatch 签名换行、对应 launcher SHA256 与 runtimeId 变化。runtimeId 为 88f276eeac74f16e94e0fdb83567733d0bcf91be8401b22c125c86a91053ee4c。
- [x] 本轮完整 diff 复核的两项 P2 已由测试修复：重叠场景加入 3 项屏障回归并经去同步负控命中；wrapper 在失败时先保留逐例输出再传播错误。没有未处理的该次审查问题；无独立复审 APPROVE 声明。
- [ ] 独立完整 diff 复核后才考虑创建 Draft PR；本阶段不合并、不发布、不操作真机。
