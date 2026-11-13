"""Resumable ticker details share the raw US job's lock and request clock."""

from copy import deepcopy
from datetime import date
import fcntl
import hashlib
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from daily_stock_report.market_data.us_metadata_fetch import (
    collect, main, requests_for, validate_payload,
)
from daily_stock_report.market_data.us_verification_fetch import EXCHANGES, us_sessions


AS_OF = date(2026, 11, 12)


def seal(plan):
    plan.pop('plan_sha256', None)
    plan['plan_sha256'] = hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    return plan


def plan():
    sessions = [d.isoformat() for d in us_sessions(AS_OF, 3)]
    return seal({'schema': 'us-source-candidate-plan-v1', 'as_of': AS_OF.isoformat(),
        'sessions': sessions, 'exchanges': list(EXCHANGES), 'acquired_sessions': sessions,
        'not_acquired_sessions': [], 'pending_reference_exchanges': [],
        'raw_acquisition_complete': True, 'reference_complete': True,
        'full_market_verified': False, 'counts': {'candidates': 3},
        'universe': [
            {'symbol': 'AAA', 'kind': 'common_stock', 'provider_type': 'CS', 'venue': 'XNAS',
             'positive_sessions': 3, 'needs_gap_review': False, 'missing_bar_sessions': [], 'nonpositive_bar_sessions': []},
            {'symbol': 'GAP', 'kind': 'adr', 'provider_type': 'ADRC', 'venue': 'XNYS',
             'positive_sessions': 2, 'needs_gap_review': True, 'missing_bar_sessions': sessions[:1], 'nonpositive_bar_sessions': []},
            {'symbol': 'ZERO', 'kind': 'common_stock', 'provider_type': 'CS', 'venue': 'XASE',
             'positive_sessions': 0, 'needs_gap_review': True, 'missing_bar_sessions': sessions, 'nonpositive_bar_sessions': []}]})


def save(path, obj):
    path.write_text(json.dumps(obj)); path.chmod(0o600)


def make_root(tmp_path, p):
    root = tmp_path / 'raw'; root.mkdir(mode=0o700)
    save(root / 'identity.json', {'schema': 'us-raw-verification-v1', 'as_of': p['as_of'],
        'sessions': p['sessions'], 'exchanges': list(EXCHANGES), 'adjusted': True, 'include_otc': False})
    save(root / 'manifest.json', {'status': 'raw_acquisition_complete', 'original_marker': True})
    return root


class Clock:
    def __init__(self): self.now = 1000; self.pauses = []
    def __call__(self): return self.now
    def sleep(self, seconds): self.pauses.append(seconds); self.now += seconds


def transport(calls):
    def fetch(url, headers):
        assert headers['Authorization'] == 'Bearer fixture-key'
        assert 'apiKey' not in url and urlsplit(url).netloc == 'api.massive.com'
        symbol = unquote(urlsplit(url).path.rsplit('/', 1)[1]); calls.append(symbol)
        return json.dumps({'status': 'OK', 'results': {'ticker': symbol, 'type': 'CS',
            'list_date': '1980-01-01', 'composite_figi': 'FIGI-A'}}).encode()
    return fetch


def test_queue_prioritizes_no_quotes_then_gaps_then_remaining_without_dropping_any():
    p = plan(); original = deepcopy(p); rows = requests_for(p)
    assert [r['symbol'] for r in rows] == ['ZERO', 'GAP', 'AAA']
    assert len(rows) == 3 and p == original
    assert all(parse_qs(urlsplit(r['url']).query) == {'date': ['2026-11-12']} for r in rows)
    assert all(r['file'] == 'details-' + hashlib.sha256(r['symbol'].encode()).hexdigest() + '.json' for r in rows)


def test_symbol_path_is_quoted_and_filename_never_uses_the_symbol():
    p = plan(); p['universe'][0]['symbol'] = 'A/B?#%'; seal(p)
    request = next(r for r in requests_for(p) if r['symbol'] == 'A/B?#%')
    assert '/A%2FB%3F%23%25?date=' in request['url']
    assert '/' not in request['file'] and '%' not in request['file']


@pytest.mark.parametrize('field,value', [
    ('raw_acquisition_complete', False), ('reference_complete', False), ('full_market_verified', True),
    ('as_of', '2026-11-14'), ('schema', 'other'), ('not_acquired_sessions', ['2026-11-12']),
    ('acquired_sessions', []), ('pending_reference_exchanges', ['XNAS']),
])
def test_even_rehashed_partial_or_invalid_source_plan_is_rejected(field, value):
    p = plan(); p[field] = value; seal(p)
    with pytest.raises(ValueError): requests_for(p)


def test_hash_tampering_and_duplicate_candidates_are_rejected():
    p = plan(); p['as_of'] = '2026-11-11'
    with pytest.raises(ValueError): requests_for(p)
    p = plan(); p['universe'].append(deepcopy(p['universe'][0])); seal(p)
    with pytest.raises(ValueError): requests_for(p)


@pytest.mark.parametrize('change', [
    {'symbol': '..'}, {'symbol': 'A B'}, {'provider_type': 'ETF'}, {'kind': 'reit'},
    {'venue': 'OTC'}, {'positive_sessions': True}, {'positive_sessions': -1},
    {'needs_gap_review': 1}, {'missing_bar_sessions': ['2026-11-09']},
])
def test_candidate_identity_or_coverage_cannot_bypass_validation(change):
    p = plan(); p['universe'][0].update(change); seal(p)
    with pytest.raises(ValueError): requests_for(p)


def test_optional_metadata_may_be_unknown_and_wellformed_type_conflicts_are_retained():
    request = requests_for(plan())[0]
    assert validate_payload({'status': 'OK', 'results': {'ticker': 'ZERO'}}, request) == 1
    assert validate_payload({'status': 'OK', 'results': {'ticker': 'ZERO', 'list_date': None,
        'type': None, 'composite_figi': None}}, request) == 1
    assert validate_payload({'status': 'OK', 'results': {'ticker': 'ZERO', 'type': 'ETF',
        'list_date': '2026-11-12'}}, request) == 1


@pytest.mark.parametrize('payload', [
    {'status': 'ERROR', 'results': {'ticker': 'ZERO'}},
    {'status': 'OK', 'results': []}, {'status': 'OK', 'results': {'ticker': 'WRONG'}},
    {'status': 'OK', 'results': {'ticker': 'ZERO', 'type': {}}},
    {'status': 'OK', 'results': {'ticker': 'ZERO', 'list_date': '2026-11-13'}},
    {'status': 'OK', 'results': {'ticker': 'ZERO', 'list_date': '20261112'}},
    {'status': 'OK', 'results': {'ticker': 'ZERO', 'list_date': 'bad'}},
    {'status': 'OK', 'results': {'ticker': 'ZERO', 'composite_figi': 1}},
    {'status': 'OK', 'results': {'ticker': 'ZERO', 'share_class_figi': ''}},
    {'status': 'OK', 'results': {'ticker': 'ZERO', 'market_cap': float('inf')}},
])
def test_wrong_or_unsafe_provider_response_is_rejected(payload):
    with pytest.raises(ValueError): validate_payload(payload, requests_for(plan())[0])


def test_checkpoint_resume_shares_raw_clock_and_preserves_original_raw_identity(tmp_path):
    p = plan(); root = make_root(tmp_path, p); clock = Clock(); calls = []
    save(root / 'rate.json', {'last_request': 998, 'provider': 'Massive'})
    before = {name: (root / name).read_bytes() for name in ['identity.json', 'manifest.json']}
    first = collect(root, p, 'fixture-key', max_new=1, transport=transport(calls), sleep=clock.sleep, clock=clock)
    assert first['status'] == 'checkpoint_incomplete' and first['completed_requests'] == 1
    assert calls == ['ZERO'] and clock.pauses == [10.5]
    result = collect(root, p, 'fixture-key', transport=transport(calls), sleep=clock.sleep, clock=clock)
    assert calls == ['ZERO', 'GAP', 'AAA']
    assert result['status'] == 'metadata_acquisition_complete' and result['full_market_verified'] is False
    assert result['completed_requests'] == result['requested_requests'] == 3
    assert all((root / name).read_bytes() == value for name, value in before.items())
    assert (root / 'metadata-identity.json').stat().st_mode & 0o777 == 0o600
    assert (root / 'metadata-manifest.json').stat().st_mode & 0o777 == 0o600


def test_zero_budget_makes_no_request_and_stays_resumable(tmp_path):
    p = plan(); root = make_root(tmp_path, p)
    result = collect(root, p, 'fixture-key', max_new=0, transport=lambda *_: pytest.fail('no request'))
    assert result['status'] == 'checkpoint_incomplete' and result['completed_requests'] == 0
    assert not (root / 'rate.json').exists()


@pytest.mark.parametrize('budget', [-1, True, 1.5, '2'])
def test_invalid_checkpoint_budget_does_not_start_metadata(tmp_path, budget):
    p = plan(); root = make_root(tmp_path, p)
    with pytest.raises(ValueError): collect(root, p, 'fixture-key', max_new=budget)
    assert not (root / 'metadata-identity.json').exists()


def test_collect_rejects_a_symlink_instead_of_using_a_second_lock_namespace(tmp_path):
    p = plan(); root = make_root(tmp_path, p); alias = tmp_path / 'alias'; alias.symlink_to(root)
    with pytest.raises(ValueError): collect(alias, p, 'fixture-key', max_new=0)
    assert not (root / 'metadata-identity.json').exists()


def test_404_is_saved_as_unknown_evidence_not_deleted_or_inferred_as_ipo(tmp_path):
    p = plan(); root = make_root(tmp_path, p); clock = Clock(); calls = []
    def missing(url, headers):
        calls.append(url)
        raise HTTPError(url, 404, 'untrusted fixture message', None, None)
    result = collect(root, p, 'fixture-key', transport=missing, sleep=clock.sleep, clock=clock)
    assert result['absent_requests'] == result['completed_requests'] == 3
    assert result['full_market_verified'] is False
    repeated = collect(root, p, 'fixture-key', transport=lambda *_: pytest.fail('must reuse 404'))
    assert repeated['absent_requests'] == 3 and len(calls) == 3
    for path in root.glob('details-*.absence.json'):
        obj = json.loads(path.read_text())
        assert obj['metadata_verified'] is False and obj['http_status'] == 404
        assert 'list_date' not in obj


@pytest.mark.parametrize('tamper', ['url', 'status', 'time', 'verified', 'permissions'])
def test_tampered_absence_evidence_is_rejected(tmp_path, tamper):
    p = plan(); root = make_root(tmp_path, p); request = requests_for(p)[0]
    path = (root / request['file']).with_suffix('.absence.json')
    proof = {'schema': 'us-metadata-absence-v1', 'request_url': request['url'], 'http_status': 404,
        'observed_at': '2026-11-13T11:00:00+00:00', 'metadata_verified': False}
    if tamper == 'url': proof['request_url'] = 'https://example.com'
    if tamper == 'status': proof['http_status'] = 200
    if tamper == 'time': proof['observed_at'] = '2026-11-13T11:00:00'
    if tamper == 'verified': proof['metadata_verified'] = True
    save(path, proof)
    if tamper == 'permissions': path.chmod(0o644)
    with pytest.raises(ValueError):
        collect(root, p, 'fixture-key', transport=lambda *_: pytest.fail('invalid evidence must fail'))


def test_corrupt_cache_is_not_overwritten_by_a_new_request(tmp_path):
    p = plan(); root = make_root(tmp_path, p); clock = Clock()
    collect(root, p, 'fixture-key', max_new=1, transport=transport([]), sleep=clock.sleep, clock=clock)
    path = root / requests_for(p)[0]['file']; envelope = json.loads(path.read_text())
    envelope['sha256'] = '0' * 64; save(path, envelope); before = path.read_bytes()
    with pytest.raises(ValueError):
        collect(root, p, 'fixture-key', transport=lambda *_: pytest.fail('must not overwrite'))
    assert path.read_bytes() == before


def test_positive_and_absence_evidence_conflict_is_not_silently_resolved(tmp_path):
    p = plan(); root = make_root(tmp_path, p); clock = Clock()
    collect(root, p, 'fixture-key', max_new=1, transport=transport([]), sleep=clock.sleep, clock=clock)
    request = requests_for(p)[0]
    save((root / request['file']).with_suffix('.absence.json'),
         {'schema': 'us-metadata-absence-v1', 'request_url': request['url'], 'http_status': 404,
          'observed_at': '2026-11-13T11:00:00+00:00', 'metadata_verified': False})
    with pytest.raises(ValueError, match='Conflicting'):
        collect(root, p, 'fixture-key', transport=lambda *_: pytest.fail('must not request'))


def test_root_job_lock_prevents_concurrent_bulk_and_metadata_requests(tmp_path):
    p = plan(); root = make_root(tmp_path, p)
    with (root / '.lock').open('w') as lock:
        (root / '.lock').chmod(0o600); fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(ValueError, match='already running'):
            collect(root, p, 'fixture-key', transport=lambda *_: pytest.fail('must not compete'))
    assert not (root / 'metadata-manifest.json').exists()


def test_different_raw_or_metadata_identity_cannot_be_resumed(tmp_path):
    p = plan(); root = make_root(tmp_path, p)
    save(root / 'metadata-identity.json', {'schema': 'other'})
    with pytest.raises(ValueError): collect(root, p, 'fixture-key', max_new=0)
    (root / 'metadata-identity.json').unlink()
    original = json.loads((root / 'identity.json').read_text()); original['as_of'] = '2026-11-11'
    save(root / 'identity.json', original)
    with pytest.raises(ValueError): collect(root, p, 'fixture-key', max_new=0)


def test_forbidden_provider_access_does_not_save_absence_or_reflect_error(tmp_path):
    p = plan(); root = make_root(tmp_path, p)
    def denied(url, headers): raise HTTPError(url, 403, 'untrusted fixture message', None, None)
    with pytest.raises(ValueError) as raised: collect(root, p, 'fixture-key', transport=denied)
    assert 'untrusted' not in str(raised.value) and 'fixture-key' not in str(raised.value)
    assert not list(root.glob('*.absence.json'))
    assert json.loads((root / 'metadata-manifest.json').read_text())['status'] == 'incomplete'


def test_wait_for_raw_cli_loads_plan_only_after_taking_original_lock(tmp_path, monkeypatch):
    p = plan(); root = make_root(tmp_path, p); key_file = tmp_path / 'keys.json'
    save(key_file, {'MASSIVE_API_KEY': 'fixture-key'})
    import daily_stock_report.market_data.us_metadata_fetch as module
    def loaded(destination):
        with (root / '.lock').open('a') as other:
            with pytest.raises(OSError): fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert destination == root
        return p
    monkeypatch.setattr(module, 'load_us_source_plan', loaded)
    monkeypatch.setattr('sys.argv', ['worker', '--destination', str(root), '--key-file', str(key_file),
        '--wait-for-raw', '--max-new', '0'])
    assert main() == 0
    assert json.loads((root / 'metadata-manifest.json').read_text())['status'] == 'checkpoint_incomplete'


def test_wait_for_raw_does_not_treat_failed_bulk_as_complete(tmp_path, monkeypatch, capsys):
    p = plan(); root = make_root(tmp_path, p); key_file = tmp_path / 'keys.json'
    save(key_file, {'MASSIVE_API_KEY': 'fixture-key'})
    import daily_stock_report.market_data.us_metadata_fetch as module
    p['raw_acquisition_complete'] = False; seal(p)
    monkeypatch.setattr(module, 'load_us_source_plan', lambda _: p)
    monkeypatch.setattr('sys.argv', ['worker', '--destination', str(root), '--key-file', str(key_file), '--wait-for-raw'])
    assert main() == 1
    assert 'fixture-key' not in capsys.readouterr().out
    assert not (root / 'metadata-manifest.json').exists()
