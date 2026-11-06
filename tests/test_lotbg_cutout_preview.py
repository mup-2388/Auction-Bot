import hashlib
import json
from zipfile import ZipFile

import pytest

from scripts import preview_lotbg_cutouts as p
from tests.test_lotbg_review_collection import fixture_csv, fixture_pack
from scripts import collect_lotbg_review as c


def make_review(tmp_path):
    pack = fixture_pack(tmp_path)
    report, digest = fixture_csv(tmp_path)
    (pack / 'Players 0001-0150' / '2002042189.png').write_bytes(c.PNG + b'data')
    archive = tmp_path / 'review.zip'
    c.run(pack, report, archive, digest)
    return archive, report, digest


def test_review_only_outputs_and_no_overwrite(tmp_path, monkeypatch):
    archive, report, digest = make_review(tmp_path)
    model = tmp_path / 'model.onnx'
    model.write_bytes(b'example model')
    monkeypatch.setattr(p, 'MODEL_SHA256', hashlib.sha256(model.read_bytes()).hexdigest())
    output = tmp_path / 'result'
    result = p.run(archive, report, model, output, digest,
                   processor=lambda data: (c.PNG + b'cutout', ['torso_alpha']))
    assert result['results'][0]['quality_flags'] == ['torso_alpha']
    assert (output / 'review-images' / '2002042189.png').read_bytes() == c.PNG + b'cutout'
    assert 'REVIEW ONLY' in json.loads((output / 'review-results.json').read_text())['warning']
    assert not (output / 'batch-manifest.json').exists()
    with pytest.raises(ValueError, match='new directory'):
        p.run(archive, report, model, output, digest, processor=lambda _: (b'', []))
    assert (output / 'review-images' / '2002042189.png').read_bytes() == c.PNG + b'cutout'


def test_source_checksum_and_extra_zip_files_fail_closed(tmp_path):
    archive, report, digest = make_review(tmp_path)
    with ZipFile(archive) as z:
        manifest = json.loads(z.read('review-manifest.json'))
        portrait = z.read('portraits/2002042189.png')
    broken = tmp_path / 'bad.zip'
    with ZipFile(broken, 'w') as z:
        z.writestr('review-manifest.json', json.dumps(manifest))
        z.writestr('portraits/2002042189.png', portrait + b'changed')
    with ZipFile(broken) as z, pytest.raises(ValueError, match='checksum mismatch'):
        p.validate_input(z, report, digest)
    extra = tmp_path / 'extra.zip'
    with ZipFile(extra, 'w') as z:
        z.writestr('review-manifest.json', json.dumps(manifest))
        z.writestr('portraits/2002042189.png', portrait)
        z.writestr('unexpected', b'not included')
    with ZipFile(extra) as z, pytest.raises(ValueError, match='contents do not exactly match'):
        p.validate_input(z, report, digest)


def test_wrong_model_rejected_before_output(tmp_path):
    archive, report, digest = make_review(tmp_path)
    model = tmp_path / 'wrong.onnx'
    model.write_bytes(b'not the pinned model')
    with pytest.raises(ValueError, match='Model SHA-256'):
        p.run(archive, report, model, tmp_path / 'result', digest)
    assert not (tmp_path / 'result').exists()
