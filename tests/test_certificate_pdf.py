# -*- coding: utf-8 -*-
"""گواهی PDF و QR استعلام: دانلود، شرایط صدور، ابطال، و وضعیت زنده پشت QR."""
import re
import uuid

import pytest

from models import Course, Enrollment, User, db, utcnow
from conftest import login


def _seed(app, completed=True):
    tag = uuid.uuid4().hex[:8]
    with app.app_context():
        teacher = User(name='مدرس گواهی', email=f't-{tag}@test.ir', phone='0913' + tag[:7],
                       role='teacher', is_active=True)
        teacher.set_password('teacher123')
        student = User(name='دانشجوی گواهی ✔', email=f's-{tag}@test.ir', phone='0912' + tag[:7],
                       role='student', is_active=True)
        student.set_password('student123')
        db.session.add_all([teacher, student])
        db.session.flush()
        course = Course(title='دوره آزمون گواهی PDF', slug='pdf-' + tag, price=0,
                        teacher_id=teacher.id, status='published')
        db.session.add(course)
        db.session.flush()
        en = Enrollment(user_id=student.id, course_id=course.id, progress='[]',
                        completed_at=utcnow() if completed else None)
        db.session.add(en)
        db.session.commit()
        return {'email': student.email, 'cid': course.id, 'eid': en.id, 'slug': course.slug}


def _code(app, ids):
    from models import certificate_code
    with app.app_context():
        en = db.session.get(Enrollment, ids['eid'])
        return certificate_code(ids['slug'], ids['email'], en.id)


def test_completed_student_downloads_pdf_with_attachment(app, client):
    ids = _seed(app)
    login(client, ids['email'], 'student123')
    r = client.get(f"/certificate/{ids['cid']}/pdf")
    assert r.status_code == 200
    assert r.mimetype == 'application/pdf'
    assert r.data.startswith(b'%PDF'), 'خروجی PDF معتبر نیست'
    assert 'attachment' in r.headers['Content-Disposition']
    assert _code(app, ids) in r.headers['Content-Disposition']
    assert 'no-store' in r.headers['Cache-Control']


def test_incomplete_enrollment_cannot_download_pdf(app, client):
    ids = _seed(app, completed=False)
    login(client, ids['email'], 'student123')
    r = client.get(f"/certificate/{ids['cid']}/pdf")
    assert r.status_code == 302
    assert not r.data.startswith(b'%PDF')


def test_revoked_certificate_cannot_download_pdf(app, client):
    ids = _seed(app)
    with app.app_context():
        en = db.session.get(Enrollment, ids['eid'])
        en.completed_at = None
        en.revoked_at = utcnow()
        db.session.commit()
    login(client, ids['email'], 'student123')
    r = client.get(f"/certificate/{ids['cid']}/pdf")
    assert r.status_code == 403
    assert not r.data.startswith(b'%PDF')


def test_html_page_offers_pdf_and_embeds_qr(app, client):
    ids = _seed(app)
    login(client, ids['email'], 'student123')
    html = client.get(f"/certificate/{ids['cid']}").get_data(as_text=True)
    assert f"/certificate/{ids['cid']}/pdf" in html
    assert 'data:image/svg+xml;base64,' in html


def test_qr_link_shows_live_status_before_and_after_revocation(app, client):
    """QR به استعلام زنده اشاره می‌کند: قبل از ابطال «تایید شد»، بعد از ابطال «باطل شده»."""
    ids = _seed(app)
    code = _code(app, ids)
    qr_target = f'/verify-certificate?code={code}'
    ok = client.get(qr_target).get_data(as_text=True)
    assert 'تایید شد' in ok
    with app.app_context():
        en = db.session.get(Enrollment, ids['eid'])
        en.completed_at = None
        en.revoked_at = utcnow()
        db.session.commit()
    revoked = client.get(qr_target).get_data(as_text=True)
    assert 'باطل شده' in revoked and 'تایید شد' not in revoked


def test_verify_page_get_with_unknown_code_is_not_found(client):
    body = client.get('/verify-certificate?code=CRT-DOESNOTEXIST').get_data(as_text=True)
    assert 'یافت نشد' in body


def test_verify_url_format_and_trailing_slash():
    from certificate_pdf import certificate_verify_url
    assert certificate_verify_url('https://x.ir/', 'CRT-AB') == 'https://x.ir/verify-certificate?code=CRT-AB'
    assert certificate_verify_url('https://x.ir', 'CRT-AB') == 'https://x.ir/verify-certificate?code=CRT-AB'


def test_pdf_builder_produces_valid_document_with_long_persian_title():
    from certificate_pdf import build_certificate_pdf
    data = build_certificate_pdf(
        holder_name='علی ' * 12, course_title='دوره بسیار طولانی ' * 8, teacher_name='مدرس',
        issued_label='۱ فروردین ۱۴۰۵', code='CRT-TEST123', verify_url='https://x.ir/verify-certificate?code=CRT-TEST123',
        site_name='آکادمی', certificate_text='متن تستی', sign_text='مدیر')
    assert data.startswith(b'%PDF') and data.rstrip().endswith(b'%%EOF')
    assert len(data) > 2000


def test_revoked_verification_does_not_leak_holder_or_course(app, client):
    """گواهی باطل‌شده فقط وضعیت را نشان می‌دهد؛ نام دارنده و دوره نباید برای ناشناس فاش شوند."""
    ids = _seed(app)
    code = _code(app, ids)
    with app.app_context():
        en = db.session.get(Enrollment, ids['eid'])
        en.completed_at = None
        en.revoked_at = utcnow()
        holder = db.session.get(User, en.user_id).name
        course_title = db.session.get(Course, ids['cid']).title
        db.session.commit()
    body = client.get(f'/verify-certificate?code={code}').get_data(as_text=True)
    assert 'باطل شده' in body
    assert holder not in body, 'نام دارنده گواهی باطل‌شده در صفحهٔ عمومی فاش شده است'
    assert course_title not in body, 'عنوان دوره گواهی باطل‌شده در صفحهٔ عمومی فاش شده است'
