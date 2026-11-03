import csv
import io
import json
from urllib.error import HTTPError

import pytest

from scripts import thesportsdb_pilot as pilot


def person(**overrides):
    return {'key': 'current:17', 'catalog_id': 'current-0', 'pes_id': '17', 'era': 'current',
            'name': 'Kylian Mbappé', 'country': 'France', 'club': 'Real Madrid CF', 'position': 'ST',
            'ovr': 89, **overrides}


class FakeApi:
    def __init__(self, name='Kylian Mbappé', nationality='France', cc='No', image='https://r2.thesportsdb.com/p.png'):
        self.requests = []
        self.data = {'idPlayer': '42', 'strPlayer': name, 'strSport': 'Soccer', 'strNationality': nationality,
                     'strCreativeCommons': cc, 'strCreativeCommonsAttribution': None, 'strThumb': image}

    def request(self, endpoint, params):
        self.requests.append((endpoint, params))
        return {'player': [self.data]} if endpoint == 'searchplayers.php' else {'players': [self.data]}


def test_catalog_selection_is_stable_and_uses_both_eras():
    players, digest = pilot.read_catalog()
    sample = pilot.select_players(players, per_era=50)
    assert len(digest) == 64 and len(sample) == 100
    assert sum(p['era'] == 'current' for p in sample) == 50
    assert sum(p['era'] == 'icon' for p in sample) == 50
    assert sample == pilot.select_players(list(reversed(players)), per_era=50)
    assert len(pilot.select_players(players, all_players=True)) == len(players)
    assert len({p['key'] for p in players}) == len(players)


def test_collect_never_approves_matches_or_cc_flags():
    api = FakeApi(cc='Yes')
    record = pilot.collect(person(), api, {pilot.normalized('Kylian Mbappé')})
    assert record['status'] == 'needs_review'
    assert record['candidate']['strCreativeCommons'] == 'Yes'
    assert record['candidate']['strThumb'].startswith('https://')
    assert 'Name appears more than once' in '; '.join(record['warnings'])
    assert 'rights and attribution are unverified' in '; '.join(record['warnings'])
    assert api.requests == [('searchplayers.php', {'p': 'Kylian_Mbappé'}), ('lookupplayer.php', {'id': '42'})]
    mismatch = pilot.collect(person(), FakeApi(name='Somebody Else', nationality='Japan'), set())
    assert 'Name differs' in '; '.join(mismatch['warnings'])
    assert 'Nationality differs' in '; '.join(mismatch['warnings'])
    assert pilot.collect(person(), FakeApi(image=None), set())['status'] == 'no_image'


def test_no_result_and_malformed_response():
    class Missing:
        def request(self, *_): return {'player': None}
    assert pilot.collect(person(), Missing(), set())['status'] == 'not_found'
    with pytest.raises(pilot.ApiError): pilot.entries({'message': 'rate limit exceeded'}, 'player')
    with pytest.raises(pilot.ApiError): pilot.entries({'player': 'bad'}, 'player')
    class WrongId:
        def request(self, endpoint, _):
            return {'player': [{'idPlayer': '42'}]} if endpoint == 'searchplayers.php' else {'players': [{'idPlayer': '99'}]}
    with pytest.raises(pilot.ApiError): pilot.collect(person(), WrongId(), set())


def test_checkpoint_resume_and_spreadsheet_safety(tmp_path):
    pilot.initialize_output(tmp_path, 'hash')
    first = pilot.collect(person(name='=formula'), FakeApi(name='=formula'), set())
    pilot.append_result(tmp_path / 'results.jsonl', first)
    assert pilot.load_results(tmp_path / 'results.jsonl')['current:17'] == first
    pilot.initialize_output(tmp_path, 'hash')
    pilot.export_csv(tmp_path, [first['catalog']], {'current:17': first})
    with (tmp_path / 'candidates.csv').open(encoding='utf-8-sig', newline='') as f:
        row = next(csv.DictReader(f))
    assert row['name'] == "'=formula" and row['provider_name'] == "'=formula"
    assert row['provider_cc_flag'] == 'No' and row['status'] == 'needs_review'
    with pytest.raises(ValueError, match='different catalogue'):
        pilot.initialize_output(tmp_path, 'different')
    assert pilot.load_results(tmp_path / 'results.jsonl')['current:17'] == first
    with (tmp_path / 'results.jsonl').open('ab') as f: f.write(b'{"unfinished"')
    with pytest.raises(ValueError, match='damaged'): pilot.load_results(tmp_path / 'results.jsonl')


def test_main_resumes_after_interruption_and_exports(tmp_path, monkeypatch):
    records = [person(), person(key='icon:9', catalog_id='icon-0', pes_id='9', era='icon', name='Diego Maradona', country='Argentina')]
    monkeypatch.setattr(pilot, 'read_catalog', lambda: (records, 'hash'))
    state = {'calls': 0, 'interrupt': True}
    class Api:
        def __init__(self, *_, **__): pass
        def request(self, endpoint, params):
            if state['interrupt'] and state['calls'] == 2:
                raise KeyboardInterrupt()
            state['calls'] += 1
            return FakeApi().request(endpoint, params)
    monkeypatch.setattr(pilot, 'Client', Api)
    argv = ['--output-dir', str(tmp_path), '--per-era', '1']
    assert pilot.main(argv) == 130
    assert len(pilot.load_results(tmp_path / 'results.jsonl')) == 1
    assert (tmp_path / 'candidates.csv').exists()
    state['interrupt'] = False
    assert pilot.main(argv) == 0
    assert len(pilot.load_results(tmp_path / 'results.jsonl')) == 2
    assert state['calls'] == 4  # saved player is not looked up again


def test_http_429_waits_and_respects_request_spacing():
    class Clock:
        t = 0
        def clock(self): return self.t
        def sleep(self, n): self.t += n
    clock = Clock()
    calls = []
    def opener(request, timeout):
        calls.append((request.full_url, clock.t, timeout))
        if len(calls) == 1: raise HTTPError(request.full_url, 429, 'rate limited', {'Retry-After':'70'}, None)
        return io.BytesIO(b'{"player": []}')
    client = pilot.Client(24, opener, clock.clock, clock.sleep, wall_clock=clock.clock)
    assert client.request('searchplayers.php', {'p':'Kylian_Mbappé'}) == {'player':[]}
    assert calls[1][1] >= 70 and 'Kylian_Mbapp%C3%A9' in calls[0][0]
    client.request('searchplayers.php', {'p':'another'})
    assert calls[2][1] - calls[1][1] >= 2.5


def test_rate_limit_persists_across_restarts(tmp_path):
    class Clock:
        t = 1000
        def clock(self): return self.t
        def sleep(self, n): self.t += n
    clock=Clock(); times=[]
    def opener(request, timeout):
        times.append(clock.t)
        return io.BytesIO(b'{"player": []}')
    path=tmp_path/'request-times.json'
    first=pilot.Client(2, opener, clock.clock, clock.sleep, path, clock.clock)
    first.request('searchplayers.php', {'p':'a'})
    first.request('searchplayers.php', {'p':'b'})
    restarted=pilot.Client(2, opener, clock.clock, clock.sleep, path, clock.clock)
    restarted.request('searchplayers.php', {'p':'c'})
    assert times[1]-times[0] >= 30 and times[2]-times[0] >= 60


def test_hard_http_error_fails_without_retries():
    calls=[]
    def opener(request, timeout):
        calls.append(request.full_url)
        raise HTTPError(request.full_url, 403, 'forbidden', {}, None)
    with pytest.raises(pilot.ApiError, match='HTTP 403'):
        pilot.Client(opener=opener).request('searchplayers.php', {'p':'a'})
    assert len(calls)==1
