import csv
import json
from pathlib import Path

import pytest
from scripts.build_r2_face_manifest import build
from app.catalog import CATALOG

ROOT = Path(__file__).resolve().parent.parent


def test_manifest_matches_catalog_and_only_contains_current():
    manifest = json.loads((ROOT/'data/df11_face_manifest.json').read_text(encoding='utf-8'))
    assert len(manifest) == 7179
    assert len(set(manifest.values())) == len(manifest)
    expected = {f"{p['era']}:{p['pes_id']}": p for p in CATALOG.values()}
    for key, filename in manifest.items():
        assert key in expected and key.startswith('current:')
        assert filename == f"current-{key.split(':')[1]}.png"
        assert expected[key]['face_key'] == filename


def write_mapping(path, rows):
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['catalog_id','catalog_key','name','object_key','bytes','selection'])
        writer.writeheader(); writer.writerows(rows)


def test_manifest_builder_checks_mapping_and_local_files(tmp_path):
    row = dict(catalog_id='current-0', catalog_key='current:110718', name='Kylian Mbappé',
               object_key='current-110718.png', bytes='3', selection='likely_unverified')
    mapping=tmp_path/'mapping.csv'; images=tmp_path/'images'; images.mkdir()
    (images/row['object_key']).write_bytes(b'abc')
    write_mapping(mapping,[row])
    assert build(mapping,images)=={row['catalog_key']:row['object_key']}
    (images/'extra.png').write_bytes(b'a')
    with pytest.raises(ValueError,match='unexpected'): build(mapping,images)
    (images/'extra.png').unlink()
    with pytest.raises(ValueError,match='Duplicate'):
        write_mapping(mapping,[row,row]); build(mapping)
    write_mapping(mapping,[{**row,'object_key':'../evil.png'}])
    with pytest.raises(ValueError,match='Invalid object key'): build(mapping)
    write_mapping(mapping,[{**row,'name':'Wrong'}])
    with pytest.raises(ValueError,match='Catalog mismatch'): build(mapping)
    write_mapping(mapping,[{**row,'bytes':'4'}])
    with pytest.raises(ValueError,match='size-mismatched'): build(mapping,images)
