import csv
import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'scripts'))
import prepare_missing_faces as recovery
import prepare_transparent_faces as converter
import upload_imagekit_faces as uploader

ROOT = Path(__file__).resolve().parent.parent


def test_published_candidates_are_disjoint_and_have_evidence():
    data=json.loads((ROOT/'data/df11_recovery_candidates.json').read_text(encoding='utf8'))
    old=json.loads((ROOT/'data/df11_face_manifest.json').read_text(encoding='utf8'))
    assert len(data)==227
    assert len({r['catalog_key'] for r in data})==len(data)
    assert len({r['fm_uid'] for r in data})==len(data)
    assert not ({r['catalog_key'] for r in data} & set(old))
    assert all(r['evidence'] in ('metadata_corroborated_unverified','sourced_identity_image_unverified') for r in data)
    assert all(r['reference'] for r in data if r['evidence']=='sourced_identity_image_unverified')
    assert {'67217524','85140178','19242277','67293495','98028755','19242094','67139735','83174762'} <= {r['fm_uid'] for r in data}


def test_end_to_end_supplemental_batch_without_network(tmp_path,monkeypatch):
    # Synthetic original mapping retains real schema and validation count.
    old=json.loads((ROOT/'data/df11_face_manifest.json').read_text(encoding='utf8'))
    original=tmp_path/'old.csv'
    with original.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['catalog_key','object_key','fm_uid']);w.writeheader()
        for i,(key,name) in enumerate(old.items()): w.writerow({'catalog_key':key,'object_key':name,'fm_uid':str(80000000000+i)})
    candidates=json.loads((ROOT/'data/df11_recovery_candidates.json').read_text(encoding='utf8'))[:3]
    candidate_file=tmp_path/'candidates.json';candidate_file.write_text(json.dumps(candidates),encoding='utf8')
    pack=tmp_path/'pack';pack.mkdir();selected=tmp_path/'selected';output=tmp_path/'cutouts'
    uid=candidates[0]['fm_uid'];img=pack/f'{uid}.png';Image.new('RGBA',(8,8),'white').save(img)
    before=img.read_bytes()
    # One available, one duplicated, one missing.
    uid2=candidates[1]['fm_uid'];Image.new('RGBA',(8,8),'white').save(pack/f'{uid2}.png')
    sub=pack/'other';sub.mkdir();Image.new('RGBA',(8,8),'white').save(sub/f'{uid2}.png')
    recovery.run(pack,selected,candidate_file,ROOT/'data/df11_face_manifest.json',original)
    assert img.read_bytes()==before
    manifest=selected/'batch-manifest.json';mapping=selected/'mapping.csv'
    assert len(json.loads(manifest.read_text()))==1
    assert len(list(csv.DictReader((selected/'skipped.csv').open(encoding='utf-8-sig'))))==2
    with pytest.raises(ValueError,match='first-batch'):uploader.preflight(mapping,selected/'images',manifest)
    assert len(uploader.preflight(mapping,selected/'images',manifest,supplemental=True))==1
    args=Namespace(mapping=mapping,images=selected/'images',manifest=manifest,out=output,supplemental=True)
    def remove(image,session):
        image=image.convert('RGBA');image.putpixel((0,0),(0,0,0,0));return image
    converter.run(args,lambda _: 'fake',remove)
    converter.run(args,lambda _: pytest.fail('resumption loaded model'),remove)
    assert len(uploader.preflight(output/'mapping.csv',output/'images',manifest,supplemental=True))==1
    upload=Namespace(mapping=str(output/'mapping.csv'),images=str(output/'images'),manifest=str(manifest),
                     endpoint='https://ik.imagekit.io/test',folder='/auction-bot-cutouts',
                     log=str(tmp_path/'new-ledger.jsonl'),file=None,dry_run=True,
                     confirm_public_upload=False,supplemental=True)
    monkeypatch.setattr(uploader.getpass,'getpass',lambda _: pytest.fail('Dry run requested a key'))
    uploader.run(upload)
    assert not (tmp_path/'new-ledger.jsonl').exists()
    monkeypatch.setattr(uploader.getpass,'getpass',lambda _: 'fake')
    sent=[]
    def fake_upload(name,content,key,endpoint,folder):
        sent.append((name,folder));return {'fileId':'fake-id'}
    monkeypatch.setattr(uploader,'upload_file',fake_upload)
    upload.dry_run=False;upload.confirm_public_upload=True
    uploader.run(upload);uploader.run(upload)
    assert len(sent)==1 and sent[0][1]=='/auction-bot-cutouts'
    assert img.read_bytes()==before
    with pytest.raises(ValueError,match='already exists'):
        recovery.run(pack,selected,candidate_file,ROOT/'data/df11_face_manifest.json',original)
    # Guard any reused FM ID, even if the player key is different.
    with original.open('r',encoding='utf-8',newline='') as f: previous=list(csv.DictReader(f))
    previous[0]['fm_uid']=uid
    with original.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=previous[0].keys());w.writeheader();w.writerows(previous)
    with pytest.raises(ValueError,match='already-mapped'):
        recovery.run(pack,tmp_path/'second',candidate_file,ROOT/'data/df11_face_manifest.json',original)
    assert not (tmp_path/'second').exists()


def test_recovery_manifest_is_validated_and_serves_site_and_bot(tmp_path, monkeypatch):
    from app import catalog
    data=tmp_path/'data';data.mkdir()
    old={'current:1':'current-1.png'}
    (data/'df11_face_manifest.json').write_text(json.dumps(old))
    (data/'df11_recovery_candidates.json').write_text(json.dumps([{'catalog_key':'current:2'}]))
    (data/'df11_recovery_manifest.json').write_text(json.dumps({'current:2':'current-2.png'}))
    (data/'players_fl26.json').write_text(json.dumps([{'pes_id':1},{'pes_id':2}]))
    (data/'icons_fl26.json').write_text('[]')
    monkeypatch.setattr(catalog,'ROOT',tmp_path)
    monkeypatch.setattr(catalog,'CATALOG',catalog.load_catalog())
    assert catalog.face_url('current-0').endswith('/current-1.png')
    assert catalog.face_url('current-1').endswith('/current-2.png')
    assert catalog.public_player('current-1')['face']==catalog.face_url('current-1')
    (data/'df11_recovery_manifest.json').write_text(json.dumps({'current:1':'current-1.png'}))
    with pytest.raises(ValueError,match='Invalid recovery'):catalog.load_catalog()
    (data/'df11_recovery_manifest.json').write_text(json.dumps({'current:2':'../wrong.png'}))
    with pytest.raises(ValueError,match='Invalid recovery'):catalog.load_catalog()


def test_uploaded_recovery_manifest_activates_the_confirmed_subset():
    from app.catalog import CATALOG, public_player
    recovery=json.loads((ROOT/'data/df11_recovery_manifest.json').read_text(encoding='utf8'))
    initial=json.loads((ROOT/'data/df11_face_manifest.json').read_text(encoding='utf8'))
    candidates=json.loads((ROOT/'data/df11_recovery_candidates.json').read_text(encoding='utf8'))
    by_key={r['catalog_key']:r for r in candidates}
    assert len(recovery)==227
    assert not set(recovery)&set(initial)
    for key, filename in recovery.items():
        assert key in by_key and filename == f"current-{key.split(':')[1]}.png"
        player_id=by_key[key]['catalog_id']
        assert CATALOG[player_id]['face_key']==filename
        assert public_player(player_id)['face'].endswith('/'+filename)
    for key in ('current:110815','current:110626','current:110644','current:111207',
                'current:57353','current:133157','current:135067','current:57123'):
        assert key in recovery
