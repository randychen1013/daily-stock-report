# 007框架與安全研究

查核2026-11-12，primary sources：

- [Django支援版本](https://www.djangoproject.com/download/)：5.2 LTS安全支援至2028-04，5.2.19為查核時patch；[5.2相容性](https://docs.djangoproject.com/en/5.2/releases/5.2/)於5.2.8起支援Python3.14。
- [Axes9.0.0套件資料](https://pypi.org/project/django-axes/)、[官方設定](https://django-axes.readthedocs.io/en/stable/4_configuration.html)：username與IP分別節流，5次／15分鐘；只信實際peer IP，不信任客戶端X-Forwarded-For。
- [pytest-django changelog](https://pytest-django.readthedocs.io/en/stable/changelog.html)：4.14相容目前Django／Python／pytest組合。
- [Django security](https://docs.djangoproject.com/en/5.2/topics/security/)不自行提供登入節流；保留框架CSRF與輸出轉義。
- [LoginRequiredMiddleware](https://docs.djangoproject.com/en/5.2/ref/middleware/#django.contrib.auth.middleware.LoginRequiredMiddleware)預設保護所有入口；只讓框架登入頁公開。
- [Django部署清單](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)與[權限行為](https://docs.djangoproject.com/en/5.2/ref/contrib/auth/#django.contrib.auth.models.User.has_perm)：超級使用者可能通過has_perm，故本人修改規則直接比owner，不用角色權限繞過。

開發key使用本機私密檔案，不追蹤；test使用明示測試專用key及記憶體DB；production要求環境提供secret、host、DB、static、環境及build ref。HSTS子網域／preload須依真正網域部署範圍處理，不假定所有子網域可用HTTPS；實際check結果另記，不宣稱雲端或安全認證完成。
