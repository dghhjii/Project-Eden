# Project Eden — Modular Character Portrait Production Plan

> Status: **CONFIRMED production direction; F11 implementation deferred**.
> Decision date: 2026-12-01.
> Scope: character portrait asset production and composition only. This document does not authorize moving F11 ahead of the foundation roadmap.

## 1. Decision and boundaries

The user has chosen a **modular, layered character portrait workflow** for Project Eden. Instead of drawing or generating every complete character portrait as an unrelated image, create reusable visual parts and assemble them into a consistent static portrait.

The confirmed decision is the modular production method. All characters use modular portraits in V1; bespoke overrides are excluded by the user decision of 2026-12-02. The following remain open and must not be silently treated as approved:

- The final asset art direction details, body proportions, exact canvas size, number of poses, and initial catalogue size.
- Whether a future distributable asset pack will be stored in Git LFS, an external local asset directory, or another packaging mechanism.
- Whether color variants are produced as separate art assets or derived from carefully validated masks.

The 2026-12-02 [product experience plan](PRODUCT_EXPERIENCE_AND_PRESENTATION_PLAN.md) confirms Japanese anime half-body portraits, compatible independent eye/brow/mouth expression parts, age/identity/clothing appearance changes, static artwork with lightweight stage translation/zoom/shake/fades, no music/voice, no bespoke portraits. Important scenes use composed existing assets and effects, not independently illustrated CGs. These are deferred F11 product requirements, not implementation evidence.

### Product constraints inherited from the master plan

- Project Eden is a story-first 2D Galgame, not a whole-world simulator.
- V1 character presentation is static artwork with expression changes.
- The stage remains widescreen (16:9); portrait art is composed for the existing scene slots.
- Do not introduce Live2D, skeletal animation, voice, music, or video as prerequisites.
- The visual system remains F11, after F9 and before F10. User decision 2026-12-01: complete and formally accept F11 including modular character portraits before starting F10, the project's last real-model/provider validation phase. No live game provider calls/validation before F10. Do not interrupt F0–F9.
- The React scene UI owns scene presentation; PixiJS owns the 2D stage layer. Portrait composition must not become a second owner of story or WorldState.

## 2. Current repository baseline

At the initial visual subsystem audit on 2026-12-01, main was `8ef960b64688c5f174c078befdce7abcf63b4cd7`. That SHA is a **historical audit baseline**, not the current main pointer. Subsequent F3 PRs #134–#138 changed narrative / state-transition and handoff files, not the scene renderer or portrait asset manifest. The latest main at the time this F11 workstream was re-indexed is `9de79377f60397e938fa315ac0bcfed53e82fdb7`; always re-audit the live scene files before implementation.

- `apps/web/src/data/assetManifest.ts` maps character IDs to a single static asset.
- `apps/web/public/assets/lyra.svg` is the only checked-in character portrait asset found in the main asset directory. It is a complete SVG illustration, not a modular part library.
- `SceneStage.tsx` resolves a portrait from the local asset manifest and displays it as an image; an unknown character receives a neutral placeholder.
- `ScenePlan.characters[].expression` is available to the scene layer, but there are no expression-specific portrait assets in the current manifest.
- `PixiBackdrop.tsx` renders atmospheric background effects; it is not currently a modular character compositor.
- `docs/SCENE_GRAPH.md` remains the scene contract. The existing scene data contract should be preserved unless a later, separately reviewed F11 task demonstrates a necessary extension.

This plan describes future work. It does not claim a modular portrait editor, compositor, or generated asset library already exists.

## 3. Production pipeline

### 3.1 Art direction and canonical template

Before generating a large catalogue, define and approve one canonical portrait template:

- Consistent canvas and aspect ratio for the selected portrait type.
- Fixed head, neck, shoulder, torso, and body proportions.
- Fixed camera angle and perspective (initial prototype should prefer a front or slight three-quarter view).
- Stable face landmarks and attachment anchors.
- A neutral base pose that can accept multiple outfits.
- Consistent line weight, shading, rendering detail, and palette rules.
- Safe transparent margins so hair, clothing, and accessories are not clipped.

The existing `lyra.svg` viewBox (720 × 1040) may be used as a **reference for a first layout experiment only**. It is not an approved global standard and must not be assumed to match all character poses or future art.

### 3.2 Generate original art assets in batches

Use ChatGPT's in-chat image-generation capability for the initial original artwork and prototype batches. Generate coherent sheets or related groups by asset category, with explicit requirements for:

- Consistent view, scale, style, lighting, and character proportions.
- Clear separation between parts.
- Neutral or transparent background where supported.
- No labels, watermarks, UI, borders, or decorative sheet framing inside usable art regions.
- Consistent left/right orientation and canvas registration.

The first batches should cover the canonical body, head/face bases, facial features, hair, outfits, accessories, and expression variants. A generated sheet is source material, not automatically a production-ready sprite atlas.

**Important limitation:** image generation may vary spacing, proportions, edge quality, and exact alignment between outputs. Do not assume the model will produce pixel-perfect interchangeable parts. Every generated batch requires inspection, segmentation, cleanup, and alignment against the canonical template.

### 3.3 Segment, clean, and register

After generation:

1. Crop individual components from a sheet using reviewed crop bounds; do not trust inferred crop coordinates without visual inspection.
2. Remove unwanted backgrounds and repair alpha edges.
3. Normalize each component to the canonical canvas or a documented local bounding box.
4. Set its anchor points and intended layer order.
5. Inspect the component against the canonical body and at the actual game display size.
6. Record the approved output and its provenance in the asset manifest.

PNG/WebP are suitable for painterly raster artwork with alpha. SVG is suitable for genuinely vector artwork and simple procedural geometry. Do not force complex anime illustration into an automatically vectorized format if that damages quality.

### 3.4 Compose deterministically

The runtime compositor takes stable asset IDs and an expression/appearance configuration, resolves compatible layers from a local allowlisted manifest, and renders a single portrait or a layered stage character.

The compositor may use Canvas or PixiJS texture/layer composition after a prototype establishes which approach fits the existing React + PixiJS scene. Do not introduce a new renderer or dependency before measuring the smallest prototype.

The composition result must be deterministic for the same manifest version, part IDs, colors, and configuration. Random character generation must use an explicit seed so a character does not change appearance on reload.

## 4. Proposed layer taxonomy

Use a moderate-granularity design. Do not split every eyelash, iris highlight, or lip detail into independent files unless a demonstrated art requirement justifies it.

| Layer family | Initial parts | Notes |
|---|---|---|
| Body / pose | body base, body type, skin tone, pose | A pose is a coherent base silhouette; do not imply arbitrary limb rigging. |
| Head / face base | face shape, ears, base skin shading | Face geometry and ear placement must match the template. |
| Facial features | paired eyes, eyebrows, nose, mouth | Prefer usable feature groups; expression presets select compatible variants. |
| Hair | back hair, side hair, front hair / bangs | Split front and back where overlap is needed; keep a whole-style fallback for complex hair. |
| Clothing | base garment, top, outerwear, optional lower-body layer | Clothing is designed against a supported body/pose family. |
| Accessories | glasses, earrings, necklace, hat, hair clips, badges | Each accessory declares its attachment anchor and occlusion behavior. |
| Expression overlays | blush, tears, sweat, face marks, optional effects | Use sparingly; eyes/brows/mouth variants should carry the primary expression. |

The final layer catalogue may be simplified or expanded after the prototype. The table is a proposed starting taxonomy, not a requirement to create every part immediately.

## 5. Layer order, anchors, and occlusion

Each asset must declare a stable layer group and attachment information. A first-pass painter order can be:

1. Rear props and behind-head accessories.
2. Back hair.
3. Body base and neck.
4. Garment base and rear garment pieces.
5. Face base and ears.
6. Facial features.
7. Front hair and bangs.
8. Front garment pieces, collars, ties, and foreground accessories.
9. Expression overlays and scene-specific foreground effects.

This is a default only. Garments, long hair, hands, and accessories may need explicit occlusion groups or masks rather than a single global z-order.

Define canonical anchors such as:

- head center and head top;
- neck base and shoulder line;
- left/right eye centers;
- nose and mouth centers;
- front-hair root and back-hair attachment;
- collar, shoulder, chest, and waist;
- glasses bridge, ear accessory, hat, and hair accessory points.

Asset-specific transforms should be small, explicit, and reviewable. Avoid per-character hand-tuned offsets becoming an undocumented second composition system.

## 6. Compatibility and theme packs

Parts must not be combined solely because they share a file format. The manifest should support constraints such as:

- supported body/pose family;
- face/head shape compatibility;
- attachment anchor and required parent part;
- theme pack / genre tags;
- required or excluded parts;
- mutually exclusive accessories;
- garment coverage and occlusion group;
- color/palette support;
- optional quality tier or portrait slot.

Theme packs should isolate the available catalogue for a world or genre, for example:

- `modern`;
- `campus`;
- `fantasy`;
- `science_fiction`;
- future mixed or custom packs.

A world profile selects allowed packs; it does not rewrite the core compositor. Cross-genre combinations are permitted only when the active world pack explicitly allows them.

The random generator must first build a valid compatible candidate set, then choose from it using a seed. It must not create invalid combinations and hope the renderer can hide them.

## 7. Character appearance data

Store stable asset identifiers and configuration, not duplicated image bytes, in character appearance data. A conceptual configuration:

```json
{
  "schema_version": 1,
  "character_id": "npc_example",
  "theme_pack": "campus",
  "seed": 18427,
  "pose_id": "pose_neutral_front_01",
  "parts": {
    "body": "body_base_a",
    "face": "face_round_02",
    "eyes": "eyes_calm_04",
    "eyebrows": "brows_soft_02",
    "nose": "nose_small_01",
    "mouth": "mouth_neutral_03",
    "hair_back": "hair_back_long_02",
    "hair_front": "hair_front_bangs_05",
    "outfit_base": "campus_uniform_01",
    "outfit_outer": null,
    "accessories": ["glasses_round_01"]
  },
  "expression_id": "neutral_01",
  "palette_id": "cool_neutral_01"
}
```

This is an illustrative schema, not an implemented API contract. Before adding it to WorldBible, WorldState, or save JSON, a future F11 task must decide ownership and compatibility:

- Stable identity / canonical visual definition belongs with the character's world definition or a dedicated visual profile, not in narrative text.
- Temporary scene expression can be resolved from the existing ScenePlan expression field.
- Outfit changes that are meaningful world facts may require a future explicit state mapping; do not silently treat every visual change as authoritative gameplay state.
- Missing or retired asset IDs must degrade to a neutral placeholder, not display another character's art.
- Version appearance configuration and retain a migration/defaulting path for old saves.

No WorldState, SQLite, ScenePlan, or API schema changes are authorized by this documentation plan.

## 8. Asset manifest and provenance

Each asset manifest entry should eventually include:

- immutable `asset_id` and manifest/schema version;
- category, theme pack, and variant;
- source path or local asset-pack key;
- canvas/bounds and anchor coordinates;
- layer group, z-order, and occlusion metadata;
- compatibility tags, required parts, and exclusions;
- palette and expression support;
- source type (ChatGPT-generated, original vector source, or third-party);
- generation prompt/reference and generation date where available;
- editing/segmentation history;
- author/source attribution and license/usage review status;
- content hash and approval status.

Do not import third-party GitHub assets merely because the repository code is open source. Check the license of each artwork collection separately; code and artwork can have different licenses. Prefer original generated assets and record their provenance. Do not intentionally reproduce named copyrighted characters or copy a specific artist's distinctive style.

### Repository binary-file restriction

The current `AGENTS.md` says not to commit generated binaries. This plan therefore does **not** authorize committing generated PNG/WebP artwork to the Git repository.

Initially:

- GitHub stores the textual design, prompts, manifests, vector source where appropriate, and code/tests.
- Generated raster art remains in a separate local prototype asset pack or other user-approved storage, outside ordinary Git commits.
- Before shipping or versioning large raster libraries, separately decide and approve an asset distribution approach (for example, Git LFS or a versioned local asset pack) and update repository rules if necessary.
- Never commit API keys, private user source material, or unreviewed third-party assets.

## 9. ChatGPT generation and cost control

- Use in-chat ChatGPT image generation for the first prototype; this does not require a separate image-generation API subscription.
- ChatGPT Plus image generation is subject to product usage limits. Do not encode a fixed daily image quota in the project plan; the product UI is the source for the user's current limit/reset information.
- The ChatGPT API and third-party image-generation services are optional and separately billed. Do not assume Plus includes API credits.
- Batch related parts into planned sheets where this improves consistency, but inspect each output before cutting it into production assets.
- An initial prototype planning estimate of roughly 10–20 in-chat image-generation requests may be used to budget the first experiment; this is an internal estimate, not an official quota or a promise that the full asset set will be completed in that number.
- Reuse and version approved parts. Do not regenerate already accepted assets without a reason.
- Code-generated SVG is useful for simple geometric elements, icons, flat accessories, masks, and deterministic composition; code alone is not a substitute for high-quality hand-drawn / generated anime character art.

## 10. Integration with the existing scene system

Preserve the current scene contract and ownership boundaries:

- `ScenePlan` continues to select characters, slots, expression, and emphasis; it does not carry arbitrary file paths or remote URLs.
- The local asset manifest resolves character IDs and approved part IDs.
- React continues to own scene UI, dialogue, navigation, and accessibility.
- PixiJS remains the 2D stage renderer; the final portrait composition mechanism (precomposed image versus layered runtime textures) is chosen only after a prototype comparison.
- Unknown characters or missing assets keep the existing neutral-placeholder behavior.
- Model output cannot select arbitrary local paths, remote URLs, or unreviewed asset IDs.
- The portrait system must not block a turn, save, restore, or story progression when an asset is missing.

Current baseline: `SceneStage.tsx` displays a single manifest-resolved image; `PixiBackdrop.tsx` draws atmosphere only; `assetManifest.ts` currently maps Lyra to one complete SVG. A future F11 implementation must evolve these deliberately rather than pretending a compositor already exists.

## 11. Proposed prototype and acceptance gates

The first prototype should be deliberately small and should answer whether independently produced parts can be aligned and reused at acceptable visual quality.

Suggested pilot (adjust after inspecting actual generated output):

- one canonical body/pose template;
- up to three face bases;
- several eye/brow/nose/mouth variants;
- a small set of front/back hairstyles;
- a handful of compatible outfits;
- a few accessories;
- three or more expression presets;
- one theme pack.

Acceptance checks:

1. Multiple combinations render on the same canvas without visible scale/anchor drift.
2. Hair, neck, collar, glasses, and accessories have correct occlusion and no obvious seams.
3. Incompatible body/pose/theme combinations are rejected before rendering.
4. The same appearance JSON + manifest version produces the same composition.
5. Seeded random generation is reproducible and does not select missing or incompatible assets.
6. Expression changes do not alter identity-defining face/hair parts unexpectedly.
7. A missing asset yields a neutral placeholder and does not crash or block the game.
8. Existing Lyra SVG rendering and old saves remain unchanged until the new path passes compatibility tests.
9. The result is visually acceptable at the actual 16:9 scene-slot display size, not only when inspected as a large source image.
10. Provenance and usage/license status are recorded for every asset.

A later F11 milestone can expand the catalogue, add more poses and theme packs, within the confirmed all-modular V1 policy.

## 12. Suggested F11 task sequence

These are planning task IDs, not current implementation tasks:

| Task | Scope | Exit evidence |
|---|---|---|
| V11-A | Freeze canonical art template and layer/anchor specification | Reviewed template sheet and coordinate specification |
| V11-B | Generate and curate the first small asset batch | Provenance-complete, aligned prototype parts |
| V11-C | Build a deterministic portrait compositor | Composition tests and visual comparison |
| V11-D | Add compatibility constraints and seeded random assembly | Reproducibility and invalid-combination tests |
| V11-E | Integrate portrait configuration with SceneStage / asset manifest | Existing ScenePlan and placeholder regression tests |
| V11-F | Add expression presets and approved outfit switching | Expression and outfit visual QA |
| V11-G | Expand genre/theme packs and asset validation | Cross-theme compatibility tests |
| V11-H | Decide asset-pack distribution, licensing review, and final visual QA | Approved packaging and F11 acceptance report |

Do not start these tasks until the project reaches F11 under the master roadmap, unless the user explicitly changes the phase order.

## 13. Explicit non-goals

- No Live2D, skeletal animation, or video animation for V1.
- No voice, music, or sound dependency.
- No automatic generation of unlimited complete art without human visual QA.
- No per-NPC model call just to assemble an appearance.
- No arbitrary external image URLs or model-controlled local paths.
- No third-party artwork copied from GitHub without a verified asset license.
- No generated binary assets committed to the repository under the current engineering rules.
- No early F11 implementation that displaces F0–F9. F11 acceptance (including portraits) is a prerequisite for the final F10 acceptance.

## 14. Decision record

**CONFIRMED (2026-12-01):** Project Eden character portraits will use a modular, layered asset-composition production method. ChatGPT in-chat image generation is the initial artwork-generation route discussed for the prototype; code will handle segmentation support, validation, deterministic composition, and integration.

**PROPOSED / OPEN:** the exact layer granularity, art template, initial catalogue, and asset packaging. Bespoke overrides are excluded from V1 (2026-12-02).

**IMPLEMENTATION STATUS:** design documentation only. No new artwork, raster assets, compositor, UI, save-schema change, or production code is included in this plan.
