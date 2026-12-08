"""Focused tests for the F11 V2 offline portrait pipeline."""
import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

from scripts.f11.prepare_full_portraits import (
    apply_review_decisions, process_sheet, regular_boxes, validate_pack
)


def make_sheet(path, columns, rows, width, height, color_base):
    image = Image.new("RGB", (width, height), (0, 255, 0))
    draw = ImageDraw.Draw(image)
    boxes = regular_boxes(width, height, columns, rows)
    for index, (left, top, right, bottom) in enumerate(boxes):
        color = (color_base, 35 + index % 150, 210 - index % 120)
        draw.rectangle((left + 3, top + 3, right - 4, bottom - 4), fill=color)
    image.save(path)
    return boxes


def empty_pack(path):
    path.mkdir(parents=True, exist_ok=True)
    (path / "manifest.json").write_text(json.dumps({
        "version": 2, "packVersion": "f11-full-v2-001", "portraits": []
    }), encoding="utf-8")
    (path / "provenance.json").write_text("{}", encoding="utf-8")


def test_processes_3x3_and_5x5_sheets_without_overwriting_ids(tmp_path):
    pack = tmp_path / "pack"
    empty_pack(pack)
    female_source = tmp_path / "female.png"
    make_sheet(female_source, 3, 3, 90, 135, 80)
    female = process_sheet(
        female_source, pack, "female",
        ["young"] * 5 + ["middle"] * 3 + ["old"],
        "3x3"
    )
    assert female["added"] == 9
    assert female["ids"][0] == "f11_f_0001"
    male_source = tmp_path / "male.png"
    make_sheet(male_source, 5, 5, 250, 375, 40)
    male = process_sheet(male_source, pack, "male", ["young"] * 10 + ["middle"] * 10 + ["old"] * 5, "5x5")
    assert male["added"] == 25
    assert male["ids"][0] == "f11_m_0001"
    result = validate_pack(pack)
    assert result["portraits"] == 34
    assert result["sex"] == {"male": 25, "female": 9}
    assert result["age"] == {"young": 15, "middle": 13, "old": 6}
    with Image.open(pack / "female" / "f11_f_0001.png") as image:
        assert image.size == (512, 768) and image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] == 0
        assert image.getpixel((256, 400))[3] > 0


def test_manual_boxes_support_irregular_eight_person_sheet(tmp_path):
    pack = tmp_path / "pack"
    empty_pack(pack)
    source = tmp_path / "irregular.png"
    make_sheet(source, 4, 2, 200, 100, 60)
    boxes = regular_boxes(200, 100, 4, 2)[:8]
    result = process_sheet(source, pack, "male", ["young"] * 4 + ["middle"] * 3 + ["old"],
                           "manual", manual_boxes=boxes)
    assert result["added"] == 8
    assert validate_pack(pack)["portraits"] == 8


def test_duplicate_cell_content_is_rejected_before_metadata_changes(tmp_path):
    pack = tmp_path / "pack"
    empty_pack(pack)
    source = tmp_path / "duplicate.png"
    image = Image.new("RGB", (90, 135), (0, 255, 0))
    draw = ImageDraw.Draw(image)
    for left, top, right, bottom in regular_boxes(90, 135, 3, 3):
        draw.rectangle((left + 3, top + 3, right - 4, bottom - 4), fill=(200, 30, 30))
    image.save(source)
    with pytest.raises(ValueError, match="Duplicate portrait content"):
        process_sheet(source, pack, "female", ["young"] * 9, "3x3")
    manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["portraits"] == []


def test_target_report_calculates_sex_age_gaps_and_reserves():
    from scripts.f11.prepare_full_portraits import portrait_target_report

    counts = {
        ("female", "young"): 140, ("female", "middle"): 121, ("female", "old"): 57,
        ("male", "young"): 81, ("male", "middle"): 44, ("male", "old"): 18,
    }
    portraits = [
        {"sex": sex, "age": age}
        for (sex, age), count in counts.items()
        for _ in range(count)
    ]
    result = portrait_target_report({"portraits": portraits})
    assert result["current_total"] == 461
    assert result["target_total"] == 500
    assert result["new_portraits_required"] == 67
    assert result["reserve_portraits_required"] == 28
    assert result["net_additional_to_target"] == 39
    assert result["add_by_sex_age"] == {
        "male_young": 19, "male_middle": 26, "male_old": 12,
        "female_young": 10, "female_middle": 0, "female_old": 0,
    }
    assert result["reserve_by_sex_age"] == {
        "male_young": 0, "male_middle": 0, "male_old": 0,
        "female_young": 0, "female_middle": 16, "female_old": 12,
    }



def test_manual_review_updates_provenance_without_changing_assets(tmp_path):
    pack = tmp_path / "pack"
    empty_pack(pack)
    source = tmp_path / "review.png"
    make_sheet(source, 3, 3, 90, 135, 80)
    process_sheet(source, pack, "female", ["young"] * 9, "3x3")

    manifest_before = (pack / "manifest.json").read_bytes()
    image_before = (pack / "female" / "f11_f_0001.png").read_bytes()
    decisions = tmp_path / "decisions.json"
    decisions.write_text(json.dumps({"decisions": [
        {"id": "f11_f_0001", "status": "approved", "note": "人工视觉审核通过"},
        {"id": "f11_f_0002", "status": "reserve", "note": "保留为备用素材"},
    ]}, ensure_ascii=False), encoding="utf-8")

    result = apply_review_decisions(pack, decisions)

    assert result["updated"] == 2
    assert result["review_status"] == {"candidate": 7, "approved": 1, "reserve": 1}
    assert (pack / "manifest.json").read_bytes() == manifest_before
    assert (pack / "female" / "f11_f_0001.png").read_bytes() == image_before
    provenance = json.loads((pack / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["f11_f_0001"]["review_status"] == "approved"
    assert provenance["f11_f_0001"]["review_note"] == "人工视觉审核通过"
    assert provenance["f11_f_0001"]["review_history"][-1]["status"] == "approved"
    assert provenance["f11_f_0002"]["review_status"] == "reserve"
    assert validate_pack(pack)["review_status"] == result["review_status"]


def test_review_batch_rejects_invalid_entries_before_any_metadata_write(tmp_path):
    pack = tmp_path / "pack"
    empty_pack(pack)
    source = tmp_path / "review.png"
    make_sheet(source, 3, 3, 90, 135, 80)
    process_sheet(source, pack, "female", ["young"] * 9, "3x3")
    provenance_path = pack / "provenance.json"
    before = provenance_path.read_bytes()
    decisions = tmp_path / "decisions.json"

    decisions.write_text(json.dumps({"decisions": [
        {"id": "f11_f_0001", "status": "approved", "note": "人工审核通过"},
        {"id": "f11_f_9999", "status": "approved", "note": "不存在的素材"},
    ]}, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown portrait ID"):
        apply_review_decisions(pack, decisions)
    assert provenance_path.read_bytes() == before

    decisions.write_text(json.dumps({"decisions": [
        {"id": "f11_f_0001", "status": "approved"},
    ]}, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="require a review note"):
        apply_review_decisions(pack, decisions)
    assert provenance_path.read_bytes() == before

    decisions.write_text(json.dumps({"decisions": [
        {"id": "f11_f_0001", "status": [], "note": "无效状态类型"},
    ]}, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="Review status must be"):
        apply_review_decisions(pack, decisions)
    assert provenance_path.read_bytes() == before
