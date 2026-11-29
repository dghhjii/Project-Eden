import logging
import re
import uuid

from app.schemas import CacheMetrics, Choice, WorldCompileRequest, WorldDefinition
from app.services.llm_client import OpenAICompatibleClient, cache_metrics_from_usage, parse_json_content
from app.services.prompt_builder import build_world_messages

logger = logging.getLogger(__name__)


async def compile_world(
    request: WorldCompileRequest,
) -> tuple[WorldDefinition, str, CacheMetrics]:
    client = OpenAICompatibleClient()
    if client.configured:
        try:
            result = await client.complete(build_world_messages(request))
            world = WorldDefinition.model_validate(parse_json_content(result.content))
            return world, result.model, CacheMetrics(**cache_metrics_from_usage(result.usage))
        except Exception as error:  # provider failures must not make the prototype unplayable
            logger.warning("World compilation fell back to local draft (%s)", type(error).__name__)

    return build_fallback_world(request), "local-fallback", CacheMetrics()


def build_fallback_world(request: WorldCompileRequest) -> WorldDefinition:
    source = request.source_text.strip()
    heading = re.search(r"^#\s+(.+)$", source, flags=re.MULTILINE)
    first_sentence = re.split(r"[。.!?\n]", request.prompt.strip(), maxsplit=1)[0].strip()
    filename_title = re.sub(r"\.(txt|md)$", "", request.source_name.strip(), flags=re.IGNORECASE)
    title = (heading.group(1).strip() if heading else filename_title or first_sentence or "未命名世界")[:28]
    premise = request.prompt.strip() or source[:1200] or "一个等待被探索的未知世界。"
    setting = source[:900] or premise[:500]
    return WorldDefinition(
        id="world-" + uuid.uuid4().hex[:10],
        title=title,
        tagline="一个由你的想象开启、仍在等待书写的世界。",
        premise=premise[:1200],
        setting=setting,
        protagonist_name="莉雅",
        protagonist_role="这个世界的引路人",
        opening_narration="世界的边界在你眼前缓缓展开。" + title + "的第一束光，落在一封尚未拆开的信上。",
        opening_line="你终于来了。我一直在等一个能够改变故事走向的人。",
        choices=[
            Choice(id="open-letter", label="拆开那封等待已久的信", intent="investigate"),
            Choice(id="look-around", label="先观察这个世界的环境", intent="observe"),
            Choice(id="talk-guide", label="询问引路人关于这个世界的秘密", intent="ask"),
        ],
    )
