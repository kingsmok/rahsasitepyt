# -*- coding: utf-8 -*-
"""DF-033: خطای شبکه هنگام تأیید پرداخت (پس از کسر احتمالی پول) نباید سفارش را «ناموفق» کند.

این تست بدون درگاه زنده و با تابع تأیید ساختگی اجرا می‌شود. تا وقتی سیاست پرداخت
در حالت «نامعلوم» تصمیم گرفته نشده، رفتار فعلی شکست‌خورده است؛ پس xfail رسمی است
(strict): اگر اصلاح شود و تست پاس شود، xfail خودش خطا می‌دهد و باید حذف شود.
"""
import pytest

from models import Order, db
from test_payment_journeys import _buy, _csrf  # noqa: F401  (helpers)
from test_purchase_e2e import _make_course, _register_buyer


@pytest.mark.xfail(strict=True, reason='DF-033: خطای تأیید پرداخت سفارش را failed می‌کند')
def test_verify_exception_does_not_mark_order_failed(app, client, monkeypatch):
    course_id = _make_course(app, price=150000, slug='df033-course')
    _register_buyer(client, email='buyer@e2e.ir', phone='09121119033')
    code = _buy(client, app, course_id, gateway='sandbox')
    with app.app_context():
        o = Order.query.filter_by(code=code).first()
        o.gateway = 'zarinpal'
        o.status = 'pending'
        db.session.commit()

    import gateways

    def _boom(*a, **k):
        raise TimeoutError('بازه زمانی درگاه پس از کسر احتمالی وجه')

    monkeypatch.setattr(gateways, 'verify_payment', _boom)
    client.get(f'/pay/verify/zarinpal?code={code}&Authority=A1&Status=OK', follow_redirects=False)
    with app.app_context():
        status = Order.query.filter_by(code=code).first().status
    assert status != 'failed', 'سفارش پس از خطای تأیید نباید به‌عنوان ناموفق ثبت شود'
