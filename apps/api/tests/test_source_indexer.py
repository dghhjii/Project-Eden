from app.services.source_indexer import split_source_into_chunks


def test_chapter_index_keeps_titles_and_exact_original_offsets() -> None:
    source = (
        "# 序章\n\n"
        "海风吹过港口，莉雅站在旧灯塔下。\n\n"
        "第一章：星蚀之门\n\n"
        "星蚀之门的密码藏在月光照不到的石阶背面。\n\n"
        "## 第二章 档案馆\n\n"
        "档案馆保存着每一段被遗忘的记忆。"
    )

    chunks, chapter_count = split_source_into_chunks(source)

    assert chapter_count == 3
    assert len(chunks) == 3
    assert [chunk["chapter_title"] for chunk in chunks] == [
        "序章", "第一章：星蚀之门", "第二章 档案馆"
    ]
    for chunk in chunks:
        assert source[chunk["char_start"]:chunk["char_end"]] == chunk["content"]


def test_long_paragraph_is_split_with_bounded_chunks_and_valid_offsets() -> None:
    source = "第一章\n\n" + ("甲" * 1_800) + "。" + ("乙" * 1_800)

    chunks, chapter_count = split_source_into_chunks(source, max_characters=600, overlap=60)

    assert chapter_count == 1
    assert len(chunks) >= 6
    assert all(len(chunk["content"]) <= 600 for chunk in chunks)
    assert all(
        source[chunk["char_start"]:chunk["char_end"]] == chunk["content"]
        for chunk in chunks
    )
    assert any(
        left["char_end"] > right["char_start"]
        for left, right in zip(chunks, chunks[1:])
    )


def test_plain_text_without_chapter_headings_is_indexed_as_one_chapter() -> None:
    source = "这是一本没有章节标题的短篇小说。\n\n主角推开门，走进雨夜。"

    chunks, chapter_count = split_source_into_chunks(source)

    assert chapter_count == 1
    assert len(chunks) == 1
    assert chunks[0]["chapter_title"] == "正文"
    assert chunks[0]["content"] in source


def test_empty_source_returns_no_chunks() -> None:
    assert split_source_into_chunks(" \n\n ") == ([], 0)
