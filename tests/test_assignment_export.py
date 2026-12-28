# -*- coding: utf-8 -*-
"""خروجی ZIP پاسخ‌های تکلیف: محتوا، دسترسی مدرس همان دوره، و امنیت نام فایل."""
import io
import os
import uuid
import zipfile

from models import Assignment, AssignmentSubmission, Course, User, db
from conftest import login
from uploads_helper import uploads_dir


def _seed(app):
    tag = uuid.uuid4().hex[:8]
    with app.app_context():
        owner = User(name='مدرس صاحب', email=f'own-{tag}@test.ir', phone='0914' + tag[:7],
                     role='teacher', is_active=True)
        owner.set_password('teacher123')
        other = User(name='مدرس غریب', email=f'oth-{tag}@test.ir', phone='0915' + tag[:7],
                     role='teacher', is_active=True)
        other.set_password('teacher123')
        stud = User(name='دانشجوی تکلیف', email=f'stu-{tag}@test.ir', phone='0916' + tag[:7],
                    role='student', is_active=True)
        stud.set_password('student123')
        db.session.add_all([owner, other, stud])
        db.session.flush()
        course = Course(title='دوره تکلیف', slug='asg-' + tag, price=0,
                        teacher_id=owner.id, status='published')
        db.session.add(course)
        db.session.flush()
        asg = Assignment(course_id=course.id, title='تکلیف یک', max_score=20)
        db.session.add(asg)
        db.session.flush()
        fname = f'test_export_{tag}.txt'
        with open(os.path.join(uploads_dir('submissions'), fname), 'w', encoding='utf-8') as fh:
            fh.write('محتوای فایل')
        sub = AssignmentSubmission(assignment_id=asg.id, user_id=stud.id,
                                   text='پاسخ متنی', file=fname, status='submitted')
        db.session.add(sub)
        db.session.commit()
        return {'owner': owner.email, 'other': other.email, 'aid': asg.id, 'fname': fname}


def _cleanup(ids):
    try:
        os.remove(os.path.join(uploads_dir('submissions'), ids['fname']))
    except OSError:
        pass


def test_owner_downloads_zip_with_text_and_file(app, client):
    ids = _seed(app)
    try:
        login(client, ids['owner'], 'teacher123')
        r = client.get(f"/teacher-panel/assignments/{ids['aid']}/export.zip")
        assert r.status_code == 200
        assert r.mimetype == 'application/zip'
        z = zipfile.ZipFile(io.BytesIO(r.data))
        names = z.namelist()
        assert any(n.endswith('/text.txt') for n in names)
        assert any(n.endswith(ids['fname']) for n in names)
        assert z.read([n for n in names if n.endswith('text.txt')][0]).decode('utf-8') == 'پاسخ متنی'
        assert 'no-store' in r.headers['Cache-Control']
    finally:
        _cleanup(ids)


def test_other_teacher_cannot_export(app, client):
    ids = _seed(app)
    try:
        login(client, ids['other'], 'teacher123')
        r = client.get(f"/teacher-panel/assignments/{ids['aid']}/export.zip")
        assert r.status_code == 403
    finally:
        _cleanup(ids)


def test_student_cannot_export(app, client):
    ids = _seed(app)
    try:
        with app.app_context():
            stud = User.query.filter(User.email.like('stu-%')).order_by(User.id.desc()).first()
            email = stud.email
        login(client, email, 'student123')
        r = client.get(f"/teacher-panel/assignments/{ids['aid']}/export.zip")
        assert r.status_code == 403
    finally:
        _cleanup(ids)


def test_path_traversal_file_name_is_not_read(app, client):
    """اگر نام فایل ذخیره‌شده مسیر بیرونی باشد، فایلی بیرون از پوشه خوانده نمی‌شود."""
    ids = _seed(app)
    try:
        with app.app_context():
            sub = AssignmentSubmission.query.filter_by(assignment_id=ids['aid']).first()
            sub.file = '../../../../etc/passwd'
            db.session.commit()
        login(client, ids['owner'], 'teacher123')
        r = client.get(f"/teacher-panel/assignments/{ids['aid']}/export.zip")
        assert r.status_code == 200
        names = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
        assert not any('passwd' in n for n in names)
    finally:
        _cleanup(ids)


def test_unknown_assignment_is_404(app, client):
    ids = _seed(app)
    try:
        login(client, ids['owner'], 'teacher123')
        assert client.get('/teacher-panel/assignments/999999/export.zip').status_code == 404
    finally:
        _cleanup(ids)


def test_assignments_page_links_to_export(app, client):
    ids = _seed(app)
    try:
        login(client, ids['owner'], 'teacher123')
        body = client.get('/teacher-panel/assignments').get_data(as_text=True)
        assert f"/teacher-panel/assignments/{ids['aid']}/export.zip" in body
    finally:
        _cleanup(ids)
