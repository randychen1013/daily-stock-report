"""A small, explicit settings form; submitted owner identities are never used."""

from django import forms
from daily_stock_report.strategy_config import SettingsValidationError, default_settings, validate_settings


class StrategyForm(forms.Form):
    name = forms.CharField(label="設定名稱", max_length=80)
    expected_revision = forms.IntegerField(required=False, min_value=0, widget=forms.HiddenInput)

    def __init__(self, *args, config=None, name="", revision=0, **kwargs):
        data = kwargs.get("data", args[0] if args else None)
        if data is not None:
            data = data.copy()
            switch = forms.BooleanField(required=False)
            for prefix in ("tw_", "us_"):
                if not switch.clean(data.get(prefix + "swing_enabled")):
                    for key in ("swing_benchmark", "first", "second", "left", "right", "radius"):
                        data.pop(prefix + key, None)
            if args:
                args = (data, *args[1:])
            else:
                kwargs["data"] = data
        super().__init__(*args, **kwargs)
        config = default_settings() if config is None else config
        self.initial.update(name=name, expected_revision=revision)
        self.market_groups = []
        for market, label in (("TW", "台股"), ("US", "美股")):
            prefix = market.lower() + "_"
            selected = config["markets"][market]
            filters, swing = selected["filters"], selected["swing"]
            fields = {
                "benchmark": forms.CharField(label="RS線比較基準", max_length=32, initial=selected["benchmark"],
                                               help_text=f"示範來源使用 {market}_INDEX；真實代號須有相應資料。"),
                "rs_threshold": forms.IntegerField(label="RS門檻（留空關閉）", required=False, min_value=1, max_value=99, initial=filters["rs_threshold"]),
                "rs_operator": forms.ChoiceField(label="門檻比較", choices=[(">", "大於"), (">=", "大於或等於")], initial=filters["rs_operator"]),
                "sma_enabled": forms.BooleanField(label="啟用收盤價 > SMA50 > SMA150 > SMA200", required=False, initial=filters["sma_enabled"]),
                "rs_line_mode": forms.ChoiceField(label="RS線高點", required=False,
                    choices=[("", "關閉"), ("at_high", "觸及前高（含持平）"), ("breakout", "嚴格突破前高")], initial=filters["rs_line_mode"] or ""),
                "swing_enabled": forms.BooleanField(label="啟用兩低點強弱比較", required=False, initial=swing is not None),
                "swing_benchmark": forms.CharField(label="低點比較基準", required=False, max_length=32, initial=swing["benchmark"] if swing else selected["benchmark"]),
                "first": forms.DateField(label="第一個基準低點", required=False, widget=forms.DateInput(attrs={"type": "date"}), initial=swing["first"] if swing else None),
                "second": forms.DateField(label="第二個基準低點", required=False, widget=forms.DateInput(attrs={"type": "date"}), initial=swing["second"] if swing else None),
                "left": forms.IntegerField(label="左側確認根數（1–20）", required=False, min_value=1, max_value=20, initial=swing["left"] if swing else None),
                "right": forms.IntegerField(label="右側確認根數（1–20）", required=False, min_value=1, max_value=20, initial=swing["right"] if swing else None),
                "radius": forms.IntegerField(label="個股日期前後容許交易日（0–20）", required=False, min_value=0, max_value=20, initial=swing["radius"] if swing else None),
            }
            for key, field in fields.items():
                self.fields[prefix + key] = field
            self.market_groups.append({"label": label, "fields": [self[prefix + key] for key in fields]})

    def clean(self):
        values = super().clean()
        if self.errors:
            return values
        config = {"schema_version": "1", "markets": {}}
        for market in ("TW", "US"):
            p = market.lower() + "_"
            swing = None
            if values[p + "swing_enabled"]:
                for key in ("swing_benchmark", "first", "second", "left", "right", "radius"):
                    if values[p + key] is None or values[p + key] == "":
                        self.add_error(p + key, "啟用低點比較時必須明示此欄位。")
                if self.errors:
                    continue
                swing = {"benchmark": values[p + "swing_benchmark"],
                         "first": values[p + "first"].isoformat(), "second": values[p + "second"].isoformat(),
                         **{key: values[p + key] for key in ("left", "right", "radius")}}
            config["markets"][market] = {"benchmark": values[p + "benchmark"], "swing": swing,
                "filters": {"rs_threshold": values[p + "rs_threshold"], "rs_operator": values[p + "rs_operator"],
                            "sma_enabled": values[p + "sma_enabled"], "rs_line_mode": values[p + "rs_line_mode"] or None}}
        if not self.errors:
            try:
                values["config"] = validate_settings(config)
            except SettingsValidationError:
                raise forms.ValidationError("設定格式不正確，請檢查代號、日期順序及明示參數。") from None
        return values
