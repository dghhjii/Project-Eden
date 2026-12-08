# Project Eden — ACTIVE_WORK

## 当前 F11 V2.0 实施状态（2026-12-08）

**状态：代码与素材正在开放 PR 中，尚未合并 main、尚未正式验收。** 唯一现行架构：[F11 V2 完整人物立绘](docs/VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md)。无正式旧游玩存档，F11 不做 V1 外貌迁移；保留 V2 新档自身固定绑定与恢复能力。

### 远端位置
- 实施分支：`assets/f11-v2-placeholder-fallback-20261208`
- 当前 HEAD：`26cebcf2fa426ac0cd7ea8b1747bd4ce538d510e`
- PR #313：开放 Draft，依赖 PR #312 的基础代码分支；未合并。
- PR #312：基础代码 PR，未合并。
- PR #311：V2 权威架构文档 PR，未合并；M12 起 5×5 源矩阵修订已写入。
- PR #315：背景独立化与旧组合器清理已并入 PR #313 分支，现已关闭为被替代 PR。
- PR #313 base 为 `feature/f11-v2-full-portrait-foundation-20261208`；不得假设任一 PR 已合并 main。

### 已实现但未最终接受
- 461 张候选透明立绘入库：女性318、男性143；青年221、中年165、老年75。全部512×768 RGBA。
- 前后端 V2 manifest 严格校验；461张PNG、SHA-256、provenance 与目录一致性检查。
- NPC按显式性别/年龄段筛选，并按本存档实际分配次数优先选择最少使用图；信息不全时不猜年龄，回退占位。
- NPC立绘ID固定持久化；缺图回退不覆盖原ID。
- 玩家可视化图库、性别/年龄筛选、懒加载、预览和安全自定义图片导入。
- SceneStage最多5人、按角色ID高亮发言者、其他角色变暗；背景清单与人物图库分离。
- 旧 LayeredPortrait / portraitAssembly / portraitPack 运行时已清理；旧R3 PNG和清单仅保留历史审计，不计入V2。
- V2离线素材流水线支持3×3、5×5、手工裁切框、绿幕去底、512×768 RGBA、稳定追加ID、重复哈希拒绝、manifest/provenance和整包验证。M12起用户已改为5×5源矩阵。

### 定向验证（不代表项目全量验收）
- 最新 F11 专项 Run `48020159794`：API/Web均成功。
- API：36 passed；含NPC分配、并发、跨场景固定、不同存档隔离、年龄约束、上传校验、3×3/5×5/不规则素材处理和目标差额测试。
- 461张PNG与来源provenance验证通过；目标差额报告：461/500；新增67、备用28、净增39。
- Web：typecheck、人物/背景清单单测、真实浏览器流程、production build通过。
- 开发期间只运行当前功能专项，不运行项目全量测试；**仅F11整体收尾时统一进行一次全量测试**。
- PR #315 分支同步曾因 `feature/**` 推送规则自动启动一次完整CI（Run `48013237021`）；不是主动验收、不计入F11结论。后续只在 `assets/**` 实施分支工作，避免再次触发项目全量CI。

### 素材缺额
- 目标：男200/女300；青年250/中年175/老年75。
- 当前男143，需新增男57（青年19、中年26、老年12）。
- 当前女318，需新增女青年10；女中年多16、女老年多12，后续28张转为备用候选，不计入正式500。
- 当前461张 provenance 全部为 candidate，尚未逐张人工批准，不能称为500张正式成品。

### 下一步
1. 继续补齐素材缺额并完成人工快速审核。
2. 完成跨场景、读档、并发、缺图回退专项覆盖。
3. F11整体收尾后统一执行一次项目全量验收；在此之前不运行全量测试。
4. F11正式退出后才进入F10。


## 历史交接（已被2026-12-08 V2设计覆盖，不得当现行F11目标）

## 最新执行覆盖：2026-12-07 V1.4 / R3 已获用户美术确认

当前第一批已封存；权威 [F11 美术规范](docs/F11_ART_GEOMETRY_STANDARD.md) 第0R节和第0A节。男女头部以 R2 的下巴点一次性等比缩至80%，全套独立头部零件已烘焙，身体/服装尺寸不变。封存文件 `Project-Eden-F11-V13-Batch01-R3-Sealed.zip`，8,390,920 bytes，SHA-256 `b82f02b146b8448f3a899fd350c3257919da9075b79fb21782c758bce7706462`，packVersion `v13-batch01-review-r3`；29 ID/61 图，22 基础件+6 色变+32 表情差分+1 背景。用户确认后 61 图字节不变，审核元数据已更新。真实仓库校验器/组合器（F11 HEAD ac33648f4eee039ccdfe9d7cba2f2ab34144b0ec）重跑 29 ID/61 图、200 seeds、1000 表情栈、200 换装、160 实际合成通过；模拟仓库导入/重复导入 no-op 通过。尚未提交二进制、验收真实游戏、迁移旧版存档；眼型主要以虹膜色区分，轻微颈领接痕，校园映射待修。

下一步：按第0R节从实际 R3 封存 ZIP 累计制作第二批古代发型、服装及背景，保留已有61图及 ID/哈希，真实合成供用户确认。资产提交前核实远端 F11 分支及已安装版本；禁止覆盖旧存档/资产和重复缩头。八批目标176基础件/60背景不变，历史交接仅供审计；F11 未正式退出，F10 仍阻塞。普通 ChatGPT 唯一开发写入者；不使用 Work/Codex。

## 历史交接（非当前美术任务）

2026-12-07. F11 DEVELOPING; actual development branch feature/f11-modular-portrait-20261207. Remote HEAD is authoritative; pre-art-standard checkpoint 0e7a4790feab709f2c81c72e7f768dea693bee11. F9 accepted 7f2d9e16974e300a97e53104d1b55ebca21b8b07 (CI 47720491965). No main code merge. Ordinary chat sole writer. OpenCode asset-only local import/push handoff only after chat stops writing; no source/test/config edits or concurrent writes. No Work/Codex, real providers/saves.

**Current mandatory art baseline:** [F11_ART_GEOMETRY_STANDARD.md on main](https://github.com/dghhjii/Project-Eden/blob/main/docs/F11_ART_GEOMETRY_STANDARD.md), updated to V1.2 by 476b4ea48b1043dbf52caac0596fac4cd2faf664; section 0 is authoritative: manga construction as guides, approved real-layer Galgame landmarks and drawing workflow; no forced five-eye scaling or poster-derived geometry. User abandoned previous three art batches and restarted; old pilot-1 artwork/coordinates are historical only. Keep current modular software architecture. New pack restart-1, batch01 V3: Project-Eden-F11-restart-batch01-v3-import-ready.zip, SHA-256 90a07dd8a42f772d8f0f1c94daaa0da383452c8b371c804759dd13dae66468a7. 18 independent base parts, 6 color variants, 24 expression PNGs, 1 background = 25 IDs / 49 images. User approved refined eyebrow/eye direction. V3 anchors are historical audit data only; retain original files/IDs/hashes, never reapply offsets or silently overwrite. Obtain the actual ZIP from chat/library; do not rebuild from poster.

Code: manifest/assembly, layered rendering, SQLite v11 actual-ID persistence, player editor/CAS/restore fence, CORS and offline art validator implemented. Application tests not executed. V3 archive records repository validator PASS, 200 seeds, 1000 expression stacks, 200 outfit switches, background resolution, synthetic repo dry-run/apply/repeat no-op. Residual slight collar seams/limited female outfit resolution; not Windows/PixiJS in-game acceptance. Remote branch asset manifest path returned 404 before this documentation update; no raster upload claimed. Prior pilot test evidence historical only for its original scope.

Next: batch02 ancient candidate already supplied as Project-Eden-F11-restart-batch02-review.zip (24 independent base parts, 12 color variants, 24 expression PNGs, 1 modern background, 61 images). Ancient background missing, some hair combinations need refinement. User approved generated ancient male/female five-expression reference direction, not independently composited pixels or measured final coordinates. Apply V1.1 section 0 to candidate copies of shared face/features and all five expressions, verify actual independent layers and cumulative assembly for modern and ancient, record landmarks and hashes; do not use previous nose/mouth shifts or the temporary 45% formula. No new production geometry or pack acceptance claimed. Preserve existing V3 IDs/hashes until authorized versioned migration; keep cumulative ZIP and eight-batch 176-base/60-background scope. Authorized asset-only import/push of reviewed art remains pending; check actual branch HEAD, clean tree and old pack/save compatibility first; never force overwrite. Return actual SHA and validation evidence, verify remote assets and integrated game display before F11 exit. Role/age lifecycle only on authoritative facts. F10 blocked. Always read main DEVELOPMENT_ENTRY.md and this actual branch ACTIVE_WORK before writing.


### 2026-12-07 — batch02 V1.1 candidate (supersedes prior next-step status)
Produced actual cumulative candidate `Project-Eden-F11-restart-batch02-v11-review.zip` (7,487,323 bytes; SHA-256 `00ee95844ab1e082f5a3fc3d2c4121b4c8289769fc5a2ade1b052dff88112763`; 113 ZIP entries). 24 independent base parts + 12 color variants + 24 expression PNGs + 2 backgrounds = 38 IDs / 62 images. Added standalone ancient courtyard WebP; re-registered 32 shared feature/expression PNGs by V1.1 geometry and cleaned/refined hair; audit against old batch02 shows 17 unchanged images, 44 revised images, 1 added image. Old ZIPs remain unchanged. Measured/estimated bare-head landmarks and construction targets: male T=105 C=346 E=225.5 W=165 w=33 N=285.75 L=315.875; female T=105 C=345 E=225 W=175 w=35 N=285 L=315. Source anatomical landmarks manually estimated on enlarged existing PNGs; geometry_v11.json/hair_v11.json/revision_audit.json record transformations and hashes. No poster-derived coordinates. Female ancient fringe eye-alpha visibility improved from about 45–57% to 93–98% for five expressions. Actual rendered previews v11_*.jpg and PREVIEW.html. Validator passed 38 IDs/62 images; bundled previously verified TypeScript assembler ran 400 seeds, 2,000 expression stacks, 400 outfit switches, 40 matched stacks, both background resolutions, and 1,000 old-version rejection checks. Validator blob matches current branch. Local assembler blob e9fc32515507ba3d9319ee9f5123dd9a9407a6c0 matches earlier recorded repository blob; current path not independently located in this session. Synthetic importer fresh dry-run/apply/repeat no-op and restart-1 conflict rejection verified. Candidate packVersion restart-2 isolates changed bytes; old profiles reject by design, migration NOT implemented. Do NOT overwrite restart-1 or claim old-save compatibility. Current actual render has narrower eyes than the approved generated reference; some hair edges/mixed styles and collar visual details still require review. Not formal art acceptance or Windows/PixiJS in-game acceptance; no raster upload. Next: review real candidate render, resolve visual gaps with documented geometric constraints, authorize and implement safe versioned migration if prior pack/save exists, then seal batch02 before batch03. Retrieve candidate ZIP by filename/hash; do not regenerate from an infographic. F10 blocked.


### 2026-12-07 — approved V1.2 drawing baseline (supersedes V1.1 geometry and candidate status above)
User rejected strict V1.1 eye shrinkage and approved actual repaired independent-layer preview. Read main docs/F11_ART_GEOMETRY_STANDARD.md section 0 before any art work. Male E=239, female E=235; retain original eye dimensions, nasal registered bottom 280/278, crop 14x23/11x18, neutral mouth alpha center 308/305; all transforms already baked in. Manga formulas are construction guides, not mandatory production ratios. Current local baseline Project-Eden-F11-restart-batch02-final-sealed.zip SHA-256 92a1e01f84b94152b1a68823e45f8cdb65b07465ef4cc4b0108c47c20aa81ef7 (restart-2, 38 IDs/62 images). Final format/hash validator passed; 200 sample renders predate final nose alpha normalization, final TS rerun failed to launch. Re-render exact final archive, verify assembler and migration fence before formal technical/game acceptance. No raster upload claimed. Next art expansion batch03 uses V1.2, not historical V1.1 or V3 ratios. Preserve original packs and stable IDs, no silent overwrite. This commit records drawing rules, not product acceptance.
