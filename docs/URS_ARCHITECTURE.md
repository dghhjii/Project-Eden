# URS — 通用权益与制度权力来源（2026-12-09）

## 目标与阶段
用户授权开发；在已验收 AME E01–E04 基线上开展，不重复 AME、OAE 或 WCS。拟议顺序 AME → URS → WCS → UI2 → F10；正式顺序待 URS 完成后更新主分支权威入口。本分支独立，不提前开发 WCS 或 UI2，不修改 main。四项增量设计以 U05=100 初估 8/10/15/7，总40，非实测；优先完成可运行最小纵切。

| 模块 | 范围 |
|---|---|
| R01 | 审核权益池、持有者与对象、独立所有/收益/票权/根授权/资格，组织持股、精确间接权益、初始快照及恢复 |
| R02 | 有偿转让、批准授予、继承、增发稀释、实际资金收益分配；复用 F2/F3、URE U08、既有资金与库存 |
| R03 | D04 多治理机构及动态表决权来源，股东选董事、董事任免经理；组织授权代表、多级控制链、监督/撤权及NPC投资和自治；复用 D03–D09 |
| R04 | 跨题材、保存/回溯/重放、D10–D13 既有压缩和调度、WCS/UI2 最小数据投影；整阶段统一验收 |

## 权威边界
WorldBible 仅保存明确审核的初始配置和制度；WorldState 的 EntityState 权益池保存实际权益，不建第二 SQLite、货币账本、职位或成员表。R01 实际实现锁定初始配置与状态一致性；R02 需要将这条只读限制扩展为 F3 独立重算的接受变更和持久回执，不能直接删除防篡改验证。份额是整数单位，经济比例用精确有理数计算；仅 UI 做显示舍入。每一项权利可独立表达，不将股权比例当作实际管理权限。后续分红只在明确批准、存在可分配收益和资金时转账；利润不等于现金余额，市场成交不等于净利润。不得凭空增加资金、重算同一分红、替玩家表决或强制 NPC 意图。

R01 原生配置实体 kind=rights_pool，component=eden_urs_rights，动态 component=eden_urs_rights_state。主体为 character/faction，对象为已定义的组织或非人物资源实体；拒绝以人为产权对象。share/exclusive/eligibility 三类，所有/收益/票权可绑定一池或分别配置；一对象一权利最多一个池，V1 暂不支持同权多级类别股份。根授权独立、唯一且不可普通交易；资格不是份额。持有不要求任职、成员身份。64池、每池100持有人、10^9整数单位、组织持股 DAG（拒绝循环）、不扩大原100角色/50组织边界。间接经济权益不是实际控制，不自动授予行动权限。当前只允许审核时已存在的对象及主体；运行时新实体绑定和生命周期保护须由 R02/R03 补足。旧无配置世界保持原行为。

## 题材合同
企业：持有股权即享其权利，但股东不是公司资产直接所有者。公司独立资产、资金及治理；非员工股东可依法定游戏制度投票；董事会和管理层分别授权。母公司作为子公司股东经授权代表表决；持股不是行政隶属。层层分红实际转移现金。少数股东不自动成为控制者。
朝堂：皇位为非交易根授权，不是国家股权。任命、封赏、行政/军事/财政授权与私人收益分离；依法定制度继任，名义权限与实际执行分离，架空或抗命需要真实规则，不能自动绕过 F2。
宗门：宗主资格、长老议事、资源收益和使用资格彼此独立；贡献和实力影响竞争但不直接生成制度权限。
校园与都市：成员选举资格、公共预算、场所使用、共同财产和家族企业；亲密关系与个人意愿不属于可占有权益。

## R01 当前交付
权益定义、校验、初始化、恢复、非成员持有、独立票权、精确间接持股、根授权/资格、负例与临时/保存 HTTP 定向测试已提交。只读计算尚不是动态权益交易或治理消费者；本阶段不宣称能实际罢免董事、收购、分红或自动皇位继承。测试待定向运行证据，禁止称已验收；不触发全量。


## R02–R04 implementation checkpoint (2026-12-09)
R01 targeted job 148214596967, run 48278532702, passed on its earlier candidate; not a current-tree acceptance claim. R02/R03 production code and R04 integration changes are on the same URS branch. R04 adds the player's own-rights local projection (权益 查看), reserved server choices, saved CAS electorate rebinding, N03 authority-change bypass rejection, and turn serialization between URS signatures and D04 motions. The current targeted candidate is `a7abbfc529413d5c1ae77d87c78f6f57bf4ecc06`; includes new cross-genre, money conservation, board separation and saved/ephemeral HTTP tests, plus existing D04/D09, AME and resource tests. Results pending; no unified/full acceptance, no main merge.

Bounded implementation contract:
- Rights transactions use immutable reviewed one-shot terms, independent consent from actual principals/authorized representatives, actual cash account changes and replayable receipts. Issue/distribution requires all current holders and an authorized organizational representative, a deliberately conservative V1 approval rule (not a claim that every corporate charter requires unanimity). Dividend budget is an explicitly configured independent surplus account; AME cash balances are not automatically recognized as distributable profit. A completed term cannot repeat; a different term cannot interleave with a pending term in the same pool. Pending consent now supports explicit withdrawal, objective representative invalidation and 1440 game-minute expiration with fresh signatures. Dynamic term generation, recurring distributions and changing standing approval policies are not implemented.
- Root-authority succession uses reviewed successor/actual death, not ordinary sale. Ownership and vote pools may be independent. D04 chooses shareholder/root or board electorate by office, with live representative permission, exact unit weights and existing candidate consent and office replay; does not grant shareholders direct managerial permissions. Board vacancies block board voting until filled. Majority chain is potential institutional control, not guaranteed effective obedience, nor direct control of subsidiary accounts.
- R04 uses existing EntityState/WorldState and SQLite CAS, with at most 64 signatures per pool, no independent clock or database. No claim of full-scale or long-run performance acceptance, automated WCS construction, dedicated UI2 dashboard, dynamic new-entity rights registration or automatic group consolidation. WCS/UI2 remain downstream. Remaining verification includes life/succession and multi-layer distribution, stale consent recovery, long-run/pruning/rewind and actual representative succession; R04 must not be marked complete until required scope is verified or explicitly bounded by the user.


### R04 targeted evidence
[CI 48280747959](https://github.com/dghhjii/Project-Eden/actions/runs/48280747959), API job 148222344442: exact checkout and git rev-parse `a7abbfc529413d5c1ae77d87c78f6f57bf4ecc06`, **88 passed / 0 failed / 1 warning, 10.99s**. Scope: R01–R04 rights tests, cross-genre transfer and real cash, issuance/dividend budget, external holder governance and permission revocation, organization representative and majority chain, saved/ephemeral HTTP, D04/D09, AME, orders and domain resources. No full suite. Additional integration-only tests on `36bcffaf5eda9c15b24e87f66fcdb4ed4ff9abf3` (life-expiry succession, group layered cash and 48 accepted clock turns): CI 48281059595 pending. Do not add counts across candidates; subsequent evidence supersedes the first run when available.


### R04 continuation: consent recovery, representative handover and event pressure
- [CI 48281059595](https://github.com/dghhjii/Project-Eden/actions/runs/48281059595), API job 148223438312: **91 passed / 0 failed / 1 warning, 9.13s**, candidate `36bcffaf5eda9c15b24e87f66fcdb4ed4ff9abf3`. Covers actual lifespan succession, layered distributions and 48 accepted clock turns.
- [CI 48281719317](https://github.com/dghhjii/Project-Eden/actions/runs/48281719317), API job 148225774380: **95 passed / 0 failed / 1 warning, 13.06s**, candidate `e9b95ca97135d7f804045fc1d779fb66ebb3cc57`. New tests cover explicit withdrawal, objective expiration, actual D04 representative replacement, and actual saved checkpoint rollback of money, units and signatures.
- The pending consent reset is an append-only journal event, not a trade or new NPC consent. Automatic expiry uses the first prior signer as evidence, not a voluntary action; explicit withdrawal requires the current principal/representative. A reset never mutates the cash or cap table; all required consents must be acquired again. Existing signature serialization/IDs preserved. One journal slot is reserved for completion/reset. Completed terms remain one-shot.
- Additional production fixes: saved CAS replay no longer incorrectly simulates an unsaturated event history by removing its new receipt; it can reinsert one genuinely evicted previous event into the detached candidate only. Added real F3 200-event pressure, board appointment, changed voting-control/stale motion, 64-pool configuration boundary tests. Latest production/test candidate `33d9242b035b48f2a52eba2fcbae746b6039fc38`; latest run not yet confirmed when this checkpoint was written. No full suite or merge. No claim of unlimited-scale performance or recurring autonomous finance.


## R05 — 动态权益与资本自治（用户 2026-12-09 批准开发）

R04 latest [CI 48282142624](https://github.com/dghhjii/Project-Eden/actions/runs/48282142624) candidate `33d9242b035b48f2a52eba2fcbae746b6039fc38`: 99 passed / 0 failed / 1 warning, 15.37s. R05 is an incremental extension on the same branch, not a new economy/governance engine. No full acceptance or main merge.

- **R05A** (implemented, first targeted PASS): reviewed `standing_distribution` per revenue pool; use real accepted AME seller quantity/price and reviewed cost, subtract actual outward market cashflows, cap by distribution rate, maximum payout, and minimum real cash reserve. Reject market subsidy and other related AME markets to avoid overstating the covered contribution. No accounting-profit assertion, no fictional wages/costs, no automatic profit from raw balances. One payout per accepted turn, at most once for a particular latest market period; requires a current authorized non-player representative with D09 trade/debit permission; passive recipients need not hold office. Exact integer largest remainder, cash moves only once, no second cash ledger. Cursor is bounded to latest payout and cumulative amount in existing rights row, immutable under R02 signatures, CAS independently recomputes accepted cash movement and receipt. This is a standing reviewed mandate, not a new shareholder vote. On continuously due market turns, or if a period is missed due to limits/authority, no historical catch-up from overwritten AME periods. No complete accounting profit, accumulated loss carryforward, multi-market cost ledger, periodic group cascading or arbitrary policy editing. First targeted [CI 48283286606](https://github.com/dghhjii/Project-Eden/actions/runs/48283286606), candidate `1138764f361479fdbb6c61444c638bd33632a39a`, 106 passed / 0 failed / 1 warning, 16.34s.
- **R05B** (source and tests submitted): opt-in `financial_approval=charter` binds actual bundled URS vote units and D04 reviewed vote/quorum thresholds for issue and distribution; default remains prior unanimity. Use shared D04 weighted_approval math, independent issuer and subscriber consent still mandatory, do not silently sign for minority shareholders. Positive signatures suffice only when actual weighted thresholds pass; current signing principal may withdraw a pending attempt. Minority retains proportionate distribution; no direct arbitrary asset spending. Separate revenue/vote pools not yet supported for charter finance. Preserve previous D04 commitment when new fields are default. Requires targeted verification.
- **R05C** (remaining): discover bounded reviewed investment candidates from real AME returns/cash, OAE decision utility, representative rights; no arbitrary NPC money creation or forced player consent. Independent dynamic investment offer and exact price/units binding, expiry and finite journal. Prefer bounded generation on current existing pools, not unlimited securities market.
- **R05D** (remaining): connect actual OAE D01 organization creation to initial entitlement registration and funding; preserve source organization/member/role separation, account conservation, historical replay/compaction, old saves and rewind. Do not infer ownership from leader/member alone. Reuse F3, OAE and existing entity/SQLite store. Test complete capital autonomy slice, including limits; WCS/UI2 downstream.
