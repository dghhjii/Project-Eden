# Project Eden — ACTIVE_WORK

## OAE-01 — IMPLEMENTATION_CANDIDATE / TARGETED_RUNTIME_UNVERIFIED（2026-12-08）
- 远端开发分支：`oae/organization-autonomy-20261208`；F11 后路线基线 `04cd351c243b86594fdead3c4643f70587018717`。实际当前 HEAD 以远端核验为准，上一实现提交 `7abc9ef6a733c92c9d82ae8c52749ea336ec3092`。
- 用户明确：OAE 开发期间禁止全量验收，仅做必要定向检查；OAE-03 整体收尾才统一全量。普通聊天唯一写入者，禁止 Work/Codex、真实 provider、真实玩家存档。
- OAE-01 最小实现：复用 WorldBible.mechanics 中显式版本化组织政策、FactionState 权威成员与 N03 已接受的双方同意记录。统一正式组织/部门/派系/联盟，有界无环父层级；多组织成员；初始办公室、入会/退出、任命/撤职与重入不恢复旧权；无父组织自动授权。F2 通用组织行动、F3 势力行动及现有 JEV 消费者使用同一权限检查；已审核 NPC 自主合作及组织改革身份绑定。实际权力分维度（职位级别、相关实时属性、授权可控资源、真实关系支持），感知权力独立且只基于个人可知证据。未配置世界保持旧 N03/F3 兼容。没有新增权威账本或 schema 版本。
- 最小治理选择：组织成员与职位变化目前复用预审核的 N03 定义（既有最多8条一次性记录），需要各自独立的同意与组织接受事件，不宣称任意自由动态组合已经完成；OAE-02/03 后续接入更通用的本地候选、演化与玩家管理，WCS 后续改进世界生成。
- 新增定向测试：层级与权限、动态 F3/N03 接纳与 JSON 恢复、通用 F2 入口拒绝、实力/影响力与知情边界。测试源码已提交，但当前普通聊天没有可用的仓库执行环境，GitHub connector 未提供 workflow dispatch；不能宣称 pytest 通过。必要验证：`cd apps/api && python -m pytest tests/test_oae_organization.py tests/test_npl2_n03_social_information.py tests/test_group_operation_handler.py -q`，仅专项，不触发全量。
- 下一动作：先获得上述必要的定向运行证据并按真实失败修复；不要重复 OAE-01 已实现的基础代码，不宣称正式验收。OAE-02 自主决策与 OAE-03 演化/游戏集成后再进行 OAE 整体统一验收。NPL3/WCS/UI2 等待 OAE 正式退出。
