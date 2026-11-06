import csv
import hashlib
import json
from argparse import Namespace
from pathlib import Path

import pytest

from scripts import collect_lotbg_review as c
from scripts import preview_lotbg_cutouts as preview
from scripts import prepare_lotbg_upload as stage
from scripts import upload_imagekit_faces as upload
from tests.test_lotbg_review_collection import fixture_csv, fixture_pack


def setup_review(tmp_path, monkeypatch, flags=None):
    pack = fixture_pack(tmp_path)
    report, digest = fixture_csv(tmp_path)
    (pack / 'Players 0001-0150' / '2002042189.png').write_bytes(c.PNG + b'source')
    z = tmp_path / 'review.zip'
    c.run(pack, report, z, digest)
    model = tmp_path / 'model.onnx'
    model.write_bytes(b'model')
    monkeypatch.setattr(preview, 'MODEL_SHA256', hashlib.sha256(model.read_bytes()).hexdigest())
    monkeypatch.setattr(stage, 'MODEL_SHA256', hashlib.sha256(model.read_bytes()).hexdigest())
    review = tmp_path / 'outputs'
    preview.run(z, report, model, review, digest,
                processor=lambda data: (c.PNG + b'cutout', flags or []))
    catalog = tmp_path / 'catalog.json'
    catalog.write_text(json.dumps([dict(pes_id=1, name='Name 1', country='Test', position='CF'),
                                   dict(pes_id=2, name='Name 2', country='Test', position='CF')]))
    return z, report, digest, review, catalog


def test_stage_and_icon_upload_resume_without_network(tmp_path, monkeypatch):
    z, report, digest, review, catalog = setup_review(tmp_path, monkeypatch)
    out = tmp_path / 'batch'
    manifest = stage.run(z, report, review, catalog, out, digest)
    assert manifest == {'icon:1': 'icon-1.png'}
    assert (out / 'images/icon-1.png').read_bytes() == c.PNG + b'cutout'
    assert len(upload.preflight(out/'mapping.csv', out/'images', out/'batch-manifest.json', icons=True)) == 1
    with pytest.raises(ValueError, match='first-batch'):
        upload.preflight(out/'mapping.csv', out/'images', out/'batch-manifest.json')
    args = Namespace(mapping=out/'mapping.csv', images=out/'images', manifest=out/'batch-manifest.json',
                     endpoint='https://ik.imagekit.io/test', folder='/auction-bot-icons', log=tmp_path/'icon-ledger',
                     file=None, dry_run=True, confirm_public_upload=False, icons=True, supplemental=False)
    monkeypatch.setattr(upload.getpass, 'getpass', lambda _: pytest.fail('dry run requested a key'))
    upload.run(args)
    assert not args.log.exists()
    monkeypatch.setattr(upload.getpass, 'getpass', lambda _: 'fake')
    sent = []
    monkeypatch.setattr(upload, 'upload_file', lambda name, content, key, endpoint, folder: sent.append((name, folder)) or {'fileId': 'fake-id'})
    args.dry_run, args.confirm_public_upload = False, True
    upload.run(args)
    upload.run(args)
    assert sent == [('icon-1.png', '/auction-bot-icons')]
    args.folder = '/auction-bot-cutouts'
    with pytest.raises(ValueError, match='separate'):
        upload.run(args)
    with pytest.raises(ValueError, match='new directory'):
        stage.run(z, report, review, catalog, out, digest)


def test_stage_rejects_changed_files_and_flags(tmp_path, monkeypatch):
    z, report, digest, review, catalog = setup_review(tmp_path, monkeypatch)
    image = review / 'review-images/2002042189.png'
    image.write_bytes(c.PNG + b'changed')
    out = tmp_path / 'batch'
    with pytest.raises(ValueError, match='checksum mismatch'):
        stage.run(z, report, review, catalog, out, digest)
    assert not out.exists()


def test_stage_fails_closed_when_only_cutout_flagged(tmp_path, monkeypatch):
    z, report, digest, review, catalog = setup_review(tmp_path, monkeypatch, ['torso_alpha'])
    out = tmp_path / 'batch'
    with pytest.raises(ValueError, match='No unflagged'):
        stage.run(z, report, review, catalog, out, digest)
    assert not out.exists()


def test_model_downloader_checks_before_write(tmp_path, monkeypatch):
    from scripts import download_lotbg_model as d
    with pytest.raises(ValueError, match='integrity'):
        d.run(tmp_path/'model.onnx', fetch=lambda: b'bad')
    assert not (tmp_path/'model.onnx').exists()
    existing = tmp_path/'existing.onnx'
    existing.write_bytes(b'keep')
    with pytest.raises(ValueError, match='new file'):
        d.run(existing, fetch=lambda: pytest.fail('should not download'))
    assert existing.read_bytes() == b'keep'


def test_icon_manifest_separate_base_and_no_fallback(tmp_path, monkeypatch):
    from app import catalog
    data = tmp_path / 'data'
    data.mkdir()
    for name, value in [('df11_face_manifest.json', {}), ('df11_recovery_manifest.json', {}),
                        ('df11_recovery_candidates.json', []), ('players_fl26.json', []),
                        ('icons_fl26.json', [{'pes_id': 1, 'name': 'Test Icon'}]),
                        ('lotbg_icon_reviewed.json', {'selected': [{'catalog_key': 'icon:1',
                            'catalog_name': 'Test Icon', 'inferred_lotbg_id': '2002042189',
                            'source_sha256': 'a' * 64, 'evidence': 'sequence_and_visual_plausibility_unverified'}]}),
                        ('lotbg_icon_manifest.json', {'icon:1': 'icon-1.png'})]:
        (data/name).write_text(json.dumps(value))
    monkeypatch.setattr(catalog, 'ROOT', tmp_path)
    monkeypatch.setattr(catalog, 'CATALOG', catalog.load_catalog())
    monkeypatch.setenv('FACE_PUBLIC_BASE_URL', 'https://example.com/other')
    monkeypatch.delenv('ICON_FACE_PUBLIC_BASE_URL', raising=False)
    assert catalog.face_url('icon-0') == 'https://ik.imagekit.io/Mumu/auction-bot-icons/icon-1.png'
    assert catalog.public_player('icon-0')['face_fallback'] == ''
    monkeypatch.setenv('ICON_FACE_PUBLIC_BASE_URL', 'off')
    assert catalog.face_url('icon-0') == ''
    (data/'lotbg_icon_manifest.json').write_text(json.dumps({'icon:999': 'icon-999.png'}))
    with pytest.raises(ValueError, match='Invalid LOTBG icon'):
        catalog.load_catalog()
