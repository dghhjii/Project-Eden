"""Legacy V1 modular portrait-part pack tooling.

Kept only to validate historical R3 part assets. Do not use for F11 V2
complete-person portraits; use prepare_full_portraits.py instead.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from PIL import Image

ROOT = '/assets/eden-pack/'
SAFE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')
LAYERS = {'hair_back','body','outfit','face','eyes','eyebrows','nose','mouth',
          'hair_front','age','accessory_ear','accessory_face','accessory_head'}
EXPRESSIONS = {'happy','angry','sad','surprised'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def crop_portrait(source, box, size, offset):
    """Register a reviewed crop using one explicit uniform scale and offset."""
    if source.mode != 'RGBA':
        raise ValueError('Portrait source must contain real alpha')
    left, top, right, bottom = box
    if not (0 <= left < right <= source.width and 0 <= top < bottom <= source.height):
        raise ValueError('Crop outside source')
    width, height = size
    x, y = offset
    if not (0 < width <= 512 and 0 < height <= 768 and 0 <= x <= 512-width and 0 <= y <= 768-height):
        raise ValueError('Placement outside 512x768 canvas')
    if abs(width*(bottom-top) - height*(right-left)) > max(right-left,bottom-top):
        raise ValueError('Do not stretch facial geometry')
    part = source.crop(box).resize(size, Image.Resampling.LANCZOS)
    canvas = Image.new('RGBA', (512,768))
    canvas.alpha_composite(part, offset)
    lo, hi = canvas.getchannel('A').getextrema()
    if lo != 0 or hi < 240:
        raise ValueError('Portrait must have transparent and substantial opaque pixels')
    return canvas


def asset_path(pack, url, category, extension):
    prefix = ROOT + category + '/'
    if not isinstance(url,str) or not url.startswith(prefix):
        raise ValueError('Unregistered asset path')
    rel = url[len(ROOT):]
    segments = rel.split('/')
    if not all(SAFE.fullmatch(s) for s in segments[:-1]) or not segments[-1].endswith(extension) or not SAFE.fullmatch(segments[-1][:-len(extension)]):
        raise ValueError('Unsafe asset path: '+url)
    path = pack / rel
    if not path.resolve().is_relative_to(pack.resolve()):
        raise ValueError('Asset escapes pack')
    return path


def check_file(pack, url, portrait):
    path = asset_path(pack,url,'portraits' if portrait else 'backgrounds','.png' if portrait else '.webp')
    with Image.open(path) as im:
        im.load()
        if portrait:
            if im.format != 'PNG' or im.mode != 'RGBA' or im.size != (512,768):
                raise ValueError('Invalid portrait: '+url)
            lo,hi = im.getchannel('A').getextrema()
            if lo != 0 or hi < 240:
                raise ValueError('Invalid alpha: '+url)
        elif im.format != 'WEBP' or im.size != (1920,1080) or im.mode != 'RGB':
            raise ValueError('Invalid background: '+url)
    return digest(path)


def validate_pack(pack):
    manifest = json.loads((pack/'manifest.json').read_text(encoding='utf-8'))
    provenance = json.loads((pack/'provenance.json').read_text(encoding='utf-8'))
    if manifest.get('version') != 1 or not SAFE.fullmatch(manifest.get('packVersion','')):
        raise ValueError('Invalid manifest version')
    seen, checked = set(), {}
    def verify(url, portrait):
        if url not in checked:
            sha = check_file(pack,url,portrait)
            entry = provenance.get(url,{})
            if entry.get('sha256') != sha or entry.get('review_status') != 'approved' or not all(entry.get(k) for k in ('source','license','processing','reviewed_at')):
                raise ValueError('Missing approved provenance or hash mismatch: '+url)
            checked[url] = sha
    for portrait, rows in ((True,manifest['parts']),(False,manifest['backgrounds'])):
        for row in rows:
            key = row['id']
            if not SAFE.fullmatch(key) or key in seen:
                raise ValueError('Invalid/duplicate asset ID: '+key)
            seen.add(key)
            if (row['width'],row['height']) != ((512,768) if portrait else (1920,1080)):
                raise ValueError('Invalid declared dimensions: '+key)
            if portrait and row.get('layer') not in LAYERS:
                raise ValueError('Unknown portrait layer: '+key)
            verify(row['src'],portrait)
            for expression,url in row.get('variants',{}).items():
                if not portrait or row['layer'] not in {'eyes','eyebrows','mouth'} or expression not in EXPRESSIONS:
                    raise ValueError('Invalid expression variant: '+key)
                verify(url,True)
    if set(provenance) != set(checked):
        raise ValueError('Unreferenced provenance entries')
    return {'packVersion':manifest['packVersion'],'asset_ids':len(seen),'files':len(checked)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command',required=True)
    crop = commands.add_parser('crop')
    crop.add_argument('source',type=Path); crop.add_argument('output',type=Path)
    crop.add_argument('--box',type=int,nargs=4,required=True)
    crop.add_argument('--size',type=int,nargs=2,required=True)
    crop.add_argument('--offset',type=int,nargs=2,required=True)
    check = commands.add_parser('validate'); check.add_argument('pack',type=Path)
    args = parser.parse_args()
    if args.command == 'validate':
        print(json.dumps(validate_pack(args.pack),ensure_ascii=False)); return
    with Image.open(args.source) as source:
        image = crop_portrait(source,tuple(args.box),tuple(args.size),tuple(args.offset))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    image.save(args.output,format='PNG',optimize=True)
    print(json.dumps({'source_sha256':digest(args.source),'output_sha256':digest(args.output),'size':image.size}))


if __name__ == '__main__':
    main()
