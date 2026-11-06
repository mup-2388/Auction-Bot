#!/usr/bin/env python3
"""Stage separate LOTBG icon PNGs for a possible public ImageKit upload.

Uses only review outputs with matching hashes. The user must understand that
identities remain inferred. This script does not upload or activate anything.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from zipfile import ZipFile

try:
    from .preview_lotbg_cutouts import MODEL_SHA256, CROP, inside, sha, validate_input
    from .collect_lotbg_review import REPORT_SHA256
except ImportError:
    from preview_lotbg_cutouts import MODEL_SHA256, CROP, inside, sha, validate_input
    from collect_lotbg_review import REPORT_SHA256

ROOT = Path(__file__).resolve().parent.parent


def run(review_zip, candidates, review_dir, catalog_path, output, expected_report_hash=REPORT_SHA256):
    zpath, csv_path, review, catalog_path = [Path(x).resolve() for x in (review_zip, candidates, review_dir, catalog_path)]
    out_arg = Path(output)
    if out_arg.is_symlink():
        raise ValueError('Output must be a new directory')
    out = out_arg.resolve()
    if any(inside(out, p) or inside(p, out) for p in (zpath, csv_path, review, catalog_path)):
        raise ValueError('Output must be separate from input files and review images')
    if out.exists() or not out.parent.is_dir() or not review.is_dir() or review.is_symlink():
        raise ValueError('Output must be a new directory in an existing parent')
    results = json.loads((review / 'review-results.json').read_text(encoding='utf-8'))
    if results.get('model_sha256') != MODEL_SHA256 or results.get('crop') != list(CROP):
        raise ValueError('Review results use a different model or crop')
    results = results.get('results')
    if not isinstance(results, list):
        raise ValueError('Invalid review results')
    with ZipFile(zpath) as z:
        sources = validate_input(z, csv_path, expected_report_hash)
    source_by_key = {x['catalog_key']: x for x in sources}
    icon_records = json.loads(catalog_path.read_text(encoding='utf-8'))
    catalog = {f"icon:{p['pes_id']}": p for p in icon_records}
    if len(catalog) != len(icon_records):
        raise ValueError('Duplicate catalog IDs')
    seen = set()
    selected, flagged = [], []
    images = review / 'review-images'
    if images.is_symlink() or not images.is_dir():
        raise ValueError('Review images folder is not a regular directory')
    expected_names = set()
    for row in results:
        if not isinstance(row, dict):
            raise ValueError('Invalid review row')
        key = row.get('catalog_key')
        src = source_by_key.get(key)
        p = catalog.get(key)
        if (not src or not p or key in seen or not re.fullmatch(r'icon:[0-9]+', key)
                or row.get('inferred_id') != src['inferred_id'] or row.get('name') != src['name']
                or row.get('source_sha256') != src['sha256'] or p['name'] != src['name']
                or p['country'] != src['country'] or p['position'] != src['position']):
            raise ValueError(f'Invalid, duplicate, or changed identity: {key}')
        seen.add(key)
        name = src['inferred_id'] + '.png'
        expected_names.add(name)
        image = images / name
        if image.is_symlink() or not image.is_file() or image.stat().st_size > 25_000_000:
            raise ValueError(f'Missing or unsafe review PNG for {key}')
        data = image.read_bytes()
        if not data.startswith(b'\x89PNG\r\n\x1a\n') or sha(data) != row.get('output_sha256'):
            raise ValueError(f'Review PNG checksum mismatch for {key}')
        flags = row.get('quality_flags')
        if not isinstance(flags, list) or any(not isinstance(f, str) for f in flags):
            raise ValueError(f'Invalid quality flags for {key}')
        if flags:
            flagged.append({'catalog_key': key, 'name': p['name'], 'flags': flags})
            continue
        selected.append((key, p, src, image, row['output_sha256']))
    if seen != set(source_by_key) or {p.name for p in images.iterdir()} != expected_names:
        raise ValueError('Review outputs do not exactly match included source candidates')
    if not selected:
        raise ValueError('No unflagged cutouts available')
    out.mkdir(exist_ok=False)
    destination = out / 'images'
    destination.mkdir()
    manifest, mapping = {}, []
    for key, p, src, image, output_sha256 in selected:
        filename = f"icon-{key.split(':', 1)[1]}.png"
        target = destination / filename
        with image.open('rb') as source, target.open('xb') as dest:
            shutil.copyfileobj(source, dest)
        if sha(target.read_bytes()) != output_sha256:
            raise ValueError(f'Review PNG changed while copying: {key}')
        manifest[key] = filename
        mapping.append({'catalog_key': key, 'object_key': filename, 'name': p['name'],
                        'inferred_lotbg_id': src['inferred_id'], 'selection': 'likely_unverified',
                        'bytes': target.stat().st_size})
    with (out / 'mapping.csv').open('x', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(mapping[0]))
        w.writeheader()
        w.writerows(mapping)
    with (out / 'batch-manifest.json').open('x', encoding='utf-8', newline='\n') as f:
        json.dump(dict(sorted(manifest.items())), f, indent=2)
        f.write('\n')
    with (out / 'flagged.json').open('x', encoding='utf-8', newline='\n') as f:
        json.dump(flagged, f, indent=2, ensure_ascii=False)
        f.write('\n')
    print(f'Staged {len(mapping)} PNGs; {len(flagged)} flagged for separate review.')
    print('Names remain inferred, not independently verified. No images uploaded or activated.')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-zip', required=True)
    parser.add_argument('--candidates', required=True)
    parser.add_argument('--review-dir', required=True)
    parser.add_argument('--catalog', default=str(ROOT / 'data/icons_fl26.json'))
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        run(args.review_zip, args.candidates, args.review_dir, args.catalog, args.out)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f'Stopped: {exc}', file=sys.stderr)
        print('If a new partial output was created, inspect it before retrying.', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
