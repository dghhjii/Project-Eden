# Architecture

## System overview

The MVP is a small monorepo with a browser client and a Python API.

### Web client — apps/web

- React + TypeScript owns application state, navigation, world setup, dialogue, choices, and free-text input.
- PixiJS 8 renders the atmospheric 2D stage layer. It is deliberately separate from story state.
- A local deterministic runtime keeps the demo playable without a network connection or API key.
- An optional API client calls the backend when VITE_API_BASE_URL is configured; failed requests fall back to the local runtime.

### API — apps/api

- FastAPI exposes health, world compilation, and story-turn endpoints.
- Pydantic models define the world and scene contracts.
- WorldCompiler turns a premise/source excerpt into a structured world draft.
- StoryDirector turns the current world, bounded recent history, and player action into a structured scene.
- OpenAICompatibleClient speaks the Chat Completions-style API configured by server environment variables.
- When no provider is configured or a request fails, services return deterministic fallback content.

## Request flow

World creation:

1. Browser submits premise and optional source text.
2. API builds a versioned compiler prompt.
3. Configured model provider returns JSON; Pydantic validates the result.
4. On missing configuration or provider/validation failure, the compiler returns a local draft.
5. Browser starts a playable scene using the returned world definition.

Story turn:

1. Browser sends world bible, bounded action history, and the latest player action.
2. Prompt builder emits a stable system prefix, then stable world context, then changing turn data.
3. StoryDirector calls the configured model or local fallback.
4. Pydantic validates the scene before it reaches React.
5. Browser renders narration, character line, and choice buttons.

## Contracts

WorldDefinition is the shared contract between the client and API. It contains an id, title, tagline, premise, setting, protagonist identity, opening narration/line, and initial choices.

StoryTurn contains chapter label, narration, speaker identity, dialogue, and the next choices. The renderer never parses model prose to discover UI structure.

## Model gateway configuration

The backend reads LLM_BASE_URL, LLM_API_KEY, LLM_MODEL, and optionally LLM_CHAT_COMPLETIONS_PATH. The exact base URL and model identifier must come from the user's Command-compatible provider configuration; they are intentionally not guessed or committed.

The adapter is OpenAI-compatible, not proof that every provider implements identical behavior. Provider-specific extensions should be added only after the actual endpoint contract is verified.

## Deployment boundary

CI builds and tests the application. No hosting provider or deployment credential has been selected yet, so the repository does not claim to be deployed. A later deployment milestone should package the API and publish the web client with an authenticated backend URL.