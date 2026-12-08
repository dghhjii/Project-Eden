# Project Eden — ACTIVE_WORK

## OAE-01 — DEVELOPING（2026-12-08）
- 基线 `04cd351c243b86594fdead3c4643f70587018717`（F11 已合并，路线 PR #318 已合并）。
- 唯一开发分支 `oae/organization-autonomy-20261208`；当前 HEAD 以远端为准。
- 用户明确：OAE 开发期间禁止全量验收，只做必要定向检查；OAE-03 整体收尾后统一全量验收一次。
- 第一切片：复用 WorldBible.mechanics 的显式 OAE 配置、FactionState 成员与既有 F3 势力行动接受点；严格办公室权限、层级有界无环、无父组织自动授权、旧世界未配置保持旧行为。接入世界审核编辑校验。定向测试已编写，未执行。
- 尚未完成动态职位/成员变更、权力计算、所有其他规则路径的权限接入和运行验证；不把策略基础当作 OAE-01 完成。
- 后续 OAE-02 自主决策，OAE-03 演化与游戏集成；NPL3/WCS/UI2 等待 OAE 正式退出。
- 不使用真实 provider、真实玩家存档、Work/Codex。分支不采用 feature/**，避免旧 CI 普通 push 触发全量；不规避必要检查。

---

# Project Eden — ACTIVE_WORK

## 当前任务：OAE 组织自治（READY_FOR_DEVELOPMENT）

2026-12-08 最新用户决定：F11 → OAE → NPL 3.0 → 世界构筑升级（WCS）→ UI 2.0 → F10。四项功能依次开发并正式退出；F10仍为全部功能完成后的最终真实模型验收，不是新增功能开发。此前冲突排期均为历史。

F11 已合并 main `4987316aea76668374d4c1b9131cf2aee8f3147e`（PR #313），冻结技术验收 SHA `db79b829db20976e5b1b26699c50a6f28d1cc923`，Run 48033509671 三任务通过。合并树与验收树的运行代码/测试/配置/素材完全一致。原 main CI 48037952322 独立状态以 GitHub 实际结果为准。

下一唯一工作：读取 [OAE 专项](docs/OAE_ARCHITECTURE.md)，核对真实组织/权限/自治消费者及缺口，冻结最小实现合同后开始 OAE-01；尚未创建实施分支，不宣称 OAE 已实现。NPL3、WCS、UI2 依次等待。仅普通聊天写入、fake/mock、临时数据库、按完整功能集中验收。

---

历史记录（以下合并前状态已过期）：

# Project Eden — ACTIVE_WORK

## F11 V2.0 技术验收与视觉总览通过（2026-12-08）

**状态：GITHUB_ACCEPTED（冻结候选技术验收通过，素材总览完成）；MERGE_BLOCKED（主分支整合待核查），未正式退出。**

- 候选 SHA：`db79b829db20976e5b1b26699c50a6f28d1cc923`；唯一开发分支：`assets/f11-v2-placeholder-fallback-20261208`。
- [PR #313](https://github.com/dghhjii/Project-Eden/pull/313)；依赖 #312，尚未合并 main。
- [统一验收 Run 48033509671](https://github.com/dghhjii/Project-Eden/actions/runs/48033509671)：三个 job 全部成功。后端 4931 passed、3 skipped、81 warnings、850.03s；Web 单元 37 passed，浏览器集成 8 passed，typecheck/build 成功；Windows 启动、保存、恢复和关闭成功。
- 素材 461 张技术校验通过；[总览 artifact 16156911553](https://github.com/dghhjii/Project-Eden/actions/runs/48033509671/artifacts/16156911553) 生成6页。助手已查看六页全部缩略图，未发现空白、多人物混入或严重裁切等明显阻断问题；存在画风相似、年龄分类视觉偏差等非阻断限制。未逐张精细人工审核，provenance 状态不变。
- 人物立绘功能范围以 [F11 V2 轻量方案](docs/F11_V2_LIGHTWEIGHT_SCOPE.md) 为准；停止题材/背景开发，不补图，不新增架构。
- 合并前核查：main `e4696d13aef502731d638d902fb6756ca865c4ef` 与冻结候选 diverged（ahead 1287 / behind 28），共同祖先 `bd5ad64897b352af1787c8cd0b9a12b96e68d1e4`。不可将当前候选通过结果直接套用到未经核实的整合树。
- 下一步：检查 main 独有变更与候选差异及前置分支链，保护所有已确认变更，按正式合并策略整合；仅按实际影响复验，不能确定影响时扩大范围。保留冻结候选验收证据，不重复无变化验收。未合并前不得标记 COMPLETED。
- 不使用 Work/Codex、不访问真实存档或 provider。唯一普通聊天负责写入。


---

> 以下内容为2026-12-07及更早的历史美术工作记录，仅供追溯；与当前F11 V2轻量范围冲突时，以本文顶部及 F11_V2_LIGHTWEIGHT_SCOPE.md 为准。

### 2026-12-07 — batch02 V1.1 candidate (supersedes prior next-step status)
Produced actual cumulative candidate `Project-Eden-F11-restart-batch02-v11-review.zip` (7,487,323 bytes; SHA-256 `00ee95844ab1e082f5a3fc3d2c4121b4c8289769fc5a2ade1b052dff88112763`; 113 ZIP entries). 24 independent base parts + 12 color variants + 24 expression PNGs + 2 backgrounds = 38 IDs / 62 images. Added standalone ancient courtyard WebP; re-registered 32 shared feature/expression PNGs by V1.1 geometry and cleaned/refined hair; audit against old batch02 shows 17 unchanged images, 44 revised images, 1 added image. Old ZIPs remain unchanged. Measured/estimated bare-head landmarks and construction targets: male T=105 C=346 E=225.5 W=165 w=33 N=285.75 L=315.875; female T=105 C=345 E=225 W=175 w=35 N=285 L=315. Source anatomical landmarks manually estimated on enlarged existing PNGs; geometry_v11.json/hair_v11.json/revision_audit.json record transformations and hashes. No poster-derived coordinates. Female ancient fringe eye-alpha visibility improved from about 45–57% to 93–98% for five expressions. Actual rendered previews v11_*.jpg and PREVIEW.html. Validator passed 38 IDs/62 images; bundled previously verified TypeScript assembler ran 400 seeds, 2,000 expression stacks, 400 outfit switches, 40 matched stacks, both background resolutions, and 1,000 old-version rejection checks. Validator blob matches current branch. Local assembler blob e9fc32515507ba3d9319ee9f5123dd9a9407a6c0 matches earlier recorded repository blob; current path not independently located in this session. Synthetic importer fresh dry-run/apply/repeat no-op and restart-1 conflict rejection verified. Candidate packVersion restart-2 isolates changed bytes; old profiles reject by design, migration NOT implemented. Do NOT overwrite restart-1 or claim old-save compatibility. Current actual render has narrower eyes than the approved generated reference; some hair edges/mixed styles and collar visual details still require review. Not formal art acceptance or Windows/PixiJS in-game acceptance; no raster upload. Next: review real candidate render, resolve visual gaps with documented geometric constraints, authorize and implement safe versioned migration if prior pack/save exists, then seal batch02 before batch03. Retrieve candidate ZIP by filename/hash; do not regenerate from an infographic. F10 blocked.


### 2026-12-07 — approved V1.2 drawing baseline (supersedes V1.1 geometry and candidate status above)
User rejected strict V1.1 eye shrinkage and approved actual repaired independent-layer preview. Read main docs/F11_ART_GEOMETRY_STANDARD.md section 0 before any art work. Male E=239, female E=235; retain original eye dimensions, nasal registered bottom 280/278, crop 14x23/11x18, neutral mouth alpha center 308/305; all transforms already baked in. Manga formulas are construction guides, not mandatory production ratios. Current local baseline Project-Eden-F11-restart-batch02-final-sealed.zip SHA-256 92a1e01f84b94152b1a68823e45f8cdb65b07465ef4cc4b0108c47c20aa81ef7 (restart-2, 38 IDs/62 images). Final format/hash validator passed; 200 sample renders predate final nose alpha normalization, final TS rerun failed to launch. Re-render exact final archive, verify assembler and migration fence before formal technical/game acceptance. No raster upload claimed. Next art expansion batch03 uses V1.2, not historical V1.1 or V3 ratios. Preserve original packs and stable IDs, no silent overwrite. This commit records drawing rules, not product acceptance.
