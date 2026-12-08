"""Offline F11 V2 complete-portrait pipeline.

Supports regular 3x3 / 5x5 sheets and explicitly reviewed manual crop boxes.
Source sheets stay local; only final transparent PNGs and JSON metadata belong
in the repository. Pillow is required only for offline asset production.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ID_RE = re.compile(r"^f11_[fm]_(\d{4})$")
SAFE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
SEXES = {"male", "female"}
AGES = {"young", "middle", "old"}
REVIEW = {"candidate", "approved", "reserve"}
MANIFEST_NAME = "manifest.json"
PROVENANCE_NAME = "provenance.json"


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def regular_boxes(width, height, columns, rows):
    """Return row-major cells with integer boundaries and no accumulated drift."""
    boxes = []
    for row in range(rows):
        top = round(row * height / rows)
        bottom = round((row + 1) * height / rows)
        for column in range(columns):
            left = round(column * width / columns)
            right = round((column + 1) * width / columns)
            boxes.append((left, top, right, bottom))
    return boxes


def parse_manual_boxes(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = raw.get("boxes")
    if not isinstance(raw, list) or not raw:
        raise ValueError("Manual boxes must be a non-empty JSON array")
    boxes = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 4:
            raise ValueError("Each manual box must be [left, top, right, bottom]")
        box = tuple(int(value) for value in item)
        boxes.append(box)
    return boxes


def remove_green_background(image):
    """Remove a pure-green chroma key and reduce green fringe on antialiased edges."""
    rgba = image.convert("RGBA")
    output = []
    for red, green, blue, alpha in rgba.getdata():
        if alpha == 0:
            output.append((0, 0, 0, 0))
            continue
        dominance = green - max(red, blue)
        if green >= 110 and dominance >= 45:
            output.append((0, 0, 0, 0))
            continue
        if green >= 85 and dominance > 20:
            remaining = max(0.0, min(1.0, (45 - dominance) / 25))
            alpha = round(alpha * remaining)
            green = min(green, max(red, blue) + 10)
        elif green >= 80 and dominance > 12:
            green = min(green, max(red, blue) + 18)
        output.append((red, green, blue, alpha))
    rgba.putdata(output)
    return rgba


def make_portrait(source, box):
    left, top, right, bottom = box
    if not (0 <= left < right <= source.width and 0 <= top < bottom <= source.height):
        raise ValueError("Crop outside source image")
    cell = source.crop(box)
    keyed = remove_green_background(cell)
    bounds = keyed.getchannel("A").getbbox()
    if bounds is None:
        raise ValueError("Cell contains no foreground after chroma-key removal")
    foreground = keyed.crop(bounds)
    fitted = ImageOps.contain(foreground, (512, 768), method=Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (512, 768), (0, 0, 0, 0))
    canvas.alpha_composite(fitted, ((512 - fitted.width) // 2, 768 - fitted.height))
    alpha_min, alpha_max = canvas.getchannel("A").getextrema()
    if alpha_min != 0 or alpha_max < 200:
        raise ValueError("Output must contain transparent background and visible character pixels")
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue(), (right - left, bottom - top)


def load_pack(pack):
    pack = Path(pack)
    manifest_path = pack / MANIFEST_NAME
    provenance_path = pack / PROVENANCE_NAME
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("version") != 2 or not SAFE.fullmatch(manifest.get("packVersion", "")):
            raise ValueError("Existing V2 manifest has an invalid version or packVersion")
        if set(manifest) != {"version", "packVersion", "portraits"} or not isinstance(manifest["portraits"], list):
            raise ValueError("Existing V2 manifest has an invalid shape")
    else:
        manifest = {"version": 2, "packVersion": "f11-full-v2-001", "portraits": []}
    provenance = json.loads(provenance_path.read_text(encoding="utf-8")) if provenance_path.exists() else {}
    if not isinstance(provenance, dict):
        raise ValueError("provenance.json must be an object")
    return manifest, provenance


def next_portrait_id(manifest, sex):
    prefix = "f11_m_" if sex == "male" else "f11_f_"
    numbers = []
    for item in manifest["portraits"]:
        match = ID_RE.fullmatch(str(item.get("id", "")))
        if match and item.get("id", "").startswith(prefix):
            numbers.append(int(match.group(1)))
    return prefix + f"{max(numbers, default=0) + 1:04d}"


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def apply_review_decisions(pack_path, decisions_path):
    """Apply an explicit human review batch without changing portrait files or IDs."""
    pack_path = Path(pack_path)
    decisions_path = Path(decisions_path)
    manifest, provenance = load_pack(pack_path)
    raw = json.loads(decisions_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or set(raw) != {"decisions"} or not isinstance(raw["decisions"], list):
        raise ValueError("Review decisions must be an object containing only a decisions array")

    known_ids = {entry["id"] for entry in manifest["portraits"]}
    decisions = {}
    for item in raw["decisions"]:
        if not isinstance(item, dict) or set(item) - {"id", "status", "note"}:
            raise ValueError("Each review decision must contain only id, status and note")
        portrait_id = item.get("id")
        status = item.get("status")
        note = item.get("note", "")
        if not isinstance(portrait_id, str) or not SAFE.fullmatch(portrait_id):
            raise ValueError("Invalid portrait ID in review decisions")
        if portrait_id not in known_ids:
            raise ValueError("Unknown portrait ID: " + portrait_id)
        if portrait_id in decisions:
            raise ValueError("Duplicate review decision: " + portrait_id)
        if not isinstance(status, str) or status not in REVIEW:
            raise ValueError("Review status must be candidate, approved or reserve")
        if not isinstance(note, str) or len(note) > 500:
            raise ValueError("Review note must be text of at most 500 characters")
        note = note.strip()
        if status in {"approved", "reserve"} and not note:
            raise ValueError("Approved and reserve decisions require a review note")
        decisions[portrait_id] = (status, note)

    if not decisions:
        raise ValueError("No review decisions supplied")

    updated = {portrait_id: dict(record) for portrait_id, record in provenance.items()}
    reviewed_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    for portrait_id, (status, note) in decisions.items():
        record = updated.get(portrait_id)
        if not isinstance(record, dict):
            raise ValueError("Missing provenance for portrait: " + portrait_id)
        history = record.get("review_history", [])
        if not isinstance(history, list):
            raise ValueError("Invalid review history for portrait: " + portrait_id)
        record["review_status"] = status
        record["review_note"] = note or None
        record["reviewed_at"] = reviewed_at
        record["review_history"] = [
            *history,
            {"status": status, "note": note or None, "reviewed_at": reviewed_at},
        ]

    # Validate the entire batch before the only write; image bytes and manifest stay untouched.
    result = validate_pack(pack_path, manifest=manifest, provenance=updated)
    atomic_json(pack_path / PROVENANCE_NAME, updated)
    return {
        "updated": len(decisions),
        "ids": list(decisions),
        "review_status": result["review_status"],
        "reviewed_at": reviewed_at,
    }


def process_sheet(source_path, pack_path, sex, ages, grid, manual_boxes=None,
                  skip=(), review_status="candidate", flags="none"):
    source_path = Path(source_path)
    pack_path = Path(pack_path)
    if sex not in SEXES:
        raise ValueError("sex must be male or female")
    if review_status not in REVIEW:
        raise ValueError("review_status must be candidate, approved or reserve")
    source_sha = sha256_file(source_path)
    with Image.open(source_path) as opened:
        if opened.width * opened.height > 80_000_000 or opened.width > 12000 or opened.height > 12000:
            raise ValueError("Source image dimensions exceed safety limit")
        opened.load()
        source = opened.convert("RGBA")
    if grid == "3x3":
        boxes = regular_boxes(source.width, source.height, 3, 3)
    elif grid == "5x5":
        boxes = regular_boxes(source.width, source.height, 5, 5)
    elif grid == "manual":
        if not manual_boxes:
            raise ValueError("manual grid requires --boxes JSON")
        boxes = list(manual_boxes)
    else:
        raise ValueError("Unsupported grid")
    if len(ages) != len(boxes):
        raise ValueError(f"Provide exactly {len(boxes)} age labels, one per cell")
    if any(age not in AGES for age in ages):
        raise ValueError("Age labels must be young, middle or old")
    skip = set(skip)
    if any(index < 1 or index > len(boxes) for index in skip):
        raise ValueError("Skip index outside sheet")
    manifest, provenance = load_pack(pack_path)
    existing_ids = {p["id"] for p in manifest["portraits"]}
    existing_hashes = {p["sha256"] for p in manifest["portraits"]}
    additions = []
    seen_hashes = set()
    sequence = max(
        [int(m.group(1)) for item in manifest["portraits"]
         if (m := ID_RE.fullmatch(str(item.get("id", "")))) and item["id"].startswith("f11_m_" if sex == "male" else "f11_f_")]
        or [0]
    ) + 1
    for index, box in enumerate(boxes, start=1):
        if index in skip:
            continue
        png, cell_size = make_portrait(source, box)
        digest = sha256_bytes(png)
        if digest in existing_hashes or digest in seen_hashes:
            raise ValueError(f"Duplicate portrait content at cell {index}; do not assign a new ID")
        portrait_id = ("f11_m_" if sex == "male" else "f11_f_") + f"{sequence:04d}"
        sequence += 1
        if portrait_id in existing_ids:
            raise ValueError("Stable portrait ID collision: " + portrait_id)
        src = f"/assets/eden-pack/full-portraits/{sex}/{portrait_id}.png"
        additions.append({
            "id": portrait_id, "sex": sex, "age": ages[index - 1],
            "src": src, "width": 512, "height": 768, "sha256": digest,
            "_png": png, "_provenance": {
                "source": source_path.name,
                "source_sha256": source_sha,
                "crop": list(box),
                "source_cell_size": list(cell_size),
                "sha256": digest,
                "age_basis": "visual_estimate",
                "sex_basis": "visual_presentation",
                "review_status": review_status,
                "flags": flags or "none",
                "processing": "grid crop, green chroma key, edge despill, transparent contain resize, optimized PNG",
                "usage": "user supplied generated art for Project Eden; third-party rights not independently verified"
            }
        })
        seen_hashes.add(digest)
    if not additions:
        raise ValueError("No portrait cells selected")
    # Refuse to overwrite existing assets; write new PNGs before atomically replacing metadata.
    staged = []
    for item in additions:
        relative = item["src"].split("/assets/eden-pack/full-portraits/", 1)[1]
        destination = pack_path / relative
        if destination.exists():
            raise ValueError("Refusing to overwrite existing portrait: " + item["id"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".png.tmp")
        temporary.write_bytes(item["_png"])
        staged.append((temporary, destination))
    try:
        for temporary, destination in staged:
            temporary.replace(destination)
        for item in additions:
            portrait = {key: value for key, value in item.items() if not key.startswith("_")}
            manifest["portraits"].append(portrait)
            provenance[portrait["id"]] = item["_provenance"]
        validate_pack(pack_path, manifest=manifest, provenance=provenance)
        atomic_json(pack_path / MANIFEST_NAME, manifest)
        atomic_json(pack_path / PROVENANCE_NAME, provenance)
    except Exception:
        for _, destination in staged:
            destination.unlink(missing_ok=True)
        raise
    return {
        "added": len(additions),
        "sex": sex,
        "grid": grid,
        "ids": [item["id"] for item in additions],
        "pack_total": len(manifest["portraits"])
    }


def validate_pack(pack_path, manifest=None, provenance=None):
    pack = Path(pack_path)
    if manifest is None or provenance is None:
        manifest, provenance = load_pack(pack)
    if set(manifest) != {"version", "packVersion", "portraits"} or manifest["version"] != 2:
        raise ValueError("Invalid V2 manifest")
    if not SAFE.fullmatch(manifest["packVersion"]) or not isinstance(manifest["portraits"], list) or not manifest["portraits"]:
        raise ValueError("Empty or invalid V2 manifest")
    ids, paths, hashes = set(), set(), set()
    sex_counts = {sex: 0 for sex in SEXES}
    age_counts = {age: 0 for age in AGES}
    review_counts = {status: 0 for status in REVIEW}
    for entry in manifest["portraits"]:
        if set(entry) != {"id", "sex", "age", "src", "width", "height", "sha256"}:
            raise ValueError("Unexpected portrait manifest fields")
        portrait_id, sex, age = entry["id"], entry["sex"], entry["age"]
        expected_prefix = "f11_m_" if sex == "male" else "f11_f_"
        if not SAFE.fullmatch(portrait_id) or not portrait_id.startswith(expected_prefix) or sex not in SEXES or age not in AGES:
            raise ValueError("Invalid portrait identity: " + str(portrait_id))
        if entry["src"] != f"/assets/eden-pack/full-portraits/{sex}/{portrait_id}.png":
            raise ValueError("Invalid portrait path: " + portrait_id)
        if (entry["width"], entry["height"]) != (512, 768) or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"]):
            raise ValueError("Invalid portrait dimensions/hash: " + portrait_id)
        if portrait_id in ids or entry["src"] in paths or entry["sha256"] in hashes:
            raise ValueError("Duplicate portrait ID, path or content hash: " + portrait_id)
        ids.add(portrait_id); paths.add(entry["src"]); hashes.add(entry["sha256"])
        sex_counts[sex] += 1; age_counts[age] += 1
        relative = entry["src"].split("/assets/eden-pack/full-portraits/", 1)[1]
        image_path = pack / relative
        with Image.open(image_path, formats=["PNG"]) as image:
            image.load()
            if image.format != "PNG" or image.mode != "RGBA" or image.size != (512, 768):
                raise ValueError("Invalid PNG file: " + portrait_id)
            alpha_min, alpha_max = image.getchannel("A").getextrema()
            if alpha_min != 0 or alpha_max < 200:
                raise ValueError("Invalid PNG alpha: " + portrait_id)
        if sha256_file(image_path) != entry["sha256"]:
            raise ValueError("PNG hash mismatch: " + portrait_id)
        source = provenance.get(portrait_id)
        if not isinstance(source, dict) or source.get("sha256") != entry["sha256"] or not re.fullmatch(r"[a-f0-9]{64}", str(source.get("source_sha256", ""))):
            raise ValueError("Invalid provenance/hash: " + portrait_id)
        status = source.get("review_status")
        if status not in REVIEW:
            raise ValueError("Invalid review status: " + portrait_id)
        review_counts[status] += 1
    if set(provenance) != ids:
        raise ValueError("Provenance IDs do not match manifest IDs")
    for sex in SEXES:
        folder = pack / sex
        actual = {p.name for p in folder.glob("*.png")} if folder.exists() else set()
        expected = {Path(path).name for path in paths if f"/{sex}/" in path}
        if actual != expected:
            raise ValueError(f"Directory mismatch for {sex}: extra={len(actual-expected)} missing={len(expected-actual)}")
    return {
        "packVersion": manifest["packVersion"],
        "portraits": len(ids),
        "sex": sex_counts,
        "age": age_counts,
        "review_status": review_counts
    }


def create_contact_sheets(pack_path, output_dir, columns=8, per_page=80):
    """Create read-only, labeled JPEG overview pages outside the asset pack."""
    pack = Path(pack_path).resolve()
    output = Path(output_dir).resolve()
    if columns < 1 or columns > 16 or per_page < columns or per_page > 200:
        raise ValueError("Contact sheet requires 1-16 columns and per_page between columns and 200")
    try:
        output.relative_to(pack)
    except ValueError:
        pass
    else:
        raise ValueError("Contact sheets must be written outside the portrait asset pack")
    manifest, provenance = load_pack(pack)
    validate_pack(pack, manifest=manifest, provenance=provenance)
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("Contact sheet output directory must be an empty directory")

    sex_order = {"female": 0, "male": 1}
    age_order = {"young": 0, "middle": 1, "old": 2}
    portraits = sorted(manifest["portraits"],
                       key=lambda p: (sex_order[p["sex"]], age_order[p["age"]], p["id"]))
    output.mkdir(parents=True, exist_ok=True)
    cell_width, cell_height = 144, 202
    thumbnail_size = (128, 160)
    font = ImageFont.load_default()
    files = []
    for page_index, start in enumerate(range(0, len(portraits), per_page), 1):
        page = portraits[start:start + per_page]
        rows = (len(page) + columns - 1) // columns
        sheet = Image.new("RGB", (columns * cell_width, rows * cell_height), (246, 244, 239))
        draw = ImageDraw.Draw(sheet)
        for index, entry in enumerate(page):
            column, row = index % columns, index // columns
            x, y = column * cell_width, row * cell_height
            relative = entry["src"].split("/assets/eden-pack/full-portraits/", 1)[1]
            with Image.open(pack / relative, formats=["PNG"]) as source:
                source.load()
                thumbnail = ImageOps.contain(source.convert("RGBA"), thumbnail_size,
                                              method=Image.Resampling.LANCZOS)
            tile = Image.new("RGBA", thumbnail_size, (232, 232, 232, 255))
            tile.alpha_composite(thumbnail,
                ((thumbnail_size[0] - thumbnail.width) // 2,
                 (thumbnail_size[1] - thumbnail.height) // 2))
            sheet.paste(tile.convert("RGB"), (x + 8, y + 5))
            sex_label = "F" if entry["sex"] == "female" else "M"
            age_label = {"young": "Y", "middle": "M", "old": "O"}[entry["age"]]
            draw.text((x + 8, y + 171), f"{sex_label}-{age_label} {entry['id']}",
                      fill=(35, 35, 35), font=font)
            draw.rectangle((x + 2, y + 2, x + cell_width - 3, y + cell_height - 3),
                           outline=(205, 201, 192), width=1)
        destination = output / f"f11-contact-sheet-{page_index:02d}.jpg"
        sheet.save(destination, format="JPEG", quality=88, optimize=True)
        files.append(str(destination))
    return {"portraits": len(portraits), "pages": len(files), "files": files}

def parse_ages(value):
    labels = {"青年": "young", "中年": "middle", "老年": "old"}
    return [labels.get(part.strip(), part.strip()) for part in value.split(",") if part.strip()]


def parse_skip(value):
    return [int(part.strip()) for part in value.split(",") if part.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate")
    validate.add_argument("pack", type=Path)
    report = commands.add_parser("report")
    report.add_argument("pack", type=Path)
    contact = commands.add_parser("contact-sheet")
    contact.add_argument("--pack", required=True, type=Path)
    contact.add_argument("--output", required=True, type=Path)
    contact.add_argument("--columns", type=int, default=8)
    contact.add_argument("--per-page", type=int, default=80)
    review = commands.add_parser("review")
    review.add_argument("--pack", required=True, type=Path)
    review.add_argument("--decisions", required=True, type=Path)
    add = commands.add_parser("add")
    add.add_argument("--source", required=True, type=Path)
    add.add_argument("--pack", required=True, type=Path)
    add.add_argument("--sex", required=True, choices=sorted(SEXES))
    add.add_argument("--grid", required=True, choices=["3x3", "5x5", "manual"])
    add.add_argument("--ages", required=True, help="Comma-separated young/middle/old labels in row-major order")
    add.add_argument("--boxes", type=Path, help="JSON crop boxes for irregular/manual sheets")
    add.add_argument("--skip", default="", help="Comma-separated 1-based cell numbers to skip")
    add.add_argument("--review-status", choices=sorted(REVIEW), default="candidate")
    add.add_argument("--flags", default="none")
    args = parser.parse_args()
    if args.command == "validate":
        print(json.dumps(validate_pack(args.pack), ensure_ascii=False))
        return
    if args.command == "report":
        # Inventory-only summary. No fixed portrait count or sex/age quota.
        print(json.dumps(validate_pack(args.pack), ensure_ascii=False))
        return
    if args.command == "contact-sheet":
        print(json.dumps(create_contact_sheets(args.pack, args.output, args.columns, args.per_page),
                         ensure_ascii=False))
        return
    if args.command == "review":
        print(json.dumps(apply_review_decisions(args.pack, args.decisions), ensure_ascii=False))
        return
    boxes = parse_manual_boxes(args.boxes) if args.boxes else None
    result = process_sheet(args.source, args.pack, args.sex, parse_ages(args.ages),
                           args.grid, manual_boxes=boxes, skip=parse_skip(args.skip),
                           review_status=args.review_status, flags=args.flags)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
