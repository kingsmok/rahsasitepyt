# -*- coding: utf-8 -*-
"""مسیر تکلیف: ارسال دانشجو → نمره‌دهی مدرس → اعلان. نمره باید در بازهٔ max_score بماند
و ارسال مجدد پس از نمره نباید نمرهٔ قبلی را با وضعیت «ارسال‌شده» همراه کند."""
import uuid

from models import Assignment, AssignmentSubmission, Course, Enrollment, User, db
from conftest import login
from test_payment_journeys import _csrf


def _setup(app):
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        teacher = User(name='مدرس تکلیف', email=f't-{tag}@test.ir', phone='0912' + tag[:1] + '100001',
                       role='teacher', is_active=True)
        teacher.set_password('teacher123')
        student = User(name='دانشجوی تکلیف', email=f's-{tag}@test.ir', phone='0912' + tag[:1] + '100002',
                       role='student', is_active=True)
        student.set_password('student123')
        db.session.add_all([teacher, student])
        db.session.flush()
        course = Course(title='دوره تکلیف', slug='asg-' + tag, price=0, teacher_id=teacher.id, status='published')
        db.session.add(course)
        db.session.flush()
        db.session.add(Enrollment(user_id=student.id, course_id=course.id, progress='[]'))
        asg = Assignment(course_id=course.id, title='تمرین ۱', max_score=20, is_published=True)
        db.session.add(asg)
        db.session.commit()
        return {'t': teacher.email, 's': student.email, 'aid': asg.id}


def _submit(client, aid, text='پاسخ من'):
    return client.post(f'/assignment/{aid}', data={'_csrf_token': _csrf(client, f'/assignment/{aid}'),
                                                   'text': text}, follow_redirects=False)


def test_grade_is_clamped_to_max_score(app, client):
    ids = _setup(app)
    login(client, ids['s'], 'student123')
    assert _submit(client, ids['aid']).status_code == 302
    with app.app_context():
        sid = AssignmentSubmission.query.filter_by(assignment_id=ids['aid']).first().id
    client.get('/auth/logout')
    login(client, ids['t'], 'teacher123')
    client.post(f'/teacher-panel/assignments/{sid}/grade', data={'_csrf_token': _csrf(client, '/teacher-panel/assignments'),
                                                           'score': '9999', 'feedback': 'x'})
    with app.app_context():
        score = db.session.get(AssignmentSubmission, sid).score
    assert score is None or 0 <= score <= 20, f'نمره خارج از بازه ذخیره شد: {score}'


def test_negative_grade_rejected(app, client):
    ids = _setup(app)
    login(client, ids['s'], 'student123')
    _submit(client, ids['aid'])
    with app.app_context():
        sid = AssignmentSubmission.query.filter_by(assignment_id=ids['aid']).first().id
    client.get('/auth/logout')
    login(client, ids['t'], 'teacher123')
    client.post(f'/teacher-panel/assignments/{sid}/grade', data={'_csrf_token': _csrf(client, '/teacher-panel/assignments'),
                                                           'score': '-50', 'feedback': ''})
    with app.app_context():
        score = db.session.get(AssignmentSubmission, sid).score
    assert score is None or score >= 0, f'نمره منفی ذخیره شد: {score}'


def test_resubmission_after_grade_does_not_keep_stale_grade(app, client):
    """بعد از ارسال مجدد، اگر وضعیت «ارسال‌شده» است نباید نمرهٔ قبلی همراهش باشد."""
    ids = _setup(app)
    login(client, ids['s'], 'student123')
    _submit(client, ids['aid'])
    with app.app_context():
        sub = AssignmentSubmission.query.filter_by(assignment_id=ids['aid']).first()
        sub.score = 15
        sub.status = 'graded'
        db.session.commit()
        sid = sub.id
    _submit(client, ids['aid'], text='پاسخ اصلاح‌شده')
    with app.app_context():
        sub = db.session.get(AssignmentSubmission, sid)
        assert not (sub.status == 'submitted' and sub.score == 15), \
            'ارسال مجدد وضعیت را «ارسال‌شده» کرد ولی نمرهٔ قبلی را نگه داشت'


def test_valid_grade_is_saved(app, client):
    ids = _setup(app)
    login(client, ids['s'], 'student123')
    _submit(client, ids['aid'])
    with app.app_context():
        sid = AssignmentSubmission.query.filter_by(assignment_id=ids['aid']).first().id
    client.get('/auth/logout')
    login(client, ids['t'], 'teacher123')
    client.post(f'/teacher-panel/assignments/{sid}/grade', data={'_csrf_token': _csrf(client, '/teacher-panel/assignments'),
                                                                 'score': '15', 'feedback': 'خوب'})
    with app.app_context():
        sub = db.session.get(AssignmentSubmission, sid)
        assert sub.score == 15 and sub.status == 'graded'
