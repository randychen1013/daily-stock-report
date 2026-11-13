# 全量驗證欄位計算

```python
from daily_stock_report import load_snapshot
from daily_stock_report.verification import build_verification_export, verification_to_dict

source = load_snapshot("your-validated-snapshot.json")
result = verification_to_dict(build_verification_export(source))
```

新模組不讀網路／env／DB、不寄信，輸入須經既有snapshot loader驗證。它保留全部合資格股票，不依PR門檻／MA／原100檔限制刪列；股票名稱／板別由資料來源另join，不能由代碼長度猜。

三個MA比較獨立，缺值為null；PR沿用各市場共池與部分期間模型。RS線檢查最近63日各自含當日的252日窗口，至少314市場日期可全部檢查。只要有效窗口有創高就true；63次完整全無才false；其餘null。latest_confirmed與checked_sessions揭露只能確認到哪裡，不補0或縮year窗口。

scope永遠是declared_snapshot_universe，且保留is_demo／price_basis／cutoff。成功算出列並不能認證全市場來源；實際寄送仍需當期母體、價格口徑及授權核對。未就緒不得用研究7股寄成全市場。

```sh
uv run --locked pytest tests/test_verification.py
sh scripts/check.sh
```

真正Gmail附件／發送仍待資料帳號與全市場驗收，詳tasks T006/T007。使用者已確認本人Gmail與TAIEX／QQQ，私有地址不在Git。允許評估付費但沒有授權購買。
