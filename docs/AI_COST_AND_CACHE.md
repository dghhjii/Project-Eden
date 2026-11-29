# AI Cost and Prompt Cache Strategy

## Goal

Maximize provider cache reuse for the user's DeepSeek V4.1 Flash model through a Command-compatible gateway, while keeping narrative quality and state consistency acceptable.

## Prompt layout

Story-turn messages are ordered as follows:

1. **Invariant system prompt** — versioned role, output contract, safety, narrative rules, and compactness requirements. This text must remain byte-identical across turns.
2. **Stable world context** — a canonical JSON serialization of the world bible. It remains identical throughout a play session unless the world itself is deliberately revised.
3. **Dynamic turn payload** — bounded recent actions and the current player action. All changing data belongs at the end.

This layout is cache-friendly for providers that cache exact prompt prefixes. Actual cache behavior is provider-dependent and must be measured from returned usage fields.

## Implementation rules

- Use fixed prompt constants with explicit versions.
- Serialize world context with sorted keys and compact separators.
- Do not inject current timestamps, random request IDs, or per-turn metadata into the stable prefix.
- Keep only the most recent six player actions in the default context; later state summaries should replace long transcripts.
- Keep the current player action as the final dynamic content.
- Do not reorder messages or change whitespace casually.
- Do not send a cache-control field unless the selected provider documents it.

## Telemetry

The adapter recognizes common provider usage shapes:

- prompt_tokens / input_tokens
- prompt_tokens_details.cached_tokens
- prompt_cache_hit_tokens
- cache_read_input_tokens

The API reports input tokens, cached input tokens, and cache-hit ratio when those fields are present. Missing fields are reported as zero/unknown telemetry, not inferred cache hits.

## Next optimization steps

1. Confirm the exact Command gateway URL, model identifier, and API compatibility contract.
2. Run repeated same-world turns and capture provider usage responses.
3. Measure cached-token ratio and latency over a controlled prompt sequence.
4. Introduce compact world-state summaries and retrieval only when token growth justifies them.
5. Consider prompt version pinning and regression tests before changing any stable prefix.