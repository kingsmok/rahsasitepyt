# -*- coding: utf-8 -*-
"""دور زدن کنترل دسترسی درس از مسیر فایل ایستا.

مسیر استریم درس (/stream/lesson/<id>) پایان دسترسی، انتشار تدریجی و قفل
اقساطی را بررسی می‌کند. فایل‌های پوشهٔ lessons از /uploads/lessons/<file> هم
سرو می‌شوند؛ این تست بررسی می‌کند که آن مسیر همان قیدها را رعایت کند."""
from datetime import timedelta

import pytest

from models import Course, Enrollment, Lesson, Section, User, db, utcnow
from conftest import login


FILE = 'bypass-probe.mp4'


@pytest.fixture()
def course_setup(app, tmp_path, monkeypatch):
    import uploads_helper
    def _dir(folder):
        d = tmp_path / folder
        d.mkdir(parents=True, exist_ok=True)
        return str(d)
    monkeypatch.setattr(uploads_helper, 'uploads_dir', _dir)
    _dir('lessons')
    (tmp_path / 'lessons' / FILE).write_bytes(b'probe-content')
    with app.app_context():
        teacher = User(name='مدرس دسترسی', email='t-bypass@test.ir', phone='09121119901',
                       role='teacher', is_active=True)
        teacher.set_password('teacher123')
        student = User(name='دانشجوی دسترسی', email='s-bypass@test.ir', phone='09121119902',
                       role='student', is_active=True)
        student.set_password('student123')
        db.session.add_all([teacher, student])
        db.session.flush()
        course = Course(title='دوره دسترسی', slug='bypass-course', price=0, teacher_id=teacher.id,
                        status='published', access_days=1)
        db.session.add(course)
        db.session.flush()
        sec = Section(course_id=course.id, title='بخش', sort=1)
        db.session.add(sec)
        db.session.flush()
        lesson = Lesson(section_id=sec.id, title='درس', video_type='none', file_url='/uploads/lessons/' + FILE,
                        file_name=FILE, release_days=0, is_free=False, sort=1)
        db.session.add(lesson)
        db.session.flush()
        enr = Enrollment(user_id=student.id, course_id=course.id, progress='[]')
        db.session.add(enr)
        db.session.commit()
        return {'course_id': course.id, 'lesson_id': lesson.id, 'enr_id': enr.id}


def test_expired_enrollment_cannot_download_lesson_file_directly(app, client, course_setup):
    """دسترسی منقضی‌شده: مسیر استریم 403 می‌دهد؛ مسیر فایل ایستا نباید 200 بدهد."""
    with app.app_context():
        en = db.session.get(Enrollment, course_setup['enr_id'])
        en.created_at = utcnow() - timedelta(days=30)  # access_days=1 → منقضی
        db.session.commit()
    login(client, 's-bypass@test.ir', 'student123')
    stream = client.get(f"/stream/lesson/{course_setup['lesson_id']}")
    assert stream.status_code == 403, 'کنترل مرجع: استریم باید منقضی‌شده را ببندد'
    direct = client.get('/uploads/lessons/' + FILE)
    assert direct.status_code in (403, 404), f'دور زدن دسترسی: مسیر مستقیم {direct.status_code} داد'


def test_locked_release_day_cannot_download_lesson_file_directly(app, client, course_setup):
    """انتشار تدریجی: هنوز باز نشده → مسیر مستقیم نباید فایل بدهد."""
    with app.app_context():
        l = db.session.get(Lesson, course_setup['lesson_id'])
        l.release_days = 30
        db.session.commit()
    login(client, 's-bypass@test.ir', 'student123')
    stream = client.get(f"/stream/lesson/{course_setup['lesson_id']}")
    assert stream.status_code == 403, 'کنترل مرجع: استریم باید درس قفل را ببندد'
    direct = client.get('/uploads/lessons/' + FILE)
    assert direct.status_code in (403, 404), f'دور زدن انتشار تدریجی: مسیر مستقیم {direct.status_code} داد'


def test_active_enrollment_can_download_lesson_file(app, client, course_setup):
    """کنترل مثبت: دانشجوی فعال باید به فایل درس دسترسی داشته باشد."""
    login(client, 's-bypass@test.ir', 'student123')
    direct = client.get('/uploads/lessons/' + FILE)
    assert direct.status_code == 200


def test_other_users_order_and_invoice_are_not_visible(app, client, course_setup):
    """سفارش و فاکتور کاربر دیگر نباید برای دانشجوی دیگر باز شود (IDOR)."""
    from models import Order
    import uuid
    with app.app_context():
        owner = User(name='صاحب سفارش', email='owner-idor@test.ir', phone='09121119903',
                     role='student', is_active=True)
        owner.set_password('owner123')
        db.session.add(owner)
        db.session.flush()
        o = Order(code='AC-IDOR-' + uuid.uuid4().hex[:6].upper(), user_id=owner.id, total=100000,
                  final_total=100000, status='paid', gateway='sandbox')
        db.session.add(o)
        db.session.commit()
        code = o.code
    login(client, 's-bypass@test.ir', 'student123')
    inv = client.get(f'/invoice/{code}')
    pay = client.get(f'/pay/{code}')
    assert inv.status_code in (302, 403, 404), f'فاکتور دیگری باز شد: {inv.status_code}'
    assert pay.status_code in (302, 403, 404), f'صفحه پرداخت دیگری باز شد: {pay.status_code}'
