> **历史规范：** 本文已被2026-12-08的 [F11 V2轻量收尾方案](F11_V2_LIGHTWEIGHT_SCOPE.md) 取代，保留原文供追溯，不作为现行生产或验收任务。

# Project Eden — F11 Visual System / Modular Portrait Production Plan V1.1

> Status: **USER-CONFIRMED DESIGN BASELINE (2026-12-05); implementation deferred until F11.**
> Original modular direction approved 2026-12-01. The subsequent 35-round design discussion and the user's final expression amendment supersede the earlier open product choices. This is documentation only, not implementation or acceptance evidence.
> Authority: [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md), especially §0.16; [ROADMAP.md](ROADMAP.md); [SCENE_GRAPH.md](SCENE_GRAPH.md); [AGENTS.md](../AGENTS.md). Formal order: URE 2.0 → NPL 2.0 → F9 → F11 → F10. Do not interrupt the current feature or start F11 early.

> **2026-12-07 V1.3 美术生产修订（强制）：** 以 [F11 美术规范 V1.3](F11_ART_GEOMETRY_STANDARD.md) 第0A节及保留的 V1.2 第0节几何坐标为准。仅男女两套装配基准；同组新增脸型不得要求重复制作五官/头发/服装/饰品。全新第一批61图（22基础件、6颜色、32表情差分、1背景），计入原176基础件/60背景总目标。旧批次仅历史审计。独立部件实际合成、真实ZIP及用户视觉确认后才扩量；软件架构与正式验收规则不变。

## 1. Product goals and boundaries

Eden is a story-first, local Windows 2D Galgame with limited simulation, not a whole-world simulator. Reuse original modular waist-up portrait parts across imported worlds and genres, rather than generating a separate complete portrait for every NPC. Minimize total engineering, art production, rework and maintenance cost. React owns the scene UI and PixiJS owns the 2D stage; reuse the existing renderer and scene contract. Art never becomes a second authority for story, identity, time, world state or rule settlement. No runtime image-generation or extra language-model calls for art selection/composition. All game providers remain fake/mock through F11; in-chat original art production is not game-provider validation. F10 is last and requires formal F11 acceptance.

Art direction: original clean Japanese anime/Galgame character art, soft rounded shapes, expressive refined eyes and hair, cel shading with modest gradients; more detailed Japanese animation backgrounds. Do not reproduce a named copyrighted character or copy a particular artist. The prior bespoke-major-character proposal is not approved for V1: no preset complete face/person templates. Existing legacy assets remain readable for compatibility, not a new bespoke production pipeline.

## 2. Confirmed 35-round decision register

| Round | Choice | Frozen product decision |
|---|---|---|
| 01 | A | Independently randomly select compatible parts; no preset faces, weighted rarity or per-NPC image generation. |
| 02 | B | Simple compatibility groups/tags; avoid pairwise matrices. Reuse existing authoritative demographic/identity constraints. |
| 03 | B | Persist actual selected part IDs, not merely seed or rendered image; version configuration. |
| 04 | A | One standard waist-up pose, light body turn (approximately 10–15°), face near frontal; avoid complex visible hands. |
| 05 | B, amended 2026-12-05 | Exactly four supported emotional presets: **happy (开心), angry (愤怒), sad (悲伤), surprised (惊讶)**. |
| 06 | A | Swap complete outfits, not independently selectable sleeves/collars/outerwear. |
| 07 | B | One male and one female base body geometry, same standard pose; no extra body-type or age geometry in V1. |
| 08 | B | Independently selectable compatible front and back hair layers. |
| 09 | A | Paired eyes as one part, paired eyebrows as one part, nose and mouth separately. No internal eye-component editor. |
| 10 | B | Three prefabricated matching skin tones for face, neck, body and exposed skin. |
| 11 | B | Offline batch-produced hair/eye color variants; match front/back hair colors; no runtime recoloring. |
| 12 | B | Shared facial assets plus small age-feature overlays such as wrinkles, beard and gray hair. |
| 13 | B | Few independent accessories in fixed head/face/ear slots, at most one per slot; complex accessories integrated into outfits. |
| 14 | A | Broad outfit packs: Eastern ancient, Western ancient, modern (campus/business), sci-fi. Wuxia/xianxia reuse Eastern ancient with suitable tags. |
| 15 | B | Approximately 176 base portrait components; variants are additional. |
| 16 | B | Standard reference sheets plus category-batch original generation, offline processing and QA. |
| 17 | A | Direct transparent layer rendering using the existing renderer; no dedicated full-composite cache unless measured need arises. |
| 18 | B | Allocate appearance on first required display; persist selected IDs. No separate importance classification. |
| 19 | A | Identical transparent canvases with fixed positions; offline alignment, no runtime intelligent alignment. |
| 20 | B | Outfit matching by existing world theme and role tags; same-theme general fallback. |
| 21 | B | Player random appearance plus simple manual part selection and preview; no deformation sliders/dragging. |
| 22 | B | Change NPC outfit only on formal identity/role transition; preserve identity-defining appearance. |
| 23 | B | Update age features when existing age stage changes and next displayed; no continuous aging algorithm. |
| 24 | A | Injuries represented only by text/state; no injury overlays or wound art. |
| 25 | A | Portrait parts: 512 × 768 transparent canvas. |
| 26 | A | Reusable static background library, selected by scene/world tags. No runtime image generation or new environmental effects system. |
| 27 | B | 60 backgrounds (allocation below). |
| 28 | B | Detailed Japanese animation background style. |
| 29 | B | 1920 × 1080 (16:9) background resolution. |
| 30 | B | PNG for portrait layers; high-quality WebP for backgrounds. |
| 31 | B | Classified folders plus JSON manifest; no separate asset database/editor. |
| 32 | A, amended 2026-12-07 | Validated original PNG/WebP directly versioned in GitHub and bundled with project; separate local pack optional. No Git LFS or asset server. |
| 33 | B | Simple Python batch processing plus human visual inspection; no fully automated AI art pipeline. |
| 34 | B | Small prototype first, verify in game, then batch-produce. |
| 35 | B, current workflow applies | One complete functional batch acceptance under G01–G10. |

The final expression amendment replaces the former calm/smile/anger/surprise list; sadness is mandatory and calm is not a fifth emotional preset. The existing neutral/unknown placeholder and legacy expression compatibility are fallback behavior, not additional required expression artwork.

## 3. Portrait standard and catalogue

Use two standard drawing reference bodies (not preset NPC faces), one common camera/pose, fixed landmarks for eyes, mouth, head, neck, shoulders and attachment positions. All final layer PNGs use the same 512×768 canvas and transparent margins. No runtime geometry, arbitrary offsets, resizing of individual facial features or smart alignment. Validate line weight, palette, alpha edges, clipping and appearance at actual 16:9 scene-slot display size. The following counts are the approved approximate production baseline, not proof of existing files or an exact number of output files.

| Base component | Planned count |
|---|---:|
| Male/female base body | 2 |
| Face shapes | 10 |
| Paired eyes | 16 |
| Paired brows | 10 |
| Noses | 6 |
| Mouths | 10 |
| Front hair | 24 |
| Back hair | 24 |
| Whole outfits | 48 |
| Accessories | 16 |
| Age features | 10 |
| **Total** | **176** |

Skin-tone, color and expression variants are additional derived assets, not included in the 176. Verify efficient mask-based offline recoloring and the required variant count during the pilot; no guaranteed perfectly interchangeable generation. Do not multiply variants blindly. Child-specific geometry is deferred; do not claim adult geometry accurately depicts young children. The actual age-stage boundaries come from existing world data, not a new demographics simulator.

### 3.1 Layer and compatibility contract

Use simple fixed layer groups: back hair, body/neck, whole outfit, face, facial features, front hair, fixed-slot accessories and age features. Exact painter order/occlusion (including hair over collars and head accessories) is a prototype-validated engineering detail. A whole outfit may require internally registered layers for occlusion but remains one selectable outfit ID; do not expose clothing subparts or create arbitrary per-character transforms. Prefer compatible groups for body, head, front/back hair, skin/color, theme, role and accessory slot; reject invalid candidates before random selection. Use simple manifest tags rather than a combinatorial exception table. Cross-genre outfits require the world profile to allow them.

### 3.2 Four expression presets

Use happy / angry / sad / surprised only as the four V1 emotional artwork targets. Choose compatible variants of paired eyes, brows and mouth that preserve identity-defining geometry. Do not replace the entire face, alter stable part IDs, or add lip sync, expression interpolation or animation. Temporary scene expression is presentation-only. Existing unknown/neutral expressions and old saved values must remain safe through a documented deterministic fallback to base appearance or existing placeholder; no fifth required expression pack. Exact mapping of legacy ScenePlan values must be audited when F11 begins; do not change the existing API enum in this documentation update.

## 4. Appearance generation and lifecycle

At the first required display, read the existing NPC identity, age, sex/body eligibility, world theme and role; construct valid candidate groups, sample compatible parts locally using an explicit reproducible seed, and persist actual chosen IDs and a version. The actual IDs, not re-running the random seed against a changed catalogue, are authoritative on reload. Avoid weighting/rarity systems, extra demographic simulation or preallocation of appearances for unseen NPCs. All displayed NPCs use the same modular mechanism; a player's own appearance additionally allows randomize, manual compatible part selection and live preview.

Formal role transitions may select a compatible whole outfit, with a same-theme general fallback, without changing face/eyes/hair identity. Age-stage transitions may update the existing age features/gray hair at next display without changing base facial geometry. Both consume authoritative existing facts; the visual system cannot itself promote, age, injure or otherwise change a character. No everyday clothing simulation, injuries rendered as art, wardrobe economy or continuous aging. A missing image must never prevent story progression or save/restore.

Illustrative profile (not an approved storage/API schema):

```json
{
  "schema_version": 1,
  "manifest_version": 1,
  "character_id": "npc_example",
  "seed": 18427,
  "parts": {
    "body": "body_male_01",
    "skin_tone": "skin_02",
    "face": "face_03",
    "eyes": "eyes_08",
    "eyebrows": "brows_02",
    "nose": "nose_04",
    "mouth": "mouth_05",
    "hair_front": "front_12",
    "hair_back": "back_07",
    "hair_color": "black",
    "eye_color": "brown",
    "outfit": "ancient_official_03",
    "accessories": [],
    "age_features": []
  }
}
```

Reuse the existing authoritative identity and save architecture; choose a single versioned visual-profile owner at F11, with old-save defaulting/migration, and no duplicated image bytes. Do not change WorldState, SQLite, ScenePlan or API contracts before F11 implementation. Stable IDs are immutable; additions must not regenerate existing appearances. Missing/retired IDs use safe compatible fallback or neutral placeholder, never another named character's complete art. The same profile and manifest version must compose deterministically.

## 5. Static background catalogue

60 original 1920×1080 high-quality WebP images, detailed Japanese animation style, no character embedded in reusable scene art. The agreed planning allocation:

| Category | Count |
|---|---:|
| Modern urban/business | 8 |
| Campus | 8 |
| Eastern ancient | 10 |
| Western ancient | 8 |
| Cultivation/fantasy | 6 |
| Sci-fi | 8 |
| Shared natural environments | 12 |
| **Total** | **60** |

Select locally using existing world theme and scene/location type (office, classroom, palace, tavern, sect, spaceship bridge, etc.). Multiple locations may share an image. Fallback: compatible generic background, then default stage background. Do not generate backgrounds during play or implement a new weather/day-night/background simulation. Existing stage effects may remain; do not add a separate system. Backgrounds and portraits are independent.

## 6. Manifest, packaging and provenance

Reuse the local allowlisted asset manifest and classified folders. Stable asset IDs resolve only to known local files. JSON manifest carries category, file/pack key, dimensions, group/slot, compatibility/theme/role tags, color/expression support, minimal required occlusion info, version and provenance. Keep registration and automated validation simple; record generation prompt/reference/date when available, editing/segmentation history, author/source, license/usage review, content hash and approval status. No third-party art solely because the associated code is open source.

Illustrative file layout: assets/portraits/{body,face,eyes,eyebrows,nose,mouth,hair_front,hair_back,clothing,accessories,age_features}/, assets/backgrounds/<theme>/, manifest.json. Adapt to the actual renderer/repository at implementation; no new asset database.

**Approved packaging:** 2026-12-07 user-approved amendment: validated original final F11 portrait PNG and background WebP assets may be committed directly to GitHub under `apps/web/public/assets/eden-pack/`, with manifest, hashes, provenance/usage review and processing scripts. Bundle with the project; separate local installation is no longer mandatory. Optional local backups. Ordinary-chat generation, cropping, alpha processing, compression, validation and batched commits are authorized. Exclude intermediate sheets, unrelated generated binaries, secrets, private novels and real saves. No Git LFS, asset server, runtime art generation or unauthorized paid API.

## 7. Production workflow and cost control

1. Freeze the two reference body geometries, fixed canvas/landmarks, style and painter order with a small pilot; reference sheets constrain geometry, not the faces NPCs can draw.
2. Use ChatGPT ordinary-chat image generation for original grouped/category batches; use consistent proportions, angle, scale, light, linework and separated parts without labels/watermarks. Do not assume pixel-perfect alignment. The initial 10–20 generation requests from the earlier plan were only a pilot estimate, not a quota or guarantee.
3. Simple Python batch scripts use reviewed crop bounds, cleanup/alpha repair, registration, dimensions, offline recolor, naming and manifest generation; human inspect mismatches, not an autonomous AI segmentation/retouching pipeline. Use PNG for transparent portraits and WebP for backgrounds. Avoid automatic vectorization of detailed anime artwork.
4. Validate actual multi-character in-game composition and all four expressions using a small pilot before bulk production. Verify both body types, representative face/feature/hair/outfit parts, accessories, skin and color compatibility; sample appropriate scene sizes and clipping.
5. Only then batch-produce approximately 176 base components plus required variants and 60 backgrounds. Script-check the complete asset set and sample visual combinations; no exhaustive manual combinations or repeat reviews per small commit.

Image generation is subject to actual account usage limits; no fixed daily quota or unlimited promise. No paid image API without explicit authorization. Existing project workflow applies: the single ordinary ChatGPT development chat owns all edits and asset integration; OpenCode is a read-only Windows acceptance runner, not a developer or asset writer. Do not use Work/Workbench/Codex. Art QA is needed because output consistency and asset size are not yet measured.

## 8. Existing scene integration and historical audit

Historical audit main: `8ef960b64688c5f174c078befdce7abcf63b4cd7` on 2026-12-01; subsequent re-index baseline `9de79377f60397e938fa315ac0bcfed53e82fdb7`. These are NOT current implementation evidence. At that audit, `apps/web/src/data/assetManifest.ts` mapped character IDs to static assets; `apps/web/public/assets/lyra.svg` was a complete legacy portrait; `SceneStage.tsx` displayed the resolved portrait with a neutral placeholder; `ScenePlan.characters[].expression` existed; `PixiBackdrop.tsx` drew atmosphere rather than modular portraits. Re-audit these and SCENE_GRAPH.md at F11 entry.

Keep React scene UI/dialogue/navigation/accessibility ownership, PixiJS stage rendering and existing ScenePlan character/slot/expression/emphasis contract. Directly render registered transparent layers via the existing compatible scene path; no new renderer or dedicated composite cache unless measured need and appropriate scope approval. Models cannot submit arbitrary URLs, paths or unreviewed asset IDs. Preserve legacy Lyra rendering and old saves, deterministic placeholders, and turn/save/restore behavior. Presentation must never become authoritative world-state writes.

## 9. F11 work packages (planning only)

Keep existing F11-VIS-01 and V11-A–V11-H identifiers; these are sequential implementation slices, not separate formal acceptance gates.

| ID | Deliverable |
|---|---|
| V11-A | Canonical art style, two body references, 512×768 geometry, fixed layer groups and alignment. |
| V11-B | Small original asset pilot, both bodies, sample parts and four emotional variants; prove in-game fit before bulk art. |
| V11-C | Direct layered compositor, allowlisted local JSON manifest, compatibility and safe fallback. |
| V11-D | Deterministic compatible part selection, first-display allocation, persisted versioned actual IDs, old-save compatibility. |
| V11-E | Real SceneStage/scene integration, multi-character display, player random/manual appearance preview, static background matching. |
| V11-F | Four expressions (happy/angry/sad/surprised), formal role outfit changes and age-stage updates; identity invariants. |
| V11-G | Category batch production, Python processing, approx. 176 base parts plus variants, 60 backgrounds, cross-theme coverage and validation. |
| V11-H | Repository-versioned asset pack, provenance/usage review, complete F11-VIS-01 integrated acceptance under G01–G10. |

Pilot composition may require the minimum existing-renderer integration before mass production. No production work begins until F9 formally exits. Existing roadmap references to CG/key scenes and transitions/advanced camera are not newly authorized feature additions by these 35 decisions; preserve previously recorded scope and resolve any concrete remaining product decision at F11 entry without turning this modular V1 into a new animation/CG engine.

## 10. Final acceptance

Latest DEVELOPMENT_ENTRY.md and G01–G10 govern: one complete F11 phase acceptance on exact SHA and bundled asset manifest/hashes, GitHub Actions formal evidence and optional read-only local visual inspection. Keep synthetic data, disposable SQLite and fake/mock providers. No per-small-commit formal acceptance. Required outcomes:

- Both body reference families, fixed alignment, alpha edges, correct occlusion, acceptable in-game scale; actual multiple portraits visible in 16:9 stage.
- Generate 100 random appearances (agreed planning test size); automatically check valid IDs/groups, skin/hair consistency, no missing or invalid selection, deterministic seed and config; sample actual visual quality instead of manually checking every possible combination.
- Four happy/angry/sad/surprised presets work and preserve identity; no fifth required preset; legacy expression fallback safe.
- First required display allocates appearance; save, close, restore retains actual IDs and stable identity; additions to catalogue do not randomize prior appearances; legacy Lyra and old saves remain functional.
- Existing authoritative role change updates only appropriate outfit; age-stage change updates appropriate age features without changing identity; no new gameplay facts from the renderer.
- Player randomization and manual compatible part selection/preview; cross-theme outfit and background selection with compatible/default fallback.
- Full asset-set dimensions, alpha (portraits), format, stable unique IDs, manifest/path allowlist, hashes, license/provenance and compatibility metadata; approved repository-versioned pack contains required catalogue and necessary variants.
- Missing/retired/incompatible assets or unknown characters degrade safely without blocking turn, story, save or restore. No arbitrary model-controlled paths/URLs.
- Real local Windows game flow, necessary Web typecheck/build and existing integration/save/restore regression checks as required by actual changed contracts; no runtime art model calls, no live game provider or real user save.
- Minor non-blocking art imperfections may be recorded; do not relax identity/save, compatibility, required expression/coverage or runtime correctness gates.

Do not invent performance thresholds, exact production file counts, measured file sizes, generation success rate or pass results before actual pilot/acceptance. Art production and alignment are the main unmeasured rework risk.

## 11. Explicit V1 non-goals

No preset complete NPC faces or separate bespoke portrait production, dynamic image generation in play, advanced animation, Live2D, skeletal animation, lip sync, voice/music/video dependency, complex body/face morphing, independently selectable clothing subparts, daily wardrobe simulation, continuous aging, injury art, child-specific geometry, intelligent runtime alignment, new environmental simulation, dedicated composite cache, asset database/editor, Git LFS, asset cloud/download system, fully automated AI art pipeline, new population/decision engine or runtime art provider. No unrelated generated binaries in Git; approved F11 raster art is expressly permitted. No early F11 or F10.

## 12. Decision history and status

- 2026-12-01: modular layered production direction confirmed; exact granularity, canvas, asset pack and bespoke override remained open at that time.
- 2026-12-05: 35 rounds approved as recorded above; final user amendment replaces the original emotion list with 开心、愤怒、悲伤、惊讶. This document is the current F11-VIS-01 design baseline; old open product choices are superseded. Exact anchors, legacy mapping, variant counts, concrete profile/schema ownership and actual production/visual results remain implementation details to validate.
- **Current status: DESIGN ONLY.** No new artwork, compositor, UI, save migration, code, tests or F11 acceptance is claimed. Current development task and F9 → F11 → F10 gate unchanged.
