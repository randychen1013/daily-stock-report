"""Private LINE and Notion daily delivery with durable, non-secret status.

Endpoints follow the LINE push-message and Notion page/block APIs. Network
ambiguity is not automatically retried, preventing duplicate pages/messages.
"""

import hashlib
import json
from pathlib import Path
import re
import sqlite3
from urllib.error import HTTPError
from urllib.request import Request, build_opener
from uuid import UUID, uuid4

from ..market_data.acquisition_io import _NoRedirect, load_private, save_private_json, strict_json
from .formats import _chunks


def _request(method, url, token, payload, *, version=None, retry_key=None, transport=None):
    allowed = ('https://api.line.me/v2/bot/message/push', 'https://api.notion.com/v1/pages')
    if url not in allowed and not re.fullmatch(r'https://api\.notion\.com/v1/blocks/[0-9a-f-]{36}/children', url):
        raise ValueError('Notification endpoint is not allowed')
    if not isinstance(token, str) or not token or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise ValueError('Invalid notification credential')
    headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
    if version:
        headers['Notion-Version'] = version
    if retry_key:
        headers['X-Line-Retry-Key'] = str(UUID(retry_key))
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
    if len(raw) > 490000:
        raise ValueError('Notification payload exceeds size limit')
    try:
        if transport is None:
            request = Request(url, data=raw, headers=headers, method=method)
            with build_opener(_NoRedirect()).open(request, timeout=30) as response:
                status = response.status
                body = response.read(1024 * 1024 + 1)
        else:
            status, body = transport(method, url, headers, raw)
        if not 200 <= status < 300 or not isinstance(body, bytes) or len(body) > 1024 * 1024:
            raise ValueError
        result = strict_json(body) if body else {}
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (HTTPError, Exception):
        raise ValueError('Notification provider acceptance is unconfirmed') from None


def _rich(text):
    return [{'type': 'text', 'text': {'content': str(text)}}]


def _line(config, result, *, transport=None):
    token, targets = config.get('channel_access_token'), config.get('targets')
    if (not isinstance(targets, list) or not targets or len(targets) != len(set(targets))
            or any(not isinstance(t, str) or not re.fullmatch(r'[UCR][0-9a-f]{32}', t) for t in targets)):
        raise ValueError('Invalid LINE targets')
    messages = [{'type': 'text', 'text': part}
                for part in _chunks(Path(result['body_path']).read_text(encoding='utf-8'), 5000)]
    for target in targets:
        for start in range(0, len(messages), 5):
            _request('POST', 'https://api.line.me/v2/bot/message/push', token,
                     {'to': target, 'messages': messages[start:start + 5]},
                     retry_key=str(uuid4()), transport=transport)
    return {'status': 'provider_accepted', 'target_count': len(targets), 'message_count': len(messages)}


def _table_rows(result, market):
    path = Path(result['web_bundle_path'])
    if path.is_symlink():
        raise ValueError('Invalid table source')
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as connection:
        if dict(connection.execute('SELECT key, value FROM meta')).get('snapshot_id') != result['snapshot_id']:
            raise ValueError('Notion table source conflicts with report')
        cursor = connection.execute('SELECT symbol, name, close, pr, sample_pr, sma50, sma150, sma200 '
                                    'FROM stocks WHERE market = ? AND is_benchmark = 0 ORDER BY symbol', (market,))
        for symbol, name, close, pr, sample, ma50, ma150, ma200 in cursor:
            values = (symbol, name or symbol, close, pr, sample, ma50, ma150, ma200)
            yield {'object': 'block', 'type': 'table_row', 'table_row': {
                'cells': [_rich('—' if value is None else value) for value in values]}}


def _notion(config, result, *, transport=None):
    token = config.get('integration_token')
    try:
        parent = str(UUID(config.get('parent_page_id')))
    except (ValueError, TypeError, AttributeError):
        raise ValueError('Invalid Notion parent page') from None
    version = '2022-06-28'
    body = Path(result['body_path']).read_text(encoding='utf-8')
    blocks = [{'object': 'block', 'type': 'paragraph', 'paragraph': {'rich_text': _rich(part)}}
              for part in _chunks(body, 2000)]
    title = f"每日選股 台股 {result['markets']['TW']['as_of']} / 美股 {result['markets']['US']['as_of']}"
    response = _request('POST', 'https://api.notion.com/v1/pages', token,
                        {'parent': {'page_id': parent},
                         'properties': {'title': {'type': 'title', 'title': _rich(title)}},
                         'children': blocks[:100]}, version=version, transport=transport)
    try:
        page_id = str(UUID(response['id']))
    except (ValueError, TypeError, AttributeError, KeyError):
        raise ValueError('Notion page creation is unconfirmed') from None
    for start in range(100, len(blocks), 100):
        _request('PATCH', f'https://api.notion.com/v1/blocks/{page_id}/children', token,
                 {'children': blocks[start:start + 100]}, version=version, transport=transport)
    total = 0
    for market in ('TW', 'US'):
        rows = list(_table_rows(result, market)); total += len(rows)
        header = {'object': 'block', 'type': 'table_row', 'table_row': {'cells': [_rich(s) for s in
            ('代碼', '名稱', '收盤', '正式PR', '樣本PR', 'SMA50', 'SMA150', 'SMA200')]}}
        created = _request('PATCH', f'https://api.notion.com/v1/blocks/{page_id}/children', token,
                           {'children': [
                               {'object': 'block', 'type': 'heading_2', 'heading_2': {'rich_text': _rich(market)}},
                               {'object': 'block', 'type': 'table', 'table': {'table_width': 8,
                                 'has_column_header': True, 'has_row_header': False,
                                 'children': [header, *rows[:99]]}}]}, version=version, transport=transport)
        try:
            table_id = str(UUID(created['results'][1]['id']))
        except (ValueError, TypeError, AttributeError, KeyError, IndexError):
            raise ValueError('Notion stock table creation is unconfirmed') from None
        for start in range(99, len(rows), 100):
            _request('PATCH', f'https://api.notion.com/v1/blocks/{table_id}/children', token,
                     {'children': rows[start:start + 100]}, version=version, transport=transport)
    return {'status': 'provider_accepted', 'page_id': page_id, 'stock_count': total}


def deliver_daily_channels(config, result, state_dir, *, transport=None):
    """Deliver configured channels independently; absent destinations remain explicit."""
    statuses = {}
    for channel, deliver in (('line', _line), ('notion', _notion)):
        path = config.get(channel + '_credentials')
        if not path:
            statuses[channel] = {'status': 'not_configured'}; continue
        if not Path(path).is_file():
            statuses[channel] = {'status': 'missing_credentials'}; continue
        try:
            raw = load_private(path)
            credentials = strict_json(raw)
            if not isinstance(credentials, dict):
                raise ValueError
            token = credentials.get('channel_access_token' if channel == 'line' else 'integration_token')
            if not isinstance(token, str) or not token or any(not 33 <= ord(c) <= 126 for c in token):
                raise ValueError('Invalid notification credential')
            if channel == 'line':
                targets = credentials.get('targets')
                if (not isinstance(targets, list) or not targets or len(targets) != len(set(targets))
                        or any(not isinstance(t, str) or not re.fullmatch(r'[UCR][0-9a-f]{32}', t) for t in targets)):
                    raise ValueError('Invalid LINE destination')
            else:
                UUID(credentials.get('parent_page_id'))
            destination = ({'targets': credentials.get('targets')} if channel == 'line'
                           else {'parent_page_id': credentials.get('parent_page_id')})
            identity = hashlib.sha256((result['snapshot_id'] + ':' + channel).encode()
                                      + json.dumps(destination, sort_keys=True).encode()).hexdigest()
            receipt = Path(state_dir) / (channel + '-' + identity + '.json')
            if receipt.exists():
                previous = strict_json(load_private(receipt))
                statuses[channel] = {'status': 'already_accepted' if previous.get('status') == 'provider_accepted'
                                     else 'delivery_unknown'}
                continue
            save_private_json(receipt, {'status': 'sending', 'snapshot_id': result['snapshot_id']})
            try:
                accepted = deliver(credentials, result, transport=transport)
                save_private_json(receipt, {**accepted, 'snapshot_id': result['snapshot_id']}, replace=True)
                statuses[channel] = {'status': 'provider_accepted'}
            except Exception:
                save_private_json(receipt, {'status': 'delivery_unknown', 'snapshot_id': result['snapshot_id']}, replace=True)
                statuses[channel] = {'status': 'delivery_unknown'}
        except Exception:
            statuses[channel] = {'status': 'invalid_credentials_or_receipt'}
    return statuses
