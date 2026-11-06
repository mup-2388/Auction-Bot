#!/usr/bin/env python3
"""Build an icon manifest from a reviewed subset and an upload batch manifest.

The output expresses which portraits may be displayed, not a guarantee of
identity. Upload completion must be checked separately; a batch manifest is not
an ImageKit receipt. This never uploads or edits an existing file.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from zipfile import ZipFile

try:
    from .collect_lotbg_review import REPORT_SHA256
    from .preview_lotbg_cutouts import validate_input
except ImportError:
    from collect_lotbg_review import REPORT_SHA256
    from preview_lotbg_cutouts import validate_input

ROOT = Path(__file__).resolve().parents[1]


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=no_duplicate_keys)


def build(review_zip, candidates, batch_path, review_path, catalog_path):
    with ZipFile(review_zip) as z:
        sources = validate_input(z, Path(candidates), REPORT_SHA256)
    source = {r['catalog_key']: r for r in sources}
    batch = read_json(batch_path)
    review = read_json(review_path)
    catalog = read_json(catalog_path)
    if (not isinstance(batch, dict) or not isinstance(review, dict)
            or not isinstance(review.get('selected'), list) or not isinstance(catalog, list)):
        raise ValueError('Invalid batch, review, or catalog')
    if review.get('candidate_csv_sha256') != REPORT_SHA256:
        raise ValueError('Review belongs to a different candidate report')
    if review.get('source_zip_sha256') != hashlib.sha256(Path(review_zip).read_bytes()).hexdigest():
        raise ValueError('Review belongs to a different source ZIP')
    # Batch can contain only the exact candidates actually found in the
    # review ZIP. A batch file is NOT proof that any object was uploaded.
    if set(batch) != set(source) or any(batch[k] != f"icon-{k.split(':', 1)[1]}.png" for k in source):
        raise ValueError('Batch manifest does not match reviewed source candidates')
    by_key = {f"icon:{p['pes_id']}": p for p in catalog}
    if len(by_key) != len(catalog):
        raise ValueError('Duplicate catalog IDs')
    selected, uids = {}, set()
    for item in review['selected']:
        if not isinstance(item, dict):
            raise ValueError('Invalid reviewed entry')
        key, uid = item.get('catalog_key', ''), item.get('inferred_lotbg_id', '')
        original = source.get(key)
        catalog_row = by_key.get(key)
        if (not re.fullmatch(r'icon:[0-9]+', key) or key in selected or not original or not catalog_row
                or uid in uids or uid != original['inferred_id']
                or item.get('catalog_name') != original['name'] or item.get('catalog_name') != catalog_row['name']
                or item.get('creator_name') != original['creator_name'] or item.get('name_match') != original['method']
                or item.get('source_sha256') != original['sha256']
                or item.get('evidence') != 'sequence_and_visual_plausibility_unverified'):
            raise ValueError(f'Invalid reviewed entry: {key}')
        selected[key] = batch[key]
        uids.add(uid)
    if not selected:
        raise ValueError('No reviewed icon entries')
    return dict(sorted(selected.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-zip', required=True)
    parser.add_argument('--candidates', required=True)
    parser.add_argument('--batch-manifest', required=True)
    parser.add_argument('--review-evidence', default=str(ROOT / 'data/lotbg_icon_reviewed.json'))
    parser.add_argument('--catalog', default=str(ROOT / 'data/icons_fl26.json'))
    parser.add_argument('--out', required=True, help='New file path; never overwrites')
    args = parser.parse_args()
    try:
        result = build(args.review_zip, args.candidates, args.batch_manifest, args.review_evidence, args.catalog)
        out = Path(args.out)
        with out.open('x', encoding='utf-8', newline='\n') as f:
            json.dump(result, f, indent=2)
            f.write('\n')
        print(f'Wrote {len(result)} mappings; no uploads or identity guarantees.')
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f'Stopped: {exc}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
