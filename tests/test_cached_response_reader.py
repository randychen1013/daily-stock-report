"""Offline audits must verify original evidence without accessing credentials."""
import base64
import hashlib
import pytest
from daily_stock_report.market_data.acquisition_io import (
    read_cached_response, save_private_json,
)

URL = 'https://api.massive.com/resource'


def envelope(raw=b'{ "rows": [1] }\n'):
    return {'request_url': URL, 'raw_base64': base64.b64encode(raw).decode(),
            'sha256': hashlib.sha256(raw).hexdigest(),
            'retrieved_at': '2026-11-13T08:00:00+00:00'}


def test_offline_reader_returns_payload_and_original_provenance_without_writing(tmp_path):
    path = tmp_path / 'response.json'
    e = envelope(); save_private_json(path, e)
    before = path.read_bytes(); checked = []
    payload, proof = read_cached_response(path, URL, lambda p: checked.append(p['rows']))
    assert payload == {'rows': [1]} and checked == [[1]]
    assert proof == {k:e[k] for k in ('request_url', 'sha256', 'retrieved_at')}
    assert path.read_bytes() == before


@pytest.mark.parametrize('change', [
    {'request_url': URL + '/other'}, {'raw_base64': '!!!'}, {'sha256': '0'*64},
    {'retrieved_at': '2026-11-13T08:00:00'}, {'retrieved_at': None},
    {'raw_base64': None}, {'sha256': None},
])
def test_reader_rejects_untrusted_envelope(tmp_path, change):
    path = tmp_path / 'response.json'; e = envelope(); e.update(change)
    save_private_json(path, e)
    with pytest.raises(ValueError): read_cached_response(path, URL, lambda _: None)


@pytest.mark.parametrize('raw', [b'{"x":1,"x":2}', b'{"x":NaN}', b'invalid'])
def test_reader_rejects_invalid_original_json(tmp_path, raw):
    path = tmp_path / 'response.json'; save_private_json(path, envelope(raw))
    with pytest.raises(ValueError): read_cached_response(path, URL, lambda _: None)


def test_reader_propagates_domain_validation(tmp_path):
    path = tmp_path / 'response.json'; save_private_json(path, envelope())
    def reject(_): raise ValueError('Invalid domain payload')
    with pytest.raises(ValueError, match='Invalid domain payload'):
        read_cached_response(path, URL, reject)


def test_reader_rejects_nonprivate_file_and_symlink(tmp_path):
    path = tmp_path / 'response.json'; save_private_json(path, envelope())
    path.chmod(0o644)
    with pytest.raises(ValueError): read_cached_response(path, URL, lambda _: None)
    path.chmod(0o600); link = tmp_path / 'link.json'; link.symlink_to(path)
    with pytest.raises(ValueError): read_cached_response(link, URL, lambda _: None)
