# Product Brief

## Product thesis

Project Eden lets a player describe a fictional world—or provide a novel as source material—and then enter that world as the protagonist of a responsive, AI-directed visual novel. The model acts as a world compiler and performance director, while deterministic game state and validated scene data keep the experience coherent.

## Target experience

1. The player writes a world premise or imports a TXT/Markdown manuscript.
2. Eden creates a compact world bible: setting, rules, factions, characters, conflicts, and an opening situation.
3. The player enters a premium 16:9 Galgame scene.
4. Static character art, backgrounds, dialogue, narration, and choices are composed as a directed performance.
5. The player can choose a suggested action or type a free-form action.
6. The world state and narrative consequences persist between turns.

## V1 visual direction

- Premium dark-fantasy / celestial archive visual language.
- Large, quiet compositions; restrained typography; high contrast dialogue panel.
- Static character portraits with expression variants added later as separate assets.
- PixiJS provides atmosphere and scene layers; React provides the interaction layer.
- No voice, music, Live2D, or character animation in V1.

## V1 scope

- Responsive landing and world-creation screens.
- TXT and Markdown import, plus free-form world premise.
- A fully playable sample world with branching choice and free-text interaction.
- FastAPI endpoints for world compilation and story turns.
- Configurable OpenAI-compatible model gateway, with local fallback.
- Prompt versioning and provider-reported cache usage metrics.

## Explicitly out of scope for the first slice

- Full novel ingestion with chapter-aware indexing and retrieval.
- EPUB, PDF, DOCX, OCR, or scanned-book ingestion.
- Persistent multi-user accounts, cloud saves, multiplayer, and payments.
- Voice acting, music, Live2D, skeletal animation, and video generation.
- A complex tactical or grand-strategy simulation layer.

## Success criteria

- A new player can enter the demo and complete several narrative turns without configuration.
- A player can provide a premise or TXT/Markdown file and receive a playable draft world.
- Every scene is represented by structured, validated data rather than free-form UI markup.
- The model adapter can be configured without changing application code.
- Stable prompt prefixes and cache metrics make cost behavior measurable.