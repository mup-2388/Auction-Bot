import csv
import hashlib
import json
from argparse import Namespace
from contextlib import nullcontext
from urllib.error import HTTPError, URLError

import pytest
from scripts import upload_imagekit_faces as u


def fixture_batch(tmp_path, monkeypatch):
    monkeypatch.setattr(u, 'BATCH_SIZE', 2)
    images = tmp_path/'images'; images.mkdir()
    manifest = {'current:1':'current-1.png','current:2':'current-2.png'}
    manifest_path=tmp_path/'manifest.json'; manifest_path.write_text(json.dumps(manifest), encoding='utf8')
    mapping=tmp_path/'mapping.csv'
    with mapping.open('w', encoding='utf-8', newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['catalog_key','object_key','selection','bytes']); writer.writeheader()
        for key, name in manifest.items():
            data=u.PNG_SIGNATURE + name.encode(); (images/name).write_bytes(data)
            writer.writerow(dict(catalog_key=key,object_key=name,selection='likely_unverified',bytes=len(data)))
    return Namespace(mapping=str(mapping),images=str(images),manifest=str(manifest_path),
                     endpoint='https://ik.imagekit.io/test',log=str(tmp_path/'log.jsonl'),
                     file='current-1.png',dry_run=False,confirm_public_upload=True)


def test_uploader_dry_run_single_and_resume(tmp_path, monkeypatch, capsys):
    args=fixture_batch(tmp_path,monkeypatch)
    args.dry_run=True
    monkeypatch.setattr(u.getpass,'getpass',lambda _: pytest.fail('Dry run requested key'))
    u.run(args)
    assert 'Dry run only' in capsys.readouterr().out
    assert not (tmp_path/'log.jsonl').exists()
    args.dry_run=False
    monkeypatch.setattr(u.getpass,'getpass',lambda _: 'private_test')
    uploaded=[]
    def fake_upload(name, content, key, endpoint, folder=u.FOLDER):
        assert key=='private_test' and endpoint==args.endpoint
        uploaded.append(name); return {'fileId': 'id-'+name}
    monkeypatch.setattr(u,'upload_file',fake_upload)
    u.run(args)
    assert uploaded==['current-1.png']
    assert 'private_test' not in (tmp_path/'log.jsonl').read_text()
    args.file=None
    u.run(args)
    assert uploaded==['current-1.png','current-2.png']
    u.run(args)
    assert len(uploaded)==2
    (tmp_path/'images'/'current-1.png').write_bytes(u.PNG_SIGNATURE + b'x'*len('current-1.png'))
    with pytest.raises(ValueError,match='modified'): u.run(args)


def test_uploader_validation_refuses_extra_and_changed_map(tmp_path, monkeypatch):
    args=fixture_batch(tmp_path,monkeypatch)
    (tmp_path/'images'/'extra').write_bytes(b'')
    with pytest.raises(ValueError,match='unexpected'): u.run(args)
    (tmp_path/'images'/'extra').unlink()
    (tmp_path/'manifest.json').write_text(json.dumps({'current:1':'current-1.png','current:3':'current-3.png'}))
    with pytest.raises(ValueError,match='mismatch'): u.run(args)


def test_real_request_flags_and_response_validation():
    class Opener:
        def open(self, request, timeout):
            assert request.full_url==u.UPLOAD_URL
            assert request.get_header('Authorization').startswith('Basic ')
            assert b'name="overwriteFile"\r\n\r\nfalse' in request.data
            assert b'name="useUniqueFileName"\r\n\r\nfalse' in request.data
            assert b'name="folder"\r\n\r\n/auction-bot-faces' in request.data
            return nullcontext(Response())
    class Response:
        def read(self, amount):
            return json.dumps({'fileId':'id','filePath':'/auction-bot-faces/current-1.png',
                               'url':'https://ik.imagekit.io/test/auction-bot-faces/current-1.png'}).encode()
    assert u.upload_file('current-1.png',u.PNG_SIGNATURE,'private_test','https://ik.imagekit.io/test',Opener())['fileId']=='id'
    class Fail:
        def open(self,request,timeout): raise URLError('offline')
    with pytest.raises(RuntimeError,match='outcome.*unknown'):
        u.upload_file('current-1.png',b'data','private_test','https://ik.imagekit.io/test',Fail())
    class Clash:
        def open(self,request,timeout): raise HTTPError(u.UPLOAD_URL,409,'conflict',{},None)
    with pytest.raises(RuntimeError,match='without overwriting'):
        u.upload_file('current-1.png',b'data','private_test','https://ik.imagekit.io/test',Clash())


def test_endpoint_rejects_credentials_and_wrong_host():
    assert u.endpoint_url('https://ik.imagekit.io/abc_123/')=='https://ik.imagekit.io/abc_123'
    for bad in ('http://ik.imagekit.io/test','https://private@ik.imagekit.io/test',
                'https://example.com/test','https://ik.imagekit.io/test/path',
                'https://ik.imagekit.io/test?secret=x'):
        with pytest.raises(ValueError): u.endpoint_url(bad)


def test_new_destination_is_explicit_and_log_bound(tmp_path,monkeypatch):
    args=fixture_batch(tmp_path,monkeypatch)
    args.folder='/auction-bot-cutouts'
    monkeypatch.setattr(u.getpass,'getpass',lambda _: 'private_test')
    uploads=[]
    def fake_upload(name,content,key,endpoint,folder=u.FOLDER):
        uploads.append((name,folder));return {'fileId':'id'}
    monkeypatch.setattr(u,'upload_file',fake_upload)
    u.run(args)
    assert uploads==[('current-1.png','/auction-bot-cutouts')]
    args.folder='/auction-bot-faces'
    with pytest.raises(ValueError,match='different endpoint, folder or manifest'):u.run(args)
    args.folder='/../other'
    with pytest.raises(ValueError,match='simple path'):u.run(args)
