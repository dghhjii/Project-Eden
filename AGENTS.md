# Project Eden — Engineering Rules

## Product invariants

- The product is a story-first, AI-native Galgame/world experience, not a grand-strategy simulator.
- V1 presentation is premium and widescreen (16:9).
- Character artwork is static in V1. Do not add skeletal animation, live2D, or video animation without a product decision.
- V1 has no voice or audio dependency.
- The player can begin with an original world premise or import a text/Markdown source.
- A playable demo must remain available without an API key.

## Architecture boundaries

- React owns navigation, forms, dialogue UI, choices, and accessibility.
- PixiJS owns the atmospheric 2D stage layer and future scene composition; it does not own story state.
- The API owns world compilation, story direction, prompt construction, and model-provider integration.
- Provider credentials are backend-only environment variables. Never expose them through Vite variables, source files, fixtures, or logs.
- Validate every model-produced object against Pydantic schemas before returning it to the client.
- Keep a deterministic local fallback so UI and game flow remain testable without a model provider.

## Model-cost rules

- Keep system prompts versioned and byte-stable between calls.
- Put invariant instructions first, stable world context second, and changing player state/action last.
- Bound recent history; do not resend the full transcript by default.
- Avoid timestamps, random IDs, or per-turn formatting changes inside cacheable prompt prefixes.
- Treat provider cache fields as optional telemetry. Do not claim a cache hit unless the provider reports it.
- Do not add undocumented cache-control parameters.

## Quality gates

- Frontend changes must pass TypeScript typecheck and production build.
- Backend changes must pass pytest.
- Add tests for prompt-prefix stability and cache-usage parsing when changing AI infrastructure.
- Keep UI copy in Chinese unless the user requests otherwise; keep code identifiers and technical docs in English.
- Prefer small, reviewable feature branches and pull requests. Do not push feature work directly to main.

## Scope discipline

- Mark mock behavior clearly; never present deterministic fallback as a live LLM response.
- Do not claim a cloud deployment is live unless a deployment target and successful deployment are verified.
- Novel ingestion in the first slice is TXT/Markdown only. Full-book chunking, EPUB/PDF/DOCX parsing, retrieval, and chapter indexing are later milestones.
- Do not commit generated binaries, user novels, secrets, or private source material.