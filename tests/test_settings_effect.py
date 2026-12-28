# -*- coding: utf-8 -*-
"""تنظیمات باید روی رفتار واقعی اثر بگذارند، نه فقط در فرم ذخیره شوند."""
import re

from models import Enrollment, Setting, db, User
from test_purchase_e2e import _csrf, _make_course  # noqa: F401  (helpers)
from conftest import login
from models import utcnow


def _set(app, key, value):
    with app.app_context():
        s = db.session.get(Setting, key)
        if s:
            s.value = value
        else:
            db.session.add(Setting(key=key, value=value))
        db.session.commit()
    app.clear_cache()


def test_certificate_text_setting_appears_on_issued_certificate(app, client):
    """متن گواهی که مدیر ذخیره می‌کند باید در صفحهٔ گواهی صادرشده دیده شود."""
    cid = _make_course(app, slug='cert-text-course')
    with app.app_context():
        u = User(name='دانشجوی متن', email='cert-text@test.ir', phone='09121119911',
                 role='student', is_active=True)
        u.set_password('student123')
        db.session.add(u)
        db.session.flush()
        en = Enrollment(user_id=u.id, course_id=cid, progress='[]', completed_at=utcnow())
        db.session.add(en)
        db.session.commit()
    marker = 'متن-اختصاصی-گواهی-۴۰۵'
    _set(app, 'certificate_text', marker)
    login(client, 'cert-text@test.ir', 'student123')
    r = client.get(f'/certificate/{cid}')
    assert r.status_code == 200
    assert marker in r.get_data(as_text=True), 'تنظیم «متن گواهینامه» روی گواهی صادرشده اثری ندارد'
