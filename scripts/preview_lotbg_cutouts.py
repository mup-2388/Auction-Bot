#!/usr/bin/env python3
"""Create a local, REVIEW-ONLY MODNet trial from the LOTBG review ZIP.

This does not establish identity, upload images, or create an activation manifest.
Original source images and all previous batches remain untouched. The separately
obtained MODNet ONNX must have the SHA-256 pinned below.
"""
import argparse
import csv
import hashlib
import io
import json
import sys
from pathlib import Path
from zipfile import ZipFile

try:
    from .collect_lotbg_review import REPORT_SHA256, read_candidates
except ImportError:  # Running directly as a script on Windows.
    from collect_lotbg_review import REPORT_SHA256, read_candidates

MODEL_SHA256 = '07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9'
CROP = (20, 20, 240, 290)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def validate_input(archive, csv_path, expected_report_hash=REPORT_SHA256):
    candidates = read_candidates(csv_path, expected_report_hash)
    expected = {r['catalog_key']: r for r in candidates}
    entries = archive.namelist()
    if len(entries) != len(set(entries)) or entries.count('review-manifest.json') != 1:
        raise ValueError('Duplicate ZIP entries or missing review manifest')
    info = archive.getinfo('review-manifest.json')
    if info.file_size > 2_000_000:
        raise ValueError('Review manifest is too large')
    manifest = json.loads(archive.read(info))
    if manifest.get('candidate_csv_sha256') != expected_report_hash:
        raise ValueError('Review ZIP was made from a different candidate report')
    included, skipped = manifest.get('included'), manifest.get('skipped')
    if not isinstance(included, list) or not isinstance(skipped, list):
        raise ValueError('Invalid review manifest')
    seen, image_paths = set(), set()
    match_fields = {'name': 'catalog_name', 'country': 'country', 'position': 'position',
                    'creator_name': 'creator_name', 'method': 'method', 'inferred_id': 'inferred_lotbg_id'}
    for row in included:
        if not isinstance(row, dict):
            raise ValueError('Invalid review entry')
        key = row.get('catalog_key')
        source = expected.get(key)
        if not source or key in seen or any(row.get(k) != source.get(v) for k, v in match_fields.items()):
            raise ValueError(f'Unexpected, duplicate, or changed candidate: {key}')
        uid = source['inferred_lotbg_id']
        name = f'portraits/{uid}.png'
        if row.get('archive_path') != name or name not in entries or name in image_paths:
            raise ValueError(f'Invalid archive path for {key}')
        info = archive.getinfo(name)
        if not 8 <= info.file_size <= 10_000_000:
            raise ValueError(f'Invalid PNG size for {key}')
        data = archive.read(info)
        if not data.startswith(b'\x89PNG\r\n\x1a\n') or sha(data) != row.get('sha256'):
            raise ValueError(f'PNG checksum mismatch for {key}')
        seen.add(key)
        image_paths.add(name)
    for row in skipped:
        key = row.get('catalog_key') if isinstance(row, dict) else None
        if key not in expected or key in seen or row.get('inferred_id') != expected[key]['inferred_lotbg_id']:
            raise ValueError(f'Invalid skipped entry: {key}')
        seen.add(key)
    if not included or seen != set(expected) or set(entries) != image_paths | {'review-manifest.json'}:
        raise ValueError('Review ZIP contents do not exactly match the candidate report')
    return included


def create_processor(model_path):
    import numpy as np
    import onnxruntime as ort
    from PIL import Image
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    session = ort.InferenceSession(str(model_path), sess_options=opts, providers=['CPUExecutionProvider'])
    if len(session.get_inputs()) != 1 or session.get_inputs()[0].name != 'input':
        raise ValueError('Unexpected model input')

    def process(data):
        source = Image.open(io.BytesIO(data))
        if source.size != (260, 310) or source.format != 'PNG':
            raise ValueError('Portrait dimensions or format differ from tested pack')
        source = source.convert('RGB').crop(CROP)
        arr = np.asarray(source.resize((512, 512), Image.Resampling.LANCZOS), dtype=np.float32)
        x = (arr / 127.5 - 1).transpose(2, 0, 1)[None]
        alpha = session.run(None, {'input': x})[0][0, 0]
        if alpha.shape != (512, 512) or not np.isfinite(alpha).all():
            raise ValueError('Invalid model output')
        mask = Image.fromarray((np.clip(alpha, 0, 1) * 255).astype('uint8')).resize(source.size, Image.Resampling.LANCZOS)
        a = np.asarray(mask)
        # Warning signals only, not a guarantee that the shirt, face or edges
        # are correct. A human still needs to review individual outputs.
        flags = []
        if np.mean(a[200:260, 25:195] < 220) > .15:
            flags.append('torso_alpha')
        if np.mean(a[65:145, 75:145] < 220) > .05:
            flags.append('center_alpha')
        if np.mean(np.concatenate((a[0], a[:100, 0], a[:100, -1])) > 96) > .15:
            flags.append('background_border')
        source.putalpha(mask)
        out = io.BytesIO()
        source.save(out, format='PNG')
        return out.getvalue(), flags
    return process


def run(review_zip, candidates, model, output, expected_report_hash=REPORT_SHA256, processor=None):
    inputs = [Path(x).resolve() for x in (review_zip, candidates, model)]
    zip_path, csv_path, model_path = inputs
    out_arg = Path(output)
    if out_arg.is_symlink():
        raise ValueError('Output must be a new directory')
    out = out_arg.resolve()
    if any(inside(out, p) or inside(p, out) for p in inputs):
        raise ValueError('Output must be separate from the input files')
    if not out.parent.is_dir() or out.exists():
        raise ValueError('Output must be a new directory in an existing parent')
    if sha(model_path.read_bytes()) != MODEL_SHA256:
        raise ValueError('Model SHA-256 does not match the tested MODNet model')
    with ZipFile(zip_path) as z:
        rows = validate_input(z, csv_path, expected_report_hash)
        process = processor or create_processor(model_path)
        out.mkdir(exist_ok=False)
        images = out / 'review-images'
        images.mkdir()
        result = []
        for number, row in enumerate(rows, 1):
            result_data, flags = process(z.read(row['archive_path']))
            name = row['inferred_id'] + '.png'
            with (images / name).open('xb') as f:
                f.write(result_data)
            result.append({'catalog_key': row['catalog_key'], 'name': row['name'],
                           'inferred_id': row['inferred_id'], 'source_sha256': row['sha256'],
                           'output_sha256': sha(result_data), 'quality_flags': flags})
            if number % 50 == 0 or number == len(rows):
                print(f'Processed {number}/{len(rows)} for review.', flush=True)
        report = {'warning': 'REVIEW ONLY: inferred identities and cutout quality are not verified; do not publish blindly.',
                  'model_sha256': MODEL_SHA256, 'crop': CROP, 'results': result}
        with (out / 'review-results.json').open('x', encoding='utf-8', newline='\n') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write('\n')
    print(f'Created {len(result)} review-only cutouts. Originals unchanged; no upload or activation.')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-zip', required=True)
    parser.add_argument('--candidates', required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        run(args.review_zip, args.candidates, args.model, args.out)
    except (OSError, ValueError, KeyError, json.JSONDecodeError, ImportError) as exc:
        print(f'Stopped: {exc}', file=sys.stderr)
        print('If a new partial review directory was created, inspect it before trying again.', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
