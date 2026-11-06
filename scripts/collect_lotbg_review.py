#!/usr/bin/env python3
"""Collect inferred LOTBG candidate portraits into a NEW local ZIP for review.

Read-only with respect to the user's pack. The ZIP is not a deployment batch,
and its name/ID pairs are unverified positional inferences. No networking.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

REPORT_SHA256 = '3ee173a2b0709c3ad5560444f21feee3a0529a11de7890f3b14f4abb0a0b64a7'
RANGES = {
    'Players 0001-0150': (2002042189, 2002042338),
    'Players 0150-0300': (2002042339, 2002042488),
    'Players 0301-0450': (2002042504, 2002042653),
    'Players 0451-0600': (2002042654, 2002042803),
    'Players 0601-0750': (2002042819, 2002042968),
    'Players 0751-0950': (2002042969, 2002043118),
    'Players 0901-1050': (2002043134, 2002043283),
    'Players 1050-1200': (2002043284, 2002043433),
}
PNG = b'\x89PNG\r\n\x1a\n'


def inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def read_candidates(path, expected_hash=REPORT_SHA256):
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != expected_hash:
        raise ValueError('Candidate CSV does not match the investigated review report; use the supplied file unchanged.')
    rows = list(csv.DictReader(io.StringIO(content.decode('utf-8-sig'), newline='')))
    selected = [r for r in rows if r.get('status') == 'candidate_unverified']
    keys, ids = set(), set()
    for row in selected:
        key, uid = row.get('catalog_key', ''), row.get('inferred_lotbg_id', '')
        if (not re.fullmatch(r'icon:[0-9]+', key) or not re.fullmatch(r'200204[0-9]{4}', uid)
                or key in keys or uid in ids or not any(a <= int(uid) <= b for a, b in RANGES.values())):
            raise ValueError('Candidate report has an invalid or duplicate ID')
        keys.add(key)
        ids.add(uid)
    if not selected:
        raise ValueError('No candidates in the report')
    return selected


def validate_pack(root):
    if not root.is_dir():
        raise ValueError('Original-layout LOTBG folder not found')
    index = {}
    for folder, (start, end) in RANGES.items():
        directory = root / folder
        config = directory / 'config.xml'
        if directory.is_symlink() or config.is_symlink() or not inside(directory.resolve(), root):
            raise ValueError(f'Unsafe or missing directory/config: {folder}')
        tree = ET.parse(config)
        found = []
        for record in tree.iter('record'):
            src, dest = record.get('from'), record.get('to')
            if src is None and dest is None:
                continue
            if not src or not src.isdigit() or dest != f'graphics/pictures/person/{src}/portrait':
                raise ValueError(f'Unexpected config mapping in {folder}')
            found.append(int(src))
        if sorted(found) != list(range(start, end + 1)):
            raise ValueError(f'{folder} does not match the investigated original config')
        for uid in found:
            index[str(uid)] = directory / (str(uid) + '.png')
    return index


def run(pack, csv_path, output, expected_hash=REPORT_SHA256):
    pack_arg = Path(pack)
    if pack_arg.is_symlink():
        raise ValueError('Pack root must not be a symbolic link')
    root = pack_arg.resolve()
    csv_path = Path(csv_path).resolve()
    output = Path(output)
    if output.is_symlink():
        raise ValueError('Output must be a new file')
    out = output.resolve()
    if inside(out, root) or out == csv_path:
        raise ValueError('Output must be outside the source pack and separate from the CSV')
    if not out.parent.is_dir():
        raise ValueError('Output parent directory does not exist')
    rows = read_candidates(csv_path, expected_hash)
    index = validate_pack(root)
    found, missing = [], []
    for row in rows:
        uid = row['inferred_lotbg_id']
        source = index[uid]
        if source.is_symlink() or not inside(source.resolve(), root):
            raise ValueError(f'Unsafe source image: {uid}')
        if not source.is_file():
            missing.append({'catalog_key': row['catalog_key'], 'name': row['catalog_name'], 'inferred_id': uid, 'reason': 'missing image'})
        else:
            found.append((row, source))
    if not found:
        raise ValueError('No candidate images found; no ZIP created')
    # Exclusive creation prevents overwrite. Errors after this point may leave a
    # partial ZIP for the user to remove manually; no pre-existing file is deleted.
    with out.open('xb') as raw, ZipFile(raw, 'w', compression=ZIP_DEFLATED) as z:
        included = []
        for row, source in found:
            if source.stat().st_size > 10_000_000:
                missing.append({'catalog_key': row['catalog_key'], 'name': row['catalog_name'],
                                'inferred_id': row['inferred_lotbg_id'], 'reason': 'PNG exceeds size limit'})
                continue
            data = source.read_bytes()
            if not data.startswith(PNG) or len(data) > 10_000_000:
                missing.append({'catalog_key': row['catalog_key'], 'name': row['catalog_name'],
                                'inferred_id': row['inferred_lotbg_id'], 'reason': 'not a valid-size PNG'})
                continue
            uid = row['inferred_lotbg_id']
            archive_name = f'portraits/{uid}.png'
            z.writestr(archive_name, data)
            included.append({'catalog_key': row['catalog_key'], 'name': row['catalog_name'],
                             'country': row['country'], 'position': row['position'],
                             'creator_name': row['creator_name'], 'method': row['method'],
                             'inferred_id': uid, 'archive_path': archive_name,
                             'sha256': hashlib.sha256(data).hexdigest()})
        manifest = {'warning': 'UNVERIFIED candidate identities; not an upload/activation manifest',
                    'candidate_csv_sha256': expected_hash, 'included': included, 'skipped': missing}
        z.writestr('review-manifest.json', json.dumps(manifest, indent=2, ensure_ascii=False) + '\n')
    print(f'Created {out}: {len(included)} candidate PNGs, {len(missing)} skipped.')
    print('Review only: identity is unverified. No originals changed and no images uploaded.')
    if not included:
        raise ValueError('No valid-size PNGs found; the new ZIP contains only the manifest.')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pack', required=True, help='Original-layout LOTBG folder containing the eight Players folders')
    parser.add_argument('--candidates', required=True, help='Unchanged candidates.csv from the review toolkit')
    parser.add_argument('--out', required=True, help='New ZIP path outside the pack; existing files are never overwritten')
    args = parser.parse_args()
    try:
        run(args.pack, args.candidates, args.out)
    except (OSError, ValueError, ET.ParseError, KeyError, UnicodeError) as exc:
        print(f'Stopped: {exc}', file=sys.stderr)
        print('If a new partial ZIP was created, inspect/remove it before retrying.', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
