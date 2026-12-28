# -*- coding: utf-8 -*-
"""مسیرهای پرداخت آزمایشی (شبیه‌ساز فقط در pytest فعال است): موفق، ناموفق، انصراف،
در انتظار و callback تکراری. هدف: فقط پرداخت تأییدشده دسترسی بدهد و تکرار آن
خرید یا دسترسی تکراری نسازد."""
from models import Enrollment, Order, PaymentLog, User, db
import re

from test_purchase_e2e import _csrf as _form_csrf, _make_course, _register_buyer


def _csrf(client, path='/'):
    """توکن از فرم یا از متای csrf-token (صفحه‌هایی که فرم ندارند)."""
    html = client.get(path).text
    m = re.search(r'name="_csrf_token" value="([^"]+)"', html) or re.search(r'name="csrf-token" content="([^"]+)"', html)
    assert m, 'توکن CSRF در صفحهٔ {} پیدا نشد'.format(path)
    return m.group(1)


def _enable_sandbox(app):
    from models import Setting
    with app.app_context():
        s = db.session.get(Setting, 'sandbox_mode')
        if s:
            s.value = '1'
        else:
            db.session.add(Setting(key='sandbox_mode', value='1'))
        db.session.commit()
    # تنظیمات ۶۰ ثانیه کش می‌شوند؛ ورودی مستقیم دیتابیس باید کش را باطل کند
    app.clear_cache()


def _buy(client, app, course_id, gateway='sandbox'):
    """سبد → تسویه → انتخاب درگاه؛ برمی‌گرداند کد سفارش."""
    _enable_sandbox(app)
    client.post('/api/cart/add', data={'_csrf_token': _csrf(client, '/courses'), 'course_id': course_id},
                headers={'X-CSRF-Token': _csrf(client, '/courses')})
    r = client.post('/checkout', data={'_csrf_token': _csrf(client, '/checkout'), 'action': 'create_order',
                                       'installment_count': 0}, follow_redirects=False)
    assert r.status_code == 302, 'تسویه ساخته نشد'
    with app.app_context():
        code = Order.query.order_by(Order.id.desc()).first().code
    client.post(f'/pay/{code}', data={'_csrf_token': _csrf(client, f'/pay/{code}'), 'gateway': gateway},
                follow_redirects=False)
    return code


def _state(app, code, course_id):
    with app.app_context():
        o = Order.query.filter_by(code=code).first()
        user = User.query.filter_by(email='buyer@e2e.ir').first()
        n = Enrollment.query.filter_by(user_id=user.id, course_id=course_id).count()
        paid_logs = PaymentLog.query.filter_by(order_id=o.id, status='paid').count()
        return o.status, n, paid_logs


def _bank(client, code, decision):
    return client.post(f'/pay/sandbox/{code}', data={'_csrf_token': _csrf(client, f'/pay/sandbox/{code}'),
                                                       'decision': decision}, follow_redirects=False)


def test_sandbox_success_grants_access_exactly_once(client, app):
    cid = _make_course(app, slug='pay-ok')
    assert _register_buyer(client, email='buyer@e2e.ir', phone='09121110001').status_code == 302
    code = _buy(client, app, cid)
    assert _state(app, code, cid) == ('pending', 0, 0), 'قبل از پرداخت نباید دسترسی باشد'
    r = _bank(client, code, 'ok')
    assert 'success' in (r.headers.get('Location') or '')
    assert _state(app, code, cid) == ('paid', 1, 1)
    # callback تکراری (دو بار) نباید سفارش، دسترسی یا ثبت پرداخت را تکرار کند
    # callback تکراری مستقیم به POST می‌رسد (صفحهٔ شبیه‌ساز پس از پرداخت دیگر باز نیست)
    for _ in range(2):
        client.post(f'/pay/sandbox/{code}', data={'_csrf_token': _csrf(client, '/courses'), 'decision': 'ok'},
                    follow_redirects=False)
    assert _state(app, code, cid) == ('paid', 1, 1)


def test_failed_payment_grants_no_access(client, app):
    cid = _make_course(app, slug='pay-fail')
    _register_buyer(client, email='buyer@e2e.ir', phone='09121110001')
    code = _buy(client, app, cid)
    _bank(client, code, 'fail')
    status, n, paid = _state(app, code, cid)
    assert status == 'failed' and n == 0 and paid == 0


def test_cancelled_payment_grants_no_access(client, app):
    cid = _make_course(app, slug='pay-cancel')
    _register_buyer(client, email='buyer@e2e.ir', phone='09121110001')
    code = _buy(client, app, cid)
    _bank(client, code, 'cancel')
    status, n, paid = _state(app, code, cid)
    assert status == 'canceled' and n == 0 and paid == 0


def test_failed_then_retried_success_grants_once(client, app):
    """پرداخت ناموفق و سپس موفق روی همان سفارش: یک دسترسی، بدون ثبت paid تکراری."""
    cid = _make_course(app, slug='pay-retry')
    _register_buyer(client, email='buyer@e2e.ir', phone='09121110001')
    code = _buy(client, app, cid)
    _bank(client, code, 'fail')
    client.post(f'/pay/{code}', data={'_csrf_token': _csrf(client, f'/pay/{code}'), 'gateway': 'sandbox'},
                follow_redirects=False)
    _bank(client, code, 'ok')
    assert _state(app, code, cid) == ('paid', 1, 1)


def test_pending_order_is_not_paid_and_not_accessible(client, app):
    cid = _make_course(app, slug='pay-pending')
    _register_buyer(client, email='buyer@e2e.ir', phone='09121110001')
    code = _buy(client, app, cid)
    r = client.get(f'/learn/{cid}', follow_redirects=False)
    assert r.status_code in (302, 403, 404), 'سفارش در انتظار نباید دسترسی درس بدهد'
    assert _state(app, code, cid) == ('pending', 0, 0)
