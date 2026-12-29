from contextlib import closing
from html import escape
from pathlib import Path
import sqlite3

from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
TEMPLATE_PATH = BASE_DIR / "templates" / "index.html"
STATIC_DIR = BASE_DIR / "static"

app = FastAPI()
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

database = BASE_DIR / "student.db"
TEACHER_WINGS = ("Primary", "Junior", "Senior")
STAFF_DEPARTMENTS = (
    "Admin",
    "Accounts",
    "Library",
    "Transport",
    "Maintenance",
    "Other",
)
VALID_CLASSES = {str(number) for number in range(1, 13)}
VALID_TABS = ("student", "teacher", "staff")


def initialize_database():
    with closing(sqlite3.connect(database)) as db:
        with db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS students (
                    ID INTEGER PRIMARY KEY AUTOINCREMENT,
                    Name TEXT,
                    Class TEXT,
                    Parent_Contact TEXT,
                    Section TEXT,
                    Roll_No TEXT,
                    Teacher_Name TEXT
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS teachers (
                    ID INTEGER PRIMARY KEY AUTOINCREMENT,
                    Name TEXT,
                    Wing TEXT,
                    Subject TEXT,
                    Phone_Number TEXT
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS staff (
                    ID INTEGER PRIMARY KEY AUTOINCREMENT,
                    Name TEXT,
                    Role TEXT,
                    Department TEXT,
                    Phone_Number TEXT
                )
            """)
            student_columns = {
                row[1] for row in db.execute("PRAGMA table_info(students)")
            }
            if "Academic_Year" in student_columns:
                db.execute(
                    "DROP INDEX IF EXISTS uq_students_year_class_section_roll"
                )
                db.execute("ALTER TABLE students DROP COLUMN Academic_Year")
            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS uq_students_class_section_roll
                ON students (
                    CAST(Class AS INTEGER),
                    UPPER(Section),
                    Roll_No
                )
            """)


initialize_database()


def is_valid_name(value: str) -> bool:
    words = value.split()
    return bool(words) and all(word.isalpha() for word in words)


def is_valid_phone(value: str) -> bool:
    return len(value) == 10 and value.isascii() and value.isdigit()


def is_valid_class(value: str) -> bool:
    if not value.isascii() or not value.isdigit():
        return False

    normalized = value.lstrip("0") or "0"
    return normalized in VALID_CLASSES


def is_valid_section(value: str) -> bool:
    return len(value) == 1 and value.isascii() and value.isalpha()


def is_valid_roll(value: str) -> bool:
    return value.isascii() and value.isdigit()


def is_valid_wing(value: str) -> bool:
    return value in TEACHER_WINGS


def is_valid_department(value: str) -> bool:
    return value in STAFF_DEPARTMENTS


SECTION_META = {
    "student": {
        "label": "Student",
        "heading": "Student Registration",
        "subtitle": "Enter the student's class details, roll number, and parent contact information.",
    },
    "teacher": {
        "label": "Teacher",
        "heading": "Teacher Registration",
        "subtitle": "Enter the teacher's wing assignment, subject, and contact number.",
    },
    "staff": {
        "label": "Staff",
        "heading": "Staff Registration",
        "subtitle": "Enter the staff member's role, department, and contact number.",
    },
}


def e(value: object) -> str:
    return escape(str(value), quote=True)


def render_field_error(field_errors: dict[str, str], name: str) -> str:
    msg = field_errors.get(name)
    return f'<span class="field-error">{e(msg)}</span>' if msg else ""


def field_cls(field_errors: dict[str, str], name: str) -> str:
    return "field has-error" if name in field_errors else "field"


def build_select_options(
    options: list[tuple[str, str]],
    selected: str,
    placeholder: str,
) -> str:
    items = [f'<option value="">{e(placeholder)}</option>']
    for value, label in options:
        is_sel = " selected" if selected == value else ""
        items.append(f'<option value="{e(value)}"{is_sel}>{e(label)}</option>')
    return "".join(items)


def build_student_form(values: dict[str, str], errors: dict[str, str]) -> str:
    raw_class = values.get("student_class", "")
    selected_class = raw_class.lstrip("0") or "" if raw_class.isdigit() else raw_class
    class_options = build_select_options(
        [(str(n), f"Class {n}") for n in range(1, 13)],
        selected_class,
        "Select class",
    )
    return f"""
        <form action="/students" method="post" class="form-grid" novalidate>
            <div class="{field_cls(errors, 'student_name')}">
                <label for="student_name">Student name <span class="req">*</span></label>
                <input id="student_name" name="student_name" type="text"
                    value="{e(values.get('student_name', ''))}"
                    placeholder="Full name" autocomplete="name" required>
                {render_field_error(errors, 'student_name') or '<span class="hint">Letters and spaces only</span>'}
            </div>

            <div class="{field_cls(errors, 'student_class')}">
                <label for="student_class">Class <span class="req">*</span></label>
                <select id="student_class" name="student_class" required>
                    {class_options}
                </select>
                {render_field_error(errors, 'student_class') or '<span class="hint">Grades 1 to 12</span>'}
            </div>

            <div class="{field_cls(errors, 'section')}">
                <label for="section">Section <span class="req">*</span></label>
                <input id="section" name="section" type="text" class="uppercase"
                    maxlength="1" data-uppercase="true"
                    value="{e(values.get('section', ''))}"
                    placeholder="A" required>
                {render_field_error(errors, 'section') or '<span class="hint">Single letter (A–Z)</span>'}
            </div>

            <div class="{field_cls(errors, 'roll_no')}">
                <label for="roll_no">Roll number <span class="req">*</span></label>
                <input id="roll_no" name="roll_no" type="text" inputmode="numeric"
                    data-digits-only="true"
                    value="{e(values.get('roll_no', ''))}"
                    placeholder="Digits only" required>
                {render_field_error(errors, 'roll_no') or '<span class="hint">Unique per class and section</span>'}
            </div>

            <div class="{field_cls(errors, 'parent_contact')}">
                <label for="parent_contact">Parent's phone <span class="req">*</span></label>
                <input id="parent_contact" name="parent_contact" type="tel" inputmode="numeric"
                    maxlength="10" data-digits-only="true"
                    value="{e(values.get('parent_contact', ''))}"
                    placeholder="10-digit number" autocomplete="tel" required>
                {render_field_error(errors, 'parent_contact')}
            </div>

            <div class="{field_cls(errors, 'teacher_name')}">
                <label for="teacher_name">Class teacher <span class="req">*</span></label>
                <input id="teacher_name" name="teacher_name" type="text"
                    value="{e(values.get('teacher_name', ''))}"
                    placeholder="Full name" required>
                {render_field_error(errors, 'teacher_name') or '<span class="hint">Letters and spaces only</span>'}
            </div>

            <div class="form-note">Fields marked with <span class="req">*</span> are required.</div>

            <div class="form-actions">
                <button type="reset" class="btn btn-secondary">Reset</button>
                <button type="submit" class="btn btn-primary">Save student</button>
            </div>
        </form>
    """


def build_teacher_form(values: dict[str, str], errors: dict[str, str]) -> str:
    wing_options = build_select_options(
        [(wing, wing) for wing in TEACHER_WINGS],
        values.get("wing", ""),
        "Select wing",
    )
    return f"""
        <form action="/teachers" method="post" class="form-grid" novalidate>
            <div class="{field_cls(errors, 'teacher_name')}">
                <label for="teacher_name">Teacher name <span class="req">*</span></label>
                <input id="teacher_name" name="teacher_name" type="text"
                    value="{e(values.get('teacher_name', ''))}"
                    placeholder="Full name" autocomplete="name" required>
                {render_field_error(errors, 'teacher_name') or '<span class="hint">Letters and spaces only</span>'}
            </div>

            <div class="{field_cls(errors, 'wing')}">
                <label for="wing">Wing <span class="req">*</span></label>
                <select id="wing" name="wing" required>
                    {wing_options}
                </select>
                {render_field_error(errors, 'wing') or '<span class="hint">Primary, Junior, or Senior</span>'}
            </div>

            <div class="{field_cls(errors, 'subject')}">
                <label for="subject">Subject <span class="req">*</span></label>
                <input id="subject" name="subject" type="text"
                    value="{e(values.get('subject', ''))}"
                    placeholder="e.g. Mathematics" required>
                {render_field_error(errors, 'subject')}
            </div>

            <div class="{field_cls(errors, 'teacher_phone')}">
                <label for="teacher_phone">Phone number <span class="req">*</span></label>
                <input id="teacher_phone" name="teacher_phone" type="tel" inputmode="numeric"
                    maxlength="10" data-digits-only="true"
                    value="{e(values.get('teacher_phone', ''))}"
                    placeholder="10-digit number" autocomplete="tel" required>
                {render_field_error(errors, 'teacher_phone')}
            </div>

            <div class="form-note">Fields marked with <span class="req">*</span> are required.</div>

            <div class="form-actions">
                <button type="reset" class="btn btn-secondary">Reset</button>
                <button type="submit" class="btn btn-primary">Save teacher</button>
            </div>
        </form>
    """


def build_staff_form(values: dict[str, str], errors: dict[str, str]) -> str:
    dept_options = build_select_options(
        [(dept, dept) for dept in STAFF_DEPARTMENTS],
        values.get("department", ""),
        "Select department",
    )
    return f"""
        <form action="/staff" method="post" class="form-grid" novalidate>
            <div class="{field_cls(errors, 'staff_name')}">
                <label for="staff_name">Staff name <span class="req">*</span></label>
                <input id="staff_name" name="staff_name" type="text"
                    value="{e(values.get('staff_name', ''))}"
                    placeholder="Full name" autocomplete="name" required>
                {render_field_error(errors, 'staff_name') or '<span class="hint">Letters and spaces only</span>'}
            </div>

            <div class="{field_cls(errors, 'role')}">
                <label for="role">Role <span class="req">*</span></label>
                <input id="role" name="role" type="text"
                    value="{e(values.get('role', ''))}"
                    placeholder="e.g. Librarian" required>
                {render_field_error(errors, 'role')}
            </div>

            <div class="{field_cls(errors, 'department')}">
                <label for="department">Department <span class="req">*</span></label>
                <select id="department" name="department" required>
                    {dept_options}
                </select>
                {render_field_error(errors, 'department')}
            </div>

            <div class="{field_cls(errors, 'staff_phone')}">
                <label for="staff_phone">Phone number <span class="req">*</span></label>
                <input id="staff_phone" name="staff_phone" type="tel" inputmode="numeric"
                    maxlength="10" data-digits-only="true"
                    value="{e(values.get('staff_phone', ''))}"
                    placeholder="10-digit number" autocomplete="tel" required>
                {render_field_error(errors, 'staff_phone')}
            </div>

            <div class="form-note">Fields marked with <span class="req">*</span> are required.</div>

            <div class="form-actions">
                <button type="reset" class="btn btn-secondary">Reset</button>
                <button type="submit" class="btn btn-primary">Save staff</button>
            </div>
        </form>
    """


FORM_BUILDERS = {
    "student": build_student_form,
    "teacher": build_teacher_form,
    "staff": build_staff_form,
}


def render_page(
    message: str = "",
    record_type: str = "student",
    *,
    message_type: str = "info",
    form_values: dict[str, str] | None = None,
    field_errors: dict[str, str] | None = None,
) -> HTMLResponse:
    active = record_type if record_type in VALID_TABS else "student"
    meta = SECTION_META[active]

    tabs_html = "".join(
        f'<a href="/?record_type={tab}" '
        f'class="tab-link{" is-active" if tab == active else ""}" '
        f'aria-current="{"page" if tab == active else "false"}">'
        f'{e(SECTION_META[tab]["label"])}</a>'
        for tab in VALID_TABS
    )

    alert_html = ""
    if message:
        cls = "alert-success" if message_type == "success" else "alert-error"
        alert_html = (
            f'<div class="alert {cls}" role="status">'
            f"<span>{e(message)}</span>"
            '<button type="button" class="alert-close" aria-label="Dismiss">&times;</button>'
            "</div>"
        )

    form_html = FORM_BUILDERS[active](form_values or {}, field_errors or {})

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    replacements = {
        "{{PAGE_TITLE}}": e(meta["heading"]),
        "{{TABS_HTML}}": tabs_html,
        "{{ALERT_HTML}}": alert_html,
        "{{HEADING}}": e(meta["heading"]),
        "{{SUBTITLE}}": e(meta["subtitle"]),
        "{{FORM_HTML}}": form_html,
    }
    html = template
    for key, val in replacements.items():
        html = html.replace(key, val)

    return HTMLResponse(html)


def save_record(query: str, values: tuple[str, ...]) -> None:
    with closing(sqlite3.connect(database)) as db:
        with db:
            db.execute(query, values)


def student_roll_exists(
    class_value: str,
    section: str,
    roll_number: str,
) -> bool:
    with closing(sqlite3.connect(database)) as db:
        result = db.execute(
            """
            SELECT 1
            FROM students
            WHERE CAST(Class AS INTEGER) = CAST(? AS INTEGER)
                AND UPPER(Section) = ?
                AND Roll_No = ?
            LIMIT 1
            """,
            (class_value, section.upper(), roll_number),
        ).fetchone()
    return result is not None


@app.get("/", response_class=HTMLResponse)
def home(record_type: str = "student") -> HTMLResponse:
    return render_page(record_type=record_type)


@app.post("/students", response_class=HTMLResponse)
def add_student(
    student_name: str = Form(""),
    student_class: str = Form(""),
    parent_contact: str = Form(""),
    section: str = Form(""),
    roll_no: str = Form(""),
    teacher_name: str = Form(""),
):
    form_values = {
        "student_name": student_name.strip(),
        "student_class": student_class.strip(),
        "parent_contact": parent_contact.strip(),
        "section": section.strip().upper(),
        "roll_no": roll_no.strip(),
        "teacher_name": teacher_name.strip(),
    }
    errors: dict[str, str] = {}

    if not form_values["student_name"]:
        errors["student_name"] = "Student name is required."
    elif not is_valid_name(form_values["student_name"]):
        errors["student_name"] = "Use letters and spaces only."

    if not form_values["student_class"]:
        errors["student_class"] = "Select a class."
    elif not is_valid_class(form_values["student_class"]):
        errors["student_class"] = "Must be between 1 and 12."

    if not form_values["section"]:
        errors["section"] = "Section is required."
    elif not is_valid_section(form_values["section"]):
        errors["section"] = "Use a single letter (A–Z)."

    if not form_values["roll_no"]:
        errors["roll_no"] = "Roll number is required."
    elif not is_valid_roll(form_values["roll_no"]):
        errors["roll_no"] = "Use digits only."

    if not form_values["parent_contact"]:
        errors["parent_contact"] = "Parent's phone is required."
    elif not is_valid_phone(form_values["parent_contact"]):
        errors["parent_contact"] = "Enter exactly 10 digits."

    if not form_values["teacher_name"]:
        errors["teacher_name"] = "Class teacher is required."
    elif not is_valid_name(form_values["teacher_name"]):
        errors["teacher_name"] = "Use letters and spaces only."

    if errors:
        return render_page(
            "Please review the highlighted fields before saving.",
            "student",
            message_type="error",
            form_values=form_values,
            field_errors=errors,
        )

    if student_roll_exists(
        form_values["student_class"],
        form_values["section"],
        form_values["roll_no"],
    ):
        return render_page(
            "This roll number is already assigned in this class and section.",
            "student",
            message_type="error",
            form_values=form_values,
            field_errors={"roll_no": "Already assigned in this class and section."},
        )

    normalized_class = form_values["student_class"].lstrip("0") or "0"
    values = (
        form_values["student_name"],
        normalized_class,
        form_values["parent_contact"],
        form_values["section"].upper(),
        form_values["roll_no"],
        form_values["teacher_name"],
    )

    try:
        save_record("""
            INSERT INTO students
                (
                    Name, Class, Parent_Contact, Section, Roll_No, Teacher_Name
                )
            VALUES (?, ?, ?, ?, ?, ?)
        """, values)
    except sqlite3.IntegrityError:
        if not student_roll_exists(
            normalized_class, form_values["section"], form_values["roll_no"]
        ):
            raise
        return render_page(
            "This roll number is already assigned in this class and section.",
            "student",
            message_type="error",
            form_values=form_values,
            field_errors={"roll_no": "Already assigned in this class and section."},
        )

    return render_page(
        "Student record saved.",
        "student",
        message_type="success",
    )


@app.post("/teachers", response_class=HTMLResponse)
def add_teacher(
    teacher_name: str = Form(""),
    wing: str = Form(""),
    subject: str = Form(""),
    teacher_phone: str = Form(""),
):
    form_values = {
        "teacher_name": teacher_name.strip(),
        "wing": wing.strip(),
        "subject": subject.strip(),
        "teacher_phone": teacher_phone.strip(),
    }
    errors: dict[str, str] = {}

    if not form_values["teacher_name"]:
        errors["teacher_name"] = "Teacher name is required."
    elif not is_valid_name(form_values["teacher_name"]):
        errors["teacher_name"] = "Use letters and spaces only."

    if not form_values["wing"]:
        errors["wing"] = "Select a wing."
    elif not is_valid_wing(form_values["wing"]):
        errors["wing"] = "Must be Primary, Junior, or Senior."

    if not form_values["subject"]:
        errors["subject"] = "Subject is required."

    if not form_values["teacher_phone"]:
        errors["teacher_phone"] = "Phone number is required."
    elif not is_valid_phone(form_values["teacher_phone"]):
        errors["teacher_phone"] = "Enter exactly 10 digits."

    if errors:
        return render_page(
            "Please review the highlighted fields before saving.",
            "teacher",
            message_type="error",
            form_values=form_values,
            field_errors=errors,
        )

    save_record("""
        INSERT INTO teachers (Name, Wing, Subject, Phone_Number)
        VALUES (?, ?, ?, ?)
    """, (
        form_values["teacher_name"],
        form_values["wing"],
        form_values["subject"],
        form_values["teacher_phone"],
    ))

    return render_page(
        "Teacher record saved.",
        "teacher",
        message_type="success",
    )


@app.post("/staff", response_class=HTMLResponse)
def add_staff(
    staff_name: str = Form(""),
    role: str = Form(""),
    department: str = Form(""),
    staff_phone: str = Form(""),
):
    form_values = {
        "staff_name": staff_name.strip(),
        "role": role.strip(),
        "department": department.strip(),
        "staff_phone": staff_phone.strip(),
    }
    errors: dict[str, str] = {}

    if not form_values["staff_name"]:
        errors["staff_name"] = "Staff name is required."
    elif not is_valid_name(form_values["staff_name"]):
        errors["staff_name"] = "Use letters and spaces only."

    if not form_values["role"]:
        errors["role"] = "Role is required."

    if not form_values["department"]:
        errors["department"] = "Select a department."
    elif not is_valid_department(form_values["department"]):
        errors["department"] = "Select a valid department."

    if not form_values["staff_phone"]:
        errors["staff_phone"] = "Phone number is required."
    elif not is_valid_phone(form_values["staff_phone"]):
        errors["staff_phone"] = "Enter exactly 10 digits."

    if errors:
        return render_page(
            "Please review the highlighted fields before saving.",
            "staff",
            message_type="error",
            form_values=form_values,
            field_errors=errors,
        )

    save_record("""
        INSERT INTO staff (Name, Role, Department, Phone_Number)
        VALUES (?, ?, ?, ?)
    """, (
        form_values["staff_name"],
        form_values["role"],
        form_values["department"],
        form_values["staff_phone"],
    ))

    return render_page(
        "Staff record saved.",
        "staff",
        message_type="success",
    )
