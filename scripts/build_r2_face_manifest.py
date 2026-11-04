"""Validate a DF11 copy mapping against this catalog; never uploads any files."""
import argparse
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build(mapping, images=None):
    catalog = {}
    for era, filename in [('current', 'players_fl26.json'), ('icon', 'icons_fl26.json')]:
        for i, player in enumerate(json.loads((ROOT / 'data' / filename).read_text(encoding='utf-8'))):
            key = f"{era}:{player['pes_id']}"
            if key in catalog:
                raise ValueError(f'Duplicate catalog key: {key}')
            catalog[key] = (f'{era}-{i}', player['name'])
    result, filenames = {}, set()
    with Path(mapping).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        required = {'catalog_id', 'catalog_key', 'name', 'object_key', 'bytes', 'selection'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError('Mapping is missing required columns')
        for row in reader:
            key, filename = row['catalog_key'], row['object_key']
            if key not in catalog or (row['catalog_id'], row['name']) != catalog[key]:
                raise ValueError(f'Catalog mismatch: {key}')
            era, pes_id = key.split(':')
            if not pes_id.isascii() or not pes_id.isdecimal() or not re.fullmatch(rf'{era}-{pes_id}\.(png|jpg|jpeg|webp)', filename):
                raise ValueError(f'Invalid object key: {filename}')
            if key in result or filename in filenames:
                raise ValueError(f'Duplicate catalog key or filename: {key}')
            if row['selection'] not in ('likely_unverified', 'manual_approved'):
                raise ValueError(f'Unknown selection for {key}')
            try: size = int(row['bytes'])
            except ValueError: raise ValueError(f'Invalid size for {key}') from None
            if size <= 0: raise ValueError(f'Invalid size for {key}')
            if images is not None:
                file = Path(images) / filename
                if file.is_symlink() or not file.is_file() or file.stat().st_size != size:
                    raise ValueError(f'Missing, linked or size-mismatched image: {filename}')
            result[key] = filename
            filenames.add(filename)
    if not result: raise ValueError('Mapping contains no images')
    if images is not None:
        directory = Path(images)
        if not directory.is_dir() or directory.is_symlink(): raise ValueError('Images must be a real directory')
        entries = {p.name for p in directory.iterdir()}
        if entries != filenames:
            raise ValueError(f'Images folder has unexpected or missing entries: {len(entries - filenames)} extra, {len(filenames - entries)} missing')
    return dict(sorted(result.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mapping', required=True)
    parser.add_argument('--images', help='Also check exact local file names and sizes')
    parser.add_argument('--expect', help='Check that the mapping matches an existing JSON manifest')
    parser.add_argument('--out', help='Write a NEW JSON manifest (never overwrite)')
    args = parser.parse_args()
    manifest = build(args.mapping, args.images)
    if args.expect and manifest != json.loads(Path(args.expect).read_text(encoding='utf-8')):
        raise ValueError('Mapping does not match the expected manifest; do not upload it as this batch')
    if args.out:
        with Path(args.out).open('x', encoding='utf-8', newline='\n') as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
            f.write('\n')
    print(f'Validated {len(manifest):,} catalog mappings' + (' and local filenames/sizes' if args.images else '') + '. No images uploaded or identity-verified.')


if __name__ == '__main__':
    main()
