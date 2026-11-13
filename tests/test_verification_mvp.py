from copy import deepcopy
from fractions import Fraction

from daily_stock_report.snapshot import parse_snapshot
from daily_stock_report.verification import build_verification_export
from daily_stock_report.verification_mvp import sample_rankings, close_only_row


def test_sample_ranking_does_not_change_blocked_full_market_pr(payload_factory):
    p=payload_factory(histories=(253,253,253),markets=('US',))
    p['markets'][0]['series'][2]['bars'].pop()
    before=deepcopy(p)
    export=build_verification_export(parse_snapshot(p))
    rankings=sample_rankings(export)
    assert all(r.pr is None for r in export.markets[0].rows)
    assert rankings=={'US':{'US_S0':50,'US_S1':50}}
    assert p==before


def test_single_score_never_becomes_a_fake_percentile(payload_factory):
    p=payload_factory(histories=(253,1),markets=('US',))
    assert sample_rankings(build_verification_export(parse_snapshot(p)))=={'US':{}}


def test_unadjusted_taiwan_close_cannot_generate_technical_signals():
    row=close_only_row('2330',Fraction(12345,10),'2026-11-13')
    assert row['close']==1234.5
    assert all(row[k] is None for k in ('sma50','sma150','sma200','sma50_gt150',
        'sma50_gt200','sma150_gt200','pr','rs_line_new_high_3m'))
    assert row['history_sessions']==1 and row['history_start']=='2026-11-13'
    missing=close_only_row('4804',None,'2026-11-13')
    assert missing['close'] is None and missing['history_sessions']==0
