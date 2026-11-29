# AI-Directed Galgame Scene Graph

## Product constraints

The V1 presentation is a premium 16:9 Galgame stage with static character artwork and no voice or audio dependency. The AI chooses stage composition, but it cannot invent asset paths or bypass the local asset registry.

## ScenePlan data contract

Each StoryTurn may include a ScenePlan:

- background_location_id: a location ID from the current World Bible.
- mood: one of mystery, warm, tension, somber, or serene.
- transition: cut, fade, or dissolve.
- characters: at most three characters, each with a World Bible character ID, a left / center / right slot, an expression key, and an emphasis flag.

StoryTurn has a default empty ScenePlan, so older saved turns without this field remain readable.

## AI director and validation

The Story Director receives the current World Bible, World State, recent novel evidence, and player action. It returns the narrative turn, state delta, and scene plan.

The backend normalizes the plan before returning it:

- Unknown location IDs are replaced with the current valid location, or the first known location.
- Unknown character IDs are removed.
- Duplicate character IDs and duplicate stage slots are removed.
- The current speaker is marked as emphasized when present.
- If the current speaker exists in the World Bible but was omitted, the backend adds them to an available slot. When all slots are occupied, a non-emphasized slot is replaced.
- No arbitrary image URL, local path, or model-generated asset path is accepted.

This makes the model a stage director rather than a trusted asset loader.

## React stage renderer

The SceneStage component renders:

- The current location label.
- Mood-specific atmospheric gradients.
- The PixiJS ambient backdrop.
- Static character art in left / center / right slots.
- A subtle visual emphasis for the speaking character.
- Scene-level cut / fade / dissolve transitions.

Character artwork is resolved through the local asset manifest. The current manifest maps Lyra to the existing static Lyra SVG. Characters without a registered sprite use a neutral placeholder; the renderer does not silently reuse the wrong person's portrait.

The expression field is preserved in the scene plan and exposed as a data attribute so a future asset manifest can map expressions to static sprite variants. The current Lyra asset has no expression variants yet.

## Cache layout

ScenePlan is part of the dynamic StoryTurn output. It does not alter the stable Story Director prompt prefix or World Bible prefix. The current turn and scene evidence remain after the cacheable prefix.

## Current limitations

- Only the existing Lyra SVG is registered as a character asset.
- No authored environment background images or CGs are included yet; the current stage uses CSS atmosphere and the PixiJS ambient layer.
- No Live2D, skeletal character animation, voice, music, or video.
- Expression keys are structured but do not yet switch between multiple artwork variants.
- The current renderer supports one to three static character slots; complex CG composition, camera templates, foreground layers, and UI overlays remain later work.
