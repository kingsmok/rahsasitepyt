# -*- coding: utf-8 -*-
"""ممیزی مسیرهای حیاتی از ابتدا تا انتها (داده ساختگی، محیط تست)."""
import pytest
from flask import g
from conftest import login
from models import db, User, Enrollment, Section, Lesson, Course


def _course(app, slug='audit-cert', lessons=3):
    with app.app_context():
        c = Course(title='دوره ممیزی', slug=slug, price=0, category_id=1, status='published')
        db.session.add(c)
        db.session.flush()
        s = Section(course_id=c.id, title='بخش', sort=0)
        db.session.add(s)
        db.session.flush()
        for i in range(lessons):
            db.session.add(Lesson(section_id=s.id, title=f'جلسه {i+1}', video_type='direct',
                                  video_url='/static/video/sample.mp4', sort=i))
        db.session.commit()
        return c.id


def _enroll_complete(app, cid):
    with app.app_context():
        u = User.query.filter_by(email='demo@test.ir').first()
        en = Enrollment(user_id=u.id, course_id=cid)
        db.session.add(en)
        db.session.commit()
        lessons = [l.id for l in db.session.get(Course, cid).lessons]
        en.save_progress(lessons)
        # همان کاری که مسیر واقعی complete_lesson (student.py) انجام می‌دهد
        from models import utcnow
        en.completed_at = utcnow()
        db.session.commit()
        return en.id


def _csrf(client, path='/verify-certificate'):
    import re
    html = client.get(path).get_data(as_text=True)
    m = re.search(r'name="_csrf_token" value="([^"]+)"', html)
    assert m, 'توکن CSRF در فرم استعلام نیست'
    return m.group(1)


def test_certificate_lifecycle_issue_verify_revoke(app, client):
    """صدور → استعلام معتبر → ابطال توسط ادمین → استعلام باید «باطل» نشان دهد."""
    import re
    from blueprints.admin_content import certificate_revoke
    cid = _course(app)
    eid = _enroll_complete(app, cid)
    login(client, 'demo@test.ir', 'demo123')
    page = client.get(f'/certificate/{cid}')
    assert page.status_code == 200
    m = re.search(r'CRT-[0-9A-F]{12}', page.get_data(as_text=True))
    assert m, 'کد گواهی در صفحه نیست'
    code = m.group(0)
    client.get('/auth/logout')

    v = client.post('/verify-certificate', data={'_csrf_token': _csrf(client), 'code': code})
    vb = v.get_data(as_text=True)
    assert v.status_code == 200
    assert 'تایید شد' in vb, 'گواهی سالم باید تأیید شود'
    assert 'باطل شده' not in vb

    with app.app_context():
        adm = User(name='adm', email='adm-j@x.ir', phone='09121119998', role='admin', is_active=True)
        db.session.add(adm)
        db.session.commit()
        with app.test_request_context(method='POST'):
            g.user = adm
            certificate_revoke(eid)
    v2 = client.post('/verify-certificate', data={'_csrf_token': _csrf(client), 'code': code})
    body2 = v2.get_data(as_text=True)
    # ابطال باید در نتیجه دیده شود (کلمه‌های نتیجهٔ باطل در قالب)
    assert 'باطل شده' in body2, 'ابطال در استعلام دیده نشد'
    assert 'تایید شد' not in body2


def test_verify_rejects_unknown_and_escapes_input(client):
    """کد نامعتبر پاسخ معتبر ندهد و ورودی HTML اجرا نشود."""
    r = client.post('/verify-certificate', data={'_csrf_token': _csrf(client), 'code': '<script>alert(1)</script>'})
    body = r.get_data(as_text=True)
    assert r.status_code == 200
    assert '<script>alert(1)</script>' not in body


def test_verify_public_page_does_not_leak_email(app, client):
    """استعلام عمومی ایمیل دارنده گواهی را نشان ندهد."""
    cid = _course(app, slug='audit-leak')
    _enroll_complete(app, cid)
    login(client, 'demo@test.ir', 'demo123')
    import re
    code = re.search(r'CRT-[0-9A-F]{12}', client.get(f'/certificate/{cid}').get_data(as_text=True)).group(0)
    client.get('/auth/logout')
    body = client.post('/verify-certificate', data={'_csrf_token': _csrf(client), 'code': code}).get_data(as_text=True)
    assert 'demo@test.ir' not in body


def test_student_cannot_open_admin_area(client):
    login(client, 'demo@test.ir', 'demo123')
    r = client.get('/admin/', follow_redirects=False)
    assert r.status_code in (302, 403, 404)
    assert r.status_code != 200


def test_gateway_outage_is_not_reported_as_success(monkeypatch, app):
    """قطع درگاه نباید پرداخت را موفق گزارش دهد."""
    import gateways
    def boom(*a, **k):
        raise ConnectionError('network down')
    monkeypatch.setattr(gateways, 'http_request', boom)
    with app.app_context():
        settings = {'zarinpal_merchant': 'MOCK', 'sandbox_mode': '0'}
        class O: code='ORD-T'; amount=10000; id=1; description='x'
        try:
            res = gateways.start_payment('zarinpal', settings, O(), None, 'http://x/cb')
            ok = bool(res) and getattr(res, 'url', None)
        except Exception:
            ok = False
    assert not ok


def test_issued_certificate_is_verifiable_even_without_completed_at(app, client):
    """گواهی که صفحه‌اش صادر شده باید در استعلام تأیید شود."""
    import re
    cid = _course(app, slug='audit-mismatch')
    eid = _enroll_complete(app, cid)
    with app.app_context():
        en = db.session.get(Enrollment, eid)
        en.completed_at = None  # وضعیت ناسازگار: درصد ۱۰۰ ولی بدون زمان تکمیل
        db.session.commit()
    login(client, 'demo@test.ir', 'demo123')
    code = re.search(r'CRT-[0-9A-F]{12}', client.get(f'/certificate/{cid}').get_data(as_text=True)).group(0)
    client.get('/auth/logout')
    body = client.post('/verify-certificate', data={'_csrf_token': _csrf(client), 'code': code}).get_data(as_text=True)
    assert 'تایید شد' in body


def test_revocation_not_overridden_by_recompleting_one_lesson(app, client):
    """ابطال توسط ادمین نباید با انجام دوباره یک جلسه (مسیر واقعی POST) بی‌اثر شود."""
    import re
    from blueprints.admin_content import certificate_revoke
    cid = _course(app, slug='audit-revoke-redo')
    eid = _enroll_complete(app, cid)
    login(client, 'demo@test.ir', 'demo123')
    code = re.search(r'CRT-[0-9A-F]{12}', client.get(f'/certificate/{cid}').get_data(as_text=True)).group(0)
    with app.app_context():
        lessons = [l.id for l in db.session.get(Course, cid).lessons]
        adm = User(name='adm', email='adm-redo@x.ir', phone='09121119995', role='admin', is_active=True)
        db.session.add(adm)
        db.session.commit()
        with app.test_request_context(method='POST'):
            g.user = adm
            certificate_revoke(eid)
        progress_after_revoke = db.session.get(Enrollment, eid).progress_list()
    # DF-028: پیشرفت دانشجو پس از ابطال حذف نمی‌شود
    assert progress_after_revoke == sorted(lessons)
    # دانشجو آخرین جلسه را دوباره کامل می‌کند (مسیر واقعی)
    client.post(f'/learn/{cid}/complete/{lessons[-1]}', data={'_csrf_token': _csrf(client), 'action': 'complete'})
    with app.app_context():
        assert db.session.get(Enrollment, eid).completed_at is None
    client.get('/auth/logout')
    body = client.post('/verify-certificate', data={'_csrf_token': _csrf(client), 'code': code}).get_data(as_text=True)
    assert 'باطل شده' in body
    assert 'تایید شد' not in body


def utcnow_safe():
    from models import utcnow
    return utcnow()


def test_revoked_certificate_is_listed_and_can_be_reinstated(app, client):
    """ابطال نباید گواهی را از فهرست ادمین پنهان کند؛ بازگردانی باید استعلام را دوباره معتبر کند."""
    import re
    from blueprints.admin_content import certificate_revoke, certificate_reinstate
    from admin_queries import certificate_rows
    cid = _course(app, slug='audit-reinstate')
    eid = _enroll_complete(app, cid)
    login(client, 'demo@test.ir', 'demo123')
    code = re.search(r'CRT-[0-9A-F]{12}', client.get(f'/certificate/{cid}').get_data(as_text=True)).group(0)
    client.get('/auth/logout')
    with app.app_context():
        adm = User(name='adm', email='adm-reinst@x.ir', phone='09121119994', role='admin', is_active=True)
        db.session.add(adm)
        db.session.commit()
        with app.test_request_context(method='POST'):
            g.user = adm
            certificate_revoke(eid)
        rows = {r['id']: r for r in certificate_rows()}
        assert rows[eid]['revoked'] is True
        with app.test_request_context(method='POST'):
            g.user = adm
            certificate_reinstate(eid)
        en = db.session.get(Enrollment, eid)
        assert en.revoked_at is None and en.is_completed
    body = client.post('/verify-certificate', data={'_csrf_token': _csrf(client), 'code': code}).get_data(as_text=True)
    assert 'تایید شد' in body
