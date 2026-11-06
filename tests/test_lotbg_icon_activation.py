import hashlib
import json
from pathlib import Path

import pytest

from app import catalog
from scripts import build_lotbg_icon_manifest as builder
from tests.test_lotbg_upload_batch import setup_review

ROOT = Path(__file__).resolve().parents[1]


def test_reviewed_subset_is_active_and_kept_separate():
    review = json.loads((ROOT/'data/lotbg_icon_reviewed.json').read_text(encoding='utf8'))
    selected = review['selected']
    manifest = json.loads((ROOT/'data/lotbg_icon_manifest.json').read_text(encoding='utf8'))
    assert len(selected) == len(manifest) == 215
    assert len({r['catalog_key'] for r in selected}) == len(selected)
    assert len({r['inferred_lotbg_id'] for r in selected}) == len(selected)
    assert set(manifest) == {r['catalog_key'] for r in selected}
    assert all(r['evidence'] == 'sequence_and_visual_plausibility_unverified' for r in selected)
    assert all(filename == f"icon-{key.split(':')[1]}.png" for key, filename in manifest.items())
    assert not set(manifest) & set(json.loads((ROOT/'data/df11_face_manifest.json').read_text()))
    for name in ('Diego Maradona', 'Zinédine Zidane', 'Pele', 'Dennis Bergkamp', 'Ronaldinho G.'):
        player = next(p for p in catalog.CATALOG.values() if p['era'] == 'icon' and p['name'] == name)
        assert catalog.public_player(player['id'])['face'].startswith('https://ik.imagekit.io/Mumu/auction-bot-icons/icon-')
        assert catalog.public_player(player['id'])['face_fallback'] == ''
    held = next(p for p in catalog.CATALOG.values() if p['era'] == 'icon' and p['name'] == 'Cristian Chivu')
    assert catalog.public_player(held['id'])['face'] == ''
    pepe = next(p for p in catalog.CATALOG.values() if p['era'] == 'icon' and p['name'] == 'Pepe')
    assert catalog.public_player(pepe['id'])['face'] == ''


def test_manifest_builder_checks_evidence_and_candidate_batch(tmp_path, monkeypatch):
    z, csv_path, digest, review_dir, catalog_path = setup_review(tmp_path, monkeypatch)
    from scripts.prepare_lotbg_upload import run
    batch_dir = tmp_path/'batch'
    run(z, csv_path, review_dir, catalog_path, batch_dir, digest)
    import zipfile
    with zipfile.ZipFile(z) as archive:
        src = json.loads(archive.read('review-manifest.json'))['included'][0]
    evidence = {'candidate_csv_sha256': digest, 'source_zip_sha256': hashlib.sha256(z.read_bytes()).hexdigest(), 'selected': [{
        'catalog_key': src['catalog_key'], 'catalog_name': src['name'],
        'creator_name': src['creator_name'], 'inferred_lotbg_id': src['inferred_id'],
        'source_sha256': src['sha256'], 'name_match': src['method'],
        'evidence': 'sequence_and_visual_plausibility_unverified'}]}
    evidence_path = tmp_path/'evidence.json'
    evidence_path.write_text(json.dumps(evidence))
    monkeypatch.setattr(builder, 'REPORT_SHA256', digest)
    assert builder.build(z, csv_path, batch_dir/'batch-manifest.json', evidence_path, catalog_path) == {'icon:1':'icon-1.png'}
    evidence['selected'][0]['source_sha256'] = '0' * 64
    evidence_path.write_text(json.dumps(evidence))
    with pytest.raises(ValueError, match='Invalid reviewed entry'):
        builder.build(z, csv_path, batch_dir/'batch-manifest.json', evidence_path, catalog_path)
    evidence['selected'][0]['source_sha256'] = src['sha256']
    evidence_path.write_text(json.dumps(evidence))
    (batch_dir/'batch-manifest.json').write_text('{"icon:1":"icon-1.png", "icon:1":"icon-1.png"}')
    with pytest.raises(ValueError, match='Duplicate JSON key'):
        builder.build(z, csv_path, batch_dir/'batch-manifest.json', evidence_path, catalog_path)
