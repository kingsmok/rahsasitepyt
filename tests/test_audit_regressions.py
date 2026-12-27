# -*- coding: utf-8 -*-
"""رگرسیون‌تست‌های ممیزی — هر تست یک ایراد تأییدشده را قفل می‌کند."""
import json

from flask import g

from models import db, User
from ext_models import MarketOrder


def test_marketplace_stock_error_path_has_no_nameerror(app):
    """ایراد: `_lexc` تعریف نشده بود و خطای مسیر موجودی، NameError می‌داد."""
    from marketplace import admin_order_status
    with app.app_context():
        u = User(name='adm', email='adm-audit@x.ir', phone='09121110001',
                 role='admin', is_active=True)
        u.set_password('adm12345')
        db.session.add(u)
        db.session.flush()
        mo = MarketOrder(channel='basalam', external_id='AUD-1', status='new',
                         total=0,
                         items=json.dumps([{'product_id': 1, 'quantity': 'bad'}]))
        db.session.add(mo)
        db.session.commit()
        oid = mo.id
        with app.test_request_context(method='POST', data={'status': 'accepted'}):
            g.user = u
            resp = admin_order_status(oid)  # نباید استثنا بدهد
            assert resp.status_code == 302


def test_verify_certificate_post_is_rate_limited(client):
    """ایراد: استعلام عمومی گواهی بدون سقف نرخ بود."""
    import app as app_module  # noqa: F401
    statuses = [client.post('/verify-certificate', data={'code': 'X'}).status_code
                for _ in range(32)]
    assert 429 in statuses
    assert statuses[0] != 429


def test_referral_code_uses_secrets_not_random(app, monkeypatch):
    """ایراد DF-018: کد معرف باید با منبع امن ساخته شود."""
    import random
    import gamification
    from models import User
    calls = []
    import secrets as _secrets
    real_choice = _secrets.choice

    def spy(seq):
        calls.append(1)
        return real_choice(seq)

    monkeypatch.setattr(_secrets, 'choice', spy)
    # random.choices نباید برای کد معرف صدا زده شود
    monkeypatch.setattr(random, 'choices', lambda *a, **k: (_ for _ in ()).throw(AssertionError('random used')))
    with app.app_context():
        u = User(name='ref', email='ref-audit@x.ir', phone='09121110002', role='student', is_active=True)
        db.session.add(u)
        db.session.flush()
        code = gamification.make_referral_code(u)
        assert len(code) == 8 and calls


def test_login_block_log_masks_email(app, client, caplog):
    """ایراد DF-022: ایمیل کامل نباید در لاگ ورود بیاید."""
    import logging
    from blueprints.auth import _mask_email
    assert _mask_email('someone@example.ir') == 'so***@example.ir'
    with app.app_context():
        u = User(name='inactive', email='inactive-audit@x.ir', phone='09121110003', role='student', is_active=False)
        u.set_password('pass12345')
        db.session.add(u)
        db.session.commit()
    with caplog.at_level(logging.INFO, logger='academy.auth'):
        from tests.conftest import login
        login(client, 'inactive-audit@x.ir', 'pass12345')
    joined = '\n'.join(r.getMessage() for r in caplog.records if r.name == 'academy.auth')
    assert 'inactive-audit@x.ir' not in joined
