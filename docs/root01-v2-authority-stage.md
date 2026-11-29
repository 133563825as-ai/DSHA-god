# Root-01 V2：原生请求最终提交原语

状态：M0 已核对；M1 基础 API 已编写，等待 GREEN 验证。尚未接入 Root helper，不关闭 F01。

## 基线与范围

- 目标遵循原任务：DSHA-god / integration/sprout，8870fd7cc2b3429ae4cf25a1eaf5756f35ce29b9。
- main b2ed231b165c90339a297e136e476e98ade67f11 是另一个来源基线；不混用测试结果。
- 此 integration 基线不含旧 PR4 的 RootRequestGate；不能直接照搬候选的调用假设。
- RootShell 普通、虚拟屏入口只有入口开关检查；外接 writeExternalRequest 仍是 BooleanSupplier 查询后写 payload。
- ConfigStore 的 Root 开关和档位使用 apply；相关持久化与新会话默认需下一独立改动。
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
4. 在生产 Root 路径验证 A01-A07，另做去保护负控；当前 12 项只是 broker API 级验证。
5. D2 / D3 / Scene / MT 接线另交付，遵循已批准 V2 的操作确认及硬拒绝规则。

## 执行记录

- [x] 同步目标分支与创建隔离工作树，保留旧脏工作树。
- [x] 编写 12 项直接编译生产 broker 的纯 Java 回归；RED 以缺少提交 API 的明确断言为预期，编译 / 下载错误不计有效 RED。
- [x] 云端 RED：fbd786f3d49a24869d295354b7fc06dd8a46cc44，run 46275334873；编译成功，12 项均以 M1_FINAL_COMMIT_API_MISSING 失败，0 项通过。不是既有竞态的复现证明，只是新增 API 的契约反例。
- [ ] 最小 API 实现与 GREEN。
- [ ] 独立完整 diff 复核后才考虑创建 Draft PR；本阶段不合并、不发布、不操作真机。
