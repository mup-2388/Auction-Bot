import csv
import hashlib
import json
from zipfile import ZipFile

import pytest

from scripts import collect_lotbg_review as c


def fixture_pack(tmp_path):
    pack = tmp_path / 'pack'
    pack.mkdir()
    for folder, (a, b) in c.RANGES.items():
        d = pack / folder
        d.mkdir()
        data = ''.join(f'<record from="{i}" to="graphics/pictures/person/{i}/portrait"/>' for i in range(a, b+1))
        (d / 'config.xml').write_text('<record><list>' + data + '</list></record>')
    return pack


def fixture_csv(tmp_path):
    path = tmp_path / 'candidates.csv'
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['status', 'catalog_key', 'catalog_name', 'country', 'position', 'creator_name', 'method', 'inferred_lotbg_id'])
        writer.writeheader()
        for uid, pid in [(2002042189, 1), (2002042504, 2)]:
            writer.writerow({'status': 'candidate_unverified', 'catalog_key': f'icon:{pid}',
                'catalog_name': f'Name {pid}', 'country': 'Test', 'position': 'CF',
                'creator_name': f'Name {pid}', 'method': 'normalized_exact', 'inferred_lotbg_id': uid})
        writer.writerow({'status': 'excluded', 'catalog_key': 'icon:3', 'catalog_name': 'Pepe'})
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def test_collection_preserves_pack_skips_missing_and_no_overwrite(tmp_path):
    pack = fixture_pack(tmp_path)
    csv_path, sha = fixture_csv(tmp_path)
    image = pack / 'Players 0001-0150' / '2002042189.png'
    image.write_bytes(c.PNG + b'example')
    out = tmp_path / 'review.zip'
    manifest = c.run(pack, csv_path, out, sha)
    assert len(manifest['included']) == 1 and len(manifest['skipped']) == 1
    assert image.read_bytes() == c.PNG + b'example'
    with ZipFile(out) as z:
        assert z.namelist() == ['portraits/2002042189.png', 'review-manifest.json']
        assert z.read('portraits/2002042189.png') == image.read_bytes()
        assert 'UNVERIFIED' in json.loads(z.read('review-manifest.json'))['warning']
    before = out.read_bytes()
    with pytest.raises(FileExistsError):
        c.run(pack, csv_path, out, sha)
    assert out.read_bytes() == before
    with pytest.raises(ValueError, match='outside'):
        c.run(pack, csv_path, pack / 'review.zip', sha)


def test_changed_config_and_changed_report_fail_before_writing(tmp_path):
    pack = fixture_pack(tmp_path)
    csv_path, sha = fixture_csv(tmp_path)
    output = tmp_path / 'review.zip'
    (pack / 'Players 0001-0150' / 'config.xml').write_text('<record/>')
    with pytest.raises(ValueError, match='does not match'):
        c.run(pack, csv_path, output, sha)
    assert not output.exists()
    with pytest.raises(ValueError, match='does not match the investigated review report'):
        c.run(pack, csv_path, output, 'bad-hash')
    assert not output.exists()


def test_symlink_image_rejected(tmp_path):
    pack = fixture_pack(tmp_path)
    csv_path, sha = fixture_csv(tmp_path)
    external = tmp_path / 'external.png'
    external.write_bytes(c.PNG)
    (pack / 'Players 0001-0150' / '2002042189.png').symlink_to(external)
    with pytest.raises(ValueError, match='Unsafe source'):
        c.run(pack, csv_path, tmp_path / 'review.zip', sha)
