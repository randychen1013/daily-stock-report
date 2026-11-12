"""Member-readable report previews are fixed to saved runs and never deliver."""

from copy import deepcopy
import json
from hashlib import sha256

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from daily_stock_report.strategy_config import default_settings
from daily_stock_report.webapp.models import ScreeningRun, Strategy, SettingPreview
from daily_stock_report.webapp.run_services import run_strategy
from daily_stock_report.webapp.services import create_preview, confirm_preview

pytestmark = pytest.mark.django_db


@pytest.fixture
def saved():
    owner = get_user_model().objects.create_user("report-owner")
    friend = get_user_model().objects.create_user("report-friend")
    draft = create_preview(owner, name='<script>alert("name")</script>', config=default_settings())
    strategy = confirm_preview(owner, draft.pk)
    run = run_strategy(owner, strategy.pk, expected_revision=1).run
    return owner, friend, strategy, run


def test_members_can_preview_all_formats_without_new_state_or_live_evaluation(saved, client, monkeypatch):
    owner, friend, strategy, run = saved
    before = (Strategy.objects.count(), SettingPreview.objects.count(), ScreeningRun.objects.count())
    def forbidden(*args, **kwargs):
        pytest.fail("Preview must not recalculate or use network")
    monkeypatch.setattr('daily_stock_report.webapp.run_services.evaluate_settings', forbidden)
    monkeypatch.setattr('urllib.request.urlopen', forbidden)
    for user in (owner, friend):
        client.force_login(user, backend='django.contrib.auth.backends.ModelBackend')
        response = client.get(reverse('run-notifications', args=[run.pk]))
        assert response.status_code == 200
        text = response.content.decode()
        assert all(label in text for label in ('Gmail', 'LINE', 'Notion', '尚未投遞'))
        assert '<script>alert' not in text and '&lt;script&gt;' in text
        assert response.context['report'].text.count('RS 99') == 2
        assert response['Cache-Control'] == 'private, no-store'
    assert before == (Strategy.objects.count(), SettingPreview.objects.count(), ScreeningRun.objects.count())


def test_preview_uses_saved_name_and_result_after_strategy_changes(saved, client):
    owner, friend, strategy, run = saved
    changed = default_settings(); changed['markets']['US']['filters']['rs_threshold'] = 99
    draft = create_preview(owner, strategy_id=strategy.pk, expected_revision=1, name='new name', config=changed)
    confirm_preview(owner, draft.pk)
    client.force_login(friend, backend='django.contrib.auth.backends.ModelBackend')
    response = client.get(reverse('run-notifications', args=[run.pk]))
    assert response.status_code == 200
    assert '第1版' in response.context['report'].text and 'new name' not in response.context['report'].text


def test_anonymous_and_non_get_are_rejected(saved, client):
    owner, _, _, run = saved; path = reverse('run-notifications', args=[run.pk])
    assert client.get(path).status_code == 302
    client.force_login(owner, backend='django.contrib.auth.backends.ModelBackend')
    assert client.post(path).status_code == 405
    assert client.get(reverse('run-notifications', args=['00000000-0000-0000-0000-000000000099'])).status_code == 404


@pytest.mark.parametrize('change', ['result', 'config', 'status', 'source', 'digest'])
def test_corrupted_saved_metadata_is_rejected_without_writes(saved, client, change):
    owner, _, _, run = saved
    if change == 'result':
        result = deepcopy(run.result); result['markets'][0]['matched_symbols'] = []
        ScreeningRun.objects.filter(pk=run.pk).update(result=result)
    elif change == 'config':
        config = deepcopy(run.revision.config); config['markets']['US']['benchmark'] = 'CHANGED'
        type(run.revision).objects.filter(pk=run.revision_id).update(config=config)
    else:
        field = {'status':'status','source':'source_snapshot_id','digest':'config_digest'}[change]
        ScreeningRun.objects.filter(pk=run.pk).update(**{field:'changed'})
    client.force_login(owner, backend='django.contrib.auth.backends.ModelBackend')
    response = client.get(reverse('run-notifications', args=[run.pk]))
    assert response.status_code == 409 and ScreeningRun.objects.count() == 1


def test_invalid_but_self_consistently_digested_result_is_rejected(saved, client):
    owner, _, _, run = saved
    result = deepcopy(run.result); result['markets'][0]['matched_symbols'] = ['NOT_A_REAL_MATCH']
    digest = sha256(json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    ScreeningRun.objects.filter(pk=run.pk).update(result=result, result_digest=digest)
    client.force_login(owner, backend='django.contrib.auth.backends.ModelBackend')
    assert client.get(reverse('run-notifications', args=[run.pk])).status_code == 409


def test_notion_preview_shows_daily_page_and_full_saved_stock_tables(saved, client):
    owner, _, _, run = saved
    client.force_login(owner, backend='django.contrib.auth.backends.ModelBackend')
    response = client.get(reverse('run-notifications', args=[run.pk]))
    assert response.status_code == 200
    plan = response.context['notion_plan']
    assert plan['plan_version'] == '1' and 'parent' not in plan['page']
    text = response.content.decode()
    assert '每日頁面' in text and '股票代號' in text and '篩選狀態' in text
    assert len(plan['tables']) == 2
    for market in run.result['markets']:
        section = next(item for item in response.context['report'].sections if item.market == market['market'])
        assert {row.symbol for row in section.rows if row.outcome == 'matched'} == set(market['matched_symbols'])
