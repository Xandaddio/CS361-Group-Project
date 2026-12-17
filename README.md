# Office Hours Scheduling

A Django web app for managing courses, office-hour sections, and staff
accounts for a university course-planning workflow.

## Setup and startup

Use Python 3.12 or newer. From the repository root:

```sh
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
cd Project
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/login/` and sign in with an administrator account.
Choose **Manage courses** on the admin dashboard to open the course list.

Run `python manage.py migrate` any time you pull new changes to upgrade an
existing database.

## Accounts and roles

Course management uses the role on the existing `accounts.User` record. An
active account with the `admin` role can manage courses. An active superuser
can also access course pages when signed in. Courses require an active lecturer.
Sections can be assigned to an active lecturer or TA. Create these accounts
before making the assignments.

For a local administrator, use the same email address for **Username** and
**Email address** in `createsuperuser`. Give that account the `admin` role for
the project's login flow, replacing the example email:

```sh
python manage.py shell -c "from accounts.models import User; User.objects.filter(username='admin@example.test').update(role=User.Role.ADMIN)"
```

For local staff fixtures, create one lecturer and two TAs.
For example, from `python manage.py shell`:

```python
from accounts.models import User

for address, role in (
    ("lecturer@example.test", User.Role.LECTURER),
    ("ta1@example.test", User.Role.TA),
    ("ta2@example.test", User.Role.TA),
):
    User.objects.get_or_create(username=address, defaults={"email": address, "role": role})
```

## Course workflows

- `/courses/`: list and search by subject code, number, or name.
- `/courses/create/`: enter subject code (e.g. COMPSCI), course name, course
  number (e.g. 361), and a lecturer. The subject code and number together identify
  the course. You can create sections here or later from the course page.
- Sections belong to one course and have a unique number within it, a type
  (Lecture, Lab, or Discussion), a start and end time, and one assigned staff
  account. The end must be after the start.
- `/courses/<id>/`: review the lecturer and sections. Choose **Add section** to
  open the section form. Existing staff availability, when present, also appears here.
- `/courses/<id>/delete/`: enter the explicit confirmation to delete the
  course, its sections, and related scheduling records. User accounts remain.

Run `python manage.py migrate` to upgrade an existing database. The migration
keeps legacy course identifiers and availability records intact. Existing
course identifiers that were entered in a single field keep that format.

Course creation and deletion are transactional. Validation and database errors
preserve submitted form values and roll back partial changes. The original
Sprint 1 design and acceptance notes are in
[design/course-management](design/course-management).

## Verify

From `Project/`:

```sh
python manage.py check
python manage.py makemigrations ProjectApp --check --dry-run
python manage.py test ProjectApp.tests.integration ProjectApp.tests.acceptance ProjectApp.tests.unit
python manage.py test accounts.tests
```

The tests cover student login and course visibility, course and section
creation, input validation, staff roles, permissions, CSRF, cancellation,
transaction rollback, and cascading deletion.

---

**Optional helper:** `start.py` (repository root) applies migrations, then asks
whether you want to create a new admin account — an account that is both a
Django superuser and has the project's `admin` role. It validates the password
using the project's configured password validators. It can also run the full
Django test suite before starting the development server; if tests fail, the
server will not start. It is not the main way to start the project; the manual
steps above are. To use it, activate the virtual environment and run
`python start.py` from the repository root.
