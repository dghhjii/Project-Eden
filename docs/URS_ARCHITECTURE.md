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


## R05 修订：动态权益与制度自治（用户明确要求通用抽象）

本节取代此前 R05 的商业中心定位；保留 R01–R04，不新增商业专用底层系统。世界题材不得作为权益或治理规则的硬编码分支。
- R05A：常设分配的来源可以是 AME 已接受成交贡献，也可以是任意已审核非负整数资源账户及独立可分配额度，按通用游戏时钟跨周期触发。真实资源与额度同时扣减，按权益单位分配、保留储备、按配置的操作权限审核。灵石、财政配额、社团预算与货币共享结算。AME 适配器仍保留，非市场世界无需配置市场。
- R05B：复用 D04 加权法定人数及批准阈值，权益变动的独立主体同意与治理批准不互相替代。修复撤回时 EntityRef 不可哈希的真实回归，按稳定 storage_key 比较。
- R05C：原 investment_policy 是兼容字段名，通用含义为动态权益机会规则；支持市场信号或者任意已审核制度信号、候选资格指标、周期、成本区间和通用行动类别。非财产性资格发行可以零成本且不包含所有权。动态机会绑定已接受状态，使用原 URS 独立同意、冻结报价、现时资格校验、失效和真实结算；NPC 使用 OAE 本地效用及个人目标，不替玩家作决定。当前动态机会主要为权益发行；静态授予、转移、继承仍由 R02 处理。无通用无限证券市场、任意候选生成或全量多维价值定价。
- R05D：D01 根配置新增 opt-in formation_rights。组织创建时依据审核制度为设立组织登记指定权益种类（ownership / revenue / vote / root_authority / use），由明确当前代表行使；可选从真实资源账户转移启动资源，不能凭空增加资源。非产权治理权和使用资格独立于财产，不因负责人更换而改变。既有 D04 读取动态登记的表决权；使用原 D01 回执、实体目录、URS 行、F3 及 SQLite CAS，不建立新组织数据库。权益登记后普通分裂、解散不得无条件销毁权益。当前设立组织为初始唯一权利主体，动态初始登记权益为不可交易的审核配置；新组织的自由融资、联合发起人、自主市场接入、复杂清算仍不宣称实现。
- 兼容：新增配置默认关闭，旧 D04 承诺保持一致；市场/商业兼容字段名称不代表题材专属语义。预算、资格等配置由既有审核流程及后续 WCS 构筑，UI2 下游。不启动全量，不合并 main。

证据：
- R05B 初始 CI 48283796537：109 passed / 2 failed；两项均因 EntityRef 集合不可哈希，已改用 storage_key。
- [CI 48288127127](https://github.com/dghhjii/Project-Eden/actions/runs/48288127127)，候选 `5c89820b4263ec6d0beaae1b8e621d75af313c68`：113 passed / 0 failed / 1 warning，17.53s。含非市场资源周期分配、校园零成本资格发行。
- [CI 48288774965](https://github.com/dghhjii/Project-Eden/actions/runs/48288774965)，候选 `cefedd3bfb201fd4ccdd4ec3c7337507a2709215`：133 passed / 0 failed / 1 warning，12.95s。含企业、朝堂、宗门、校园四类 D01 初始权益与资金、非财产根权力在真实 D04 负责人更换中保持。
- 最新源码/测试候选 `1205bac3fecb2d2fa3e1eab95367fb7a17f41553`，新增通用资源授权、初始账户核对、实际 NPC 自主非市场资格机会、AME 动态机会、非商业组织自治的保存/临时 HTTP 用例。[CI 48289074613](https://github.com/dghhjii/Project-Eden/actions/runs/48289074613) API job 148251448416 已确认 **137 passed / 0 failed / 1 warning，20.56s**；含 NPC 自主非市场资格机会、市场适配发行、保存与临时 HTTP 非商业组织自治。通用 R05 有界实现专项通过，未启动全量、未合并 main。


## R05E — 多层治理与跨组织委派（通用制度扩展）
用户确认按通用原则直接实施。复用 D01、D04、D07、D10、URS 与现有 F3/SQLite，禁止题材硬编码和新治理引擎。
- FormationPolicy 可审核多个初始权利主体、单位及组织代表。设立方持有初始总量扣除审核授予的共同持有单位；例如70/30。初始共同持有是制度授权的无偿登记，不意味着共同持有人被强制出资，也不虚构出资凭证；当前真实启动资源仍由有权设立方转移。
- 动态组织可以使用审核的多职位模板、上级选任的治理席位及席位独立表决选任执行职务；保留必要初始 leader 职位及旧默认单负责人模板。职位、权益、成员身份独立。不同持有者的权重和代表通过原 URS/D04 判定，不按持股比例自动分配席位；董事/总督/长老均是模板职位名称。
- 外部候选必须由当前有权的制度主体代表提名，候选来自该主体的真实成员且存活；候选独立接受、D04 投票达标后，原子登记目标成员和职位及委派来源。不伪造玩家同意。不授予超出目标职位的行动权限。撤任终止该职位对应的委派责任，但不会自动剥夺另有来源的成员或权益身份。未通过的任命不改变成员或权力。动态组织 leader 保持非空，不能直接罢免而不安排继任；其他模板职位可以任免。
- 委派方的利益加入实际 D04 候选偏好及 OAE 本地工作/交易效用。依据现时代表关系、信任、已知功绩及制度份额估计边际效用；不保证绝对忠诚。当前代表可通过现有组织查询读到本方派驻席位及已有权限可知的功绩，不披露私人忠诚度和未知账本。可依法定游戏制度更换或罢免；不新增自动奖金或惩罚、真实政治强制交接引擎，不宣称派驻责任覆盖所有 NPL 行为类型。
- 当前席位和委派来源随原 D01/D04 回放与 D10 组织基线保存。旧 motion identity 对默认无委派来源继续兼容。新任命在 F3 及 SQLite CAS 重核主体、候选、独立表决和成员变化。
- [CI 48291632724](https://github.com/dghhjii/Project-Eden/actions/runs/48291632724) job 148260367300，候选 `b4dd96a7b406ca51832a9f94e990fa5ffce10d9e`：142 passed / 0 failed / 1 warning，30.08s；企业70/30、朝堂及宗门非产权根权力，实际外部提名与候选同意/拒绝、实际董事会任命执行负责人、撤任、信任影响效用。
- 最新候选 `4d03fedbc9de1e09b5904f0db96ad5afe59f6e34` 增加授权监督查询、实际保存/临时 HTTP 以及真实 D10 compactor 恢复验证；[CI 48291956939](https://github.com/dghhjii/Project-Eden/actions/runs/48291956939) job 148261469834：**144 passed / 0 failed / 1 warning，27.90s**，已核实通过。R05E 有界范围冻结；未启动全量、未合并 main。

## 正式退出（2026-12-09）

URS R01–R05E 已正式有界退出：[PR #324](https://github.com/dghhjii/Project-Eden/pull/324) 已合并，实际合并提交 `ed15a269377acc220d39d6526b12f977ac474141`；冻结 PR head `eef4103293e3c15a2258a7df9e5ac072d04e4954`，原 main `1a844ff6a1a0578efad891e0f3671ec21bba159d`，实际 checkout `7f678c4150056cb6c0b7606c7186647a0018c6e1`。[CI 48292854200](https://github.com/dghhjii/Project-Eden/actions/runs/48292854200) 三任务全部 success；API job 148264553728：5352 passed / 0 failed / 3 skipped / 81 warnings，1197.01s，既有 U05 opt-in 1、未声明 effect flag 2；Web job 148264552860、Windows job 148264553508 均 success。compare 核实冻结 head→测试快照及 head→实际合并无文件差异。合并及后续纯文档更新 [skip ci]，不冒充重复 main CI。既有专项 144 passed（不累加）。限制见 URS_ARCHITECTURE：共同持有不强制共同出资，动态权益机会有界，委派效用不覆盖全部剧情类型，不新增自动奖惩；未接真实 provider 或真实存档。下一唯一阶段 WCS。
