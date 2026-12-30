from contextlib import closing
import csv
from datetime import date, datetime
from html import escape
import io
from pathlib import Path
import sqlite3

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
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
ATTENDANCE_STATUSES = ("Present", "Absent", "Late")


def connect_db() -> sqlite3.Connection:
    db = sqlite3.connect(database)
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize_database():
    with closing(connect_db()) as db:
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
            db.execute("""
                CREATE TABLE IF NOT EXISTS attendance (
                    ID INTEGER PRIMARY KEY AUTOINCREMENT,
                    Student_ID INTEGER NOT NULL,
                    Attendance_Date TEXT NOT NULL,
                    Status TEXT NOT NULL CHECK(Status IN ('Present', 'Absent', 'Late')),
                    UNIQUE(Student_ID, Attendance_Date),
                    FOREIGN KEY (Student_ID) REFERENCES students(ID) ON DELETE CASCADE
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS audit_logs (
                    ID INTEGER PRIMARY KEY AUTOINCREMENT,
                    Timestamp TEXT NOT NULL,
                    Action TEXT NOT NULL,
                    Record_Type TEXT NOT NULL,
                    Record_ID INTEGER,
                    Summary TEXT NOT NULL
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


def log_audit(
    db: sqlite3.Connection,
    action: str,
    record_type: str,
    record_id: int | None,
    summary: str,
) -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        """
        INSERT INTO audit_logs (Timestamp, Action, Record_Type, Record_ID, Summary)
        VALUES (?, ?, ?, ?, ?)
        """,
        (timestamp, action, record_type, record_id, summary),
    )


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
        "edit_heading": "Edit Student Record",
        "subtitle": "Enter the student's class details, roll number, and parent contact information.",
        "table": "students",
    },
    "teacher": {
        "label": "Teacher",
        "heading": "Teacher Registration",
        "edit_heading": "Edit Teacher Record",
        "subtitle": "Enter the teacher's wing assignment, subject, and contact number.",
        "table": "teachers",
    },
    "staff": {
        "label": "Staff",
        "heading": "Staff Registration",
        "edit_heading": "Edit Staff Record",
        "subtitle": "Enter the staff member's role, department, and contact number.",
        "table": "staff",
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


def build_student_form(
    values: dict[str, str],
    errors: dict[str, str],
    *,
    action: str = "/students",
    submit_label: str = "Save student",
    cancel_url: str | None = None,
) -> str:
    raw_class = values.get("student_class", "")
    selected_class = raw_class.lstrip("0") or "" if raw_class.isdigit() else raw_class
    class_options = build_select_options(
        [(str(n), f"Class {n}") for n in range(1, 13)],
        selected_class,
        "Select class",
    )
    cancel_btn = (
        f'<a href="{e(cancel_url)}" class="btn btn-secondary btn-sm">Cancel</a>'
        if cancel_url
        else '<button type="reset" class="btn btn-secondary">Reset</button>'
    )
    return f"""
        <form action="{e(action)}" method="post" class="form-grid" novalidate>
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
                {cancel_btn}
                <button type="submit" class="btn btn-primary">{e(submit_label)}</button>
            </div>
        </form>
    """


def build_teacher_form(
    values: dict[str, str],
    errors: dict[str, str],
    *,
    action: str = "/teachers",
    submit_label: str = "Save teacher",
    cancel_url: str | None = None,
) -> str:
    wing_options = build_select_options(
        [(wing, wing) for wing in TEACHER_WINGS],
        values.get("wing", ""),
        "Select wing",
    )
    cancel_btn = (
        f'<a href="{e(cancel_url)}" class="btn btn-secondary btn-sm">Cancel</a>'
        if cancel_url
        else '<button type="reset" class="btn btn-secondary">Reset</button>'
    )
    return f"""
        <form action="{e(action)}" method="post" class="form-grid" novalidate>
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
                {cancel_btn}
                <button type="submit" class="btn btn-primary">{e(submit_label)}</button>
            </div>
        </form>
    """


def build_staff_form(
    values: dict[str, str],
    errors: dict[str, str],
    *,
    action: str = "/staff",
    submit_label: str = "Save staff",
    cancel_url: str | None = None,
) -> str:
    dept_options = build_select_options(
        [(dept, dept) for dept in STAFF_DEPARTMENTS],
        values.get("department", ""),
        "Select department",
    )
    cancel_btn = (
        f'<a href="{e(cancel_url)}" class="btn btn-secondary btn-sm">Cancel</a>'
        if cancel_url
        else '<button type="reset" class="btn btn-secondary">Reset</button>'
    )
    return f"""
        <form action="{e(action)}" method="post" class="form-grid" novalidate>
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
                {cancel_btn}
                <button type="submit" class="btn btn-primary">{e(submit_label)}</button>
            </div>
        </form>
    """


FORM_BUILDERS = {
    "student": build_student_form,
    "teacher": build_teacher_form,
    "staff": build_staff_form,
}


def render_shell(
    *,
    page_title: str,
    active_nav: str,
    page_heading: str,
    page_subtitle: str,
    main_html: str,
    tabs_html: str = "",
    message: str = "",
    message_type: str = "info",
    wide: bool = False,
) -> HTMLResponse:
    nav_items = [
        ("register", "/", "Register"),
        ("records", "/records", "Records"),
        ("activity", "/activity", "Activity"),
    ]
    top_nav_html = "".join(
        f'<a href="{href}" class="nav-link{" is-active" if key == active_nav else ""}">{label}</a>'
        for key, href, label in nav_items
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

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    replacements = {
        "{{PAGE_TITLE}}": e(page_title),
        "{{TOP_NAV_HTML}}": top_nav_html,
        "{{PAGE_CLASS}}": " page-wide" if wide else "",
        "{{PAGE_HEADING}}": e(page_heading),
        "{{PAGE_SUBTITLE}}": e(page_subtitle),
        "{{TABS_HTML}}": tabs_html,
        "{{ALERT_HTML}}": alert_html,
        "{{MAIN_HTML}}": main_html,
    }
    html = template
    for key, val in replacements.items():
        html = html.replace(key, val)
    return HTMLResponse(html)


def render_form_panel(heading: str, subtitle: str, form_html: str) -> str:
    return (
        '<section class="panel" aria-labelledby="formHeading">'
        '<div class="panel-header">'
        '<span class="logo-frame logo-form">'
        '<img src="/static/school-logo.jpg" alt="School crest" class="logo-img">'
        "</span>"
        '<div class="panel-header-text">'
        f'<h2 id="formHeading">{e(heading)}</h2>'
        f"<p>{e(subtitle)}</p>"
        "</div></div>"
        f'<div class="panel-body">{form_html}</div>'
        "</section>"
    )


def render_tabs(active: str, base_url: str) -> str:
    links = "".join(
        f'<a href="{base_url}?record_type={tab}" '
        f'class="tab-link{" is-active" if tab == active else ""}" '
        f'aria-current="{"page" if tab == active else "false"}">'
        f'{e(SECTION_META[tab]["label"])}</a>'
        for tab in VALID_TABS
    )
    return f'<nav class="tabs" aria-label="Record categories">{links}</nav>'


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
    form_html = FORM_BUILDERS[active](form_values or {}, field_errors or {})
    return render_shell(
        page_title=meta["heading"],
        active_nav="register",
        page_heading="Record Entry",
        page_subtitle="Select a category below and complete all required fields to save a new record.",
        tabs_html=render_tabs(active, "/"),
        main_html=render_form_panel(meta["heading"], meta["subtitle"], form_html),
        message=message,
        message_type=message_type,
    )


def validate_student(form_values: dict[str, str]) -> dict[str, str]:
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
    return errors


def validate_teacher(form_values: dict[str, str]) -> dict[str, str]:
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
    return errors


def validate_staff(form_values: dict[str, str]) -> dict[str, str]:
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
    return errors


def student_roll_exists(
    class_value: str,
    section: str,
    roll_number: str,
    exclude_id: int | None = None,
) -> bool:
    query = """
        SELECT 1
        FROM students
        WHERE CAST(Class AS INTEGER) = CAST(? AS INTEGER)
            AND UPPER(Section) = ?
            AND Roll_No = ?
    """
    params: list[object] = [class_value, section.upper(), roll_number]
    if exclude_id is not None:
        query += " AND ID != ?"
        params.append(exclude_id)
    query += " LIMIT 1"

    with closing(connect_db()) as db:
        result = db.execute(query, params).fetchone()
    return result is not None


# --- Clean Registration Routes ---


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
    errors = validate_student(form_values)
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
        with closing(connect_db()) as db:
            with db:
                cur = db.execute(
                    """
                    INSERT INTO students
                        (Name, Class, Parent_Contact, Section, Roll_No, Teacher_Name)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    values,
                )
                log_audit(
                    db,
                    "CREATE",
                    "student",
                    cur.lastrowid,
                    f"Added {form_values['student_name']} (Class {normalized_class}-{form_values['section']}, Roll {form_values['roll_no']})",
                )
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

    return render_page("Student record saved.", "student", message_type="success")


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
    errors = validate_teacher(form_values)
    if errors:
        return render_page(
            "Please review the highlighted fields before saving.",
            "teacher",
            message_type="error",
            form_values=form_values,
            field_errors=errors,
        )

    with closing(connect_db()) as db:
        with db:
            cur = db.execute(
                """
                INSERT INTO teachers (Name, Wing, Subject, Phone_Number)
                VALUES (?, ?, ?, ?)
                """,
                (
                    form_values["teacher_name"],
                    form_values["wing"],
                    form_values["subject"],
                    form_values["teacher_phone"],
                ),
            )
            log_audit(
                db,
                "CREATE",
                "teacher",
                cur.lastrowid,
                f"Added {form_values['teacher_name']} ({form_values['wing']} Wing, {form_values['subject']})",
            )

    return render_page("Teacher record saved.", "teacher", message_type="success")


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
    errors = validate_staff(form_values)
    if errors:
        return render_page(
            "Please review the highlighted fields before saving.",
            "staff",
            message_type="error",
            form_values=form_values,
            field_errors=errors,
        )

    with closing(connect_db()) as db:
        with db:
            cur = db.execute(
                """
                INSERT INTO staff (Name, Role, Department, Phone_Number)
                VALUES (?, ?, ?, ?)
                """,
                (
                    form_values["staff_name"],
                    form_values["role"],
                    form_values["department"],
                    form_values["staff_phone"],
                ),
            )
            log_audit(
                db,
                "CREATE",
                "staff",
                cur.lastrowid,
                f"Added {form_values['staff_name']} ({form_values['role']}, {form_values['department']})",
            )

    return render_page("Staff record saved.", "staff", message_type="success")


# --- Separate Records Directory (Search, Filter, Edit, Delete, CSV Export) ---


def query_records(record_type: str, q: str = "", filter_val: str = "") -> list[tuple]:
    search = q.strip().lower()
    fv = filter_val.strip()
    with closing(connect_db()) as db:
        if record_type == "teacher":
            clauses, params = [], []
            if fv:
                clauses.append("Wing = ?")
                params.append(fv)
            if search:
                clauses.append("(LOWER(Name) LIKE ? OR LOWER(Subject) LIKE ? OR Phone_Number LIKE ?)")
                like = f"%{search}%"
                params.extend([like, like, like])
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            return db.execute(
                f"SELECT ID, Name, Wing, Subject, Phone_Number FROM teachers {where} ORDER BY ID DESC",
                params,
            ).fetchall()

        if record_type == "staff":
            clauses, params = [], []
            if fv:
                clauses.append("Department = ?")
                params.append(fv)
            if search:
                clauses.append("(LOWER(Name) LIKE ? OR LOWER(Role) LIKE ? OR Phone_Number LIKE ?)")
                like = f"%{search}%"
                params.extend([like, like, like])
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            return db.execute(
                f"SELECT ID, Name, Role, Department, Phone_Number FROM staff {where} ORDER BY ID DESC",
                params,
            ).fetchall()

        clauses, params = [], []
        if fv:
            clauses.append("CAST(Class AS INTEGER) = CAST(? AS INTEGER)")
            params.append(fv)
        if search:
            clauses.append(
                "(LOWER(Name) LIKE ? OR LOWER(Section) LIKE ? OR Roll_No LIKE ? OR "
                "Parent_Contact LIKE ? OR LOWER(Teacher_Name) LIKE ?)"
            )
            like = f"%{search}%"
            params.extend([like, like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return db.execute(
            f"SELECT ID, Name, Class, Section, Roll_No, Parent_Contact, Teacher_Name "
            f"FROM students {where} ORDER BY CAST(Class AS INTEGER), UPPER(Section), CAST(Roll_No AS INTEGER)",
            params,
        ).fetchall()


@app.get("/records", response_class=HTMLResponse)
def records_page(
    record_type: str = "student",
    q: str = "",
    filter_val: str = "",
    msg: str = "",
) -> HTMLResponse:
    active = record_type if record_type in VALID_TABS else "student"
    rows = query_records(active, q, filter_val)

    if active == "teacher":
        filter_label = "Wing"
        filter_options = build_select_options([(w, w) for w in TEACHER_WINGS], filter_val, "All wings")
        headers = "<th>Name</th><th>Wing</th><th>Subject</th><th>Phone</th><th>Actions</th>"
        body = "".join(
            f"<tr>"
            f'<td class="cell-strong">{e(r[1])}</td>'
            f"<td>{e(r[2])}</td>"
            f"<td>{e(r[3])}</td>"
            f"<td>{e(r[4])}</td>"
            f'<td class="actions-cell">'
            f'<a class="action-link" href="/records/teacher/{e(r[0])}/edit">Edit</a>'
            f'<form method="post" action="/records/teacher/{e(r[0])}/delete" data-confirm="Delete this teacher record?">'
            f'<button type="submit" class="btn-danger-link">Delete</button></form></td>'
            f"</tr>"
            for r in rows
        )
    elif active == "staff":
        filter_label = "Department"
        filter_options = build_select_options([(d, d) for d in STAFF_DEPARTMENTS], filter_val, "All departments")
        headers = "<th>Name</th><th>Role</th><th>Department</th><th>Phone</th><th>Actions</th>"
        body = "".join(
            f"<tr>"
            f'<td class="cell-strong">{e(r[1])}</td>'
            f"<td>{e(r[2])}</td>"
            f"<td>{e(r[3])}</td>"
            f"<td>{e(r[4])}</td>"
            f'<td class="actions-cell">'
            f'<a class="action-link" href="/records/staff/{e(r[0])}/edit">Edit</a>'
            f'<form method="post" action="/records/staff/{e(r[0])}/delete" data-confirm="Delete this staff record?">'
            f'<button type="submit" class="btn-danger-link">Delete</button></form></td>'
            f"</tr>"
            for r in rows
        )
    else:
        filter_label = "Class"
        filter_options = build_select_options(
            [(str(n), f"Class {n}") for n in range(1, 13)], filter_val, "All classes"
        )
        headers = "<th>Name</th><th>Class</th><th>Section</th><th>Roll No</th><th>Parent Phone</th><th>Class Teacher</th><th>Actions</th>"
        body = "".join(
            f"<tr>"
            f'<td class="cell-strong">{e(r[1])}</td>'
            f"<td>Class {e(r[2])}</td>"
            f"<td>{e(r[3])}</td>"
            f"<td>{e(r[4])}</td>"
            f"<td>{e(r[5])}</td>"
            f"<td>{e(r[6])}</td>"
            f'<td class="actions-cell">'
            f'<a class="action-link" href="/records/student/{e(r[0])}/edit">Edit</a>'
            f'<form method="post" action="/records/student/{e(r[0])}/delete" data-confirm="Delete this student record?">'
            f'<button type="submit" class="btn-danger-link">Delete</button></form></td>'
            f"</tr>"
            for r in rows
        )

    table_content = (
        f'<div class="table-scroll"><table class="data-table"><thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table></div>'
        if rows
        else '<div class="empty-box">No matching records found.</div>'
    )

    panel_html = f"""
        <section class="panel">
            <form method="get" action="/records" class="toolbar">
                <input type="hidden" name="record_type" value="{e(active)}">
                <div class="toolbar-group">
                    <div class="toolbar-field">
                        <label for="searchQ">Search</label>
                        <input id="searchQ" name="q" type="search" value="{e(q)}" placeholder="Name, phone, roll...">
                    </div>
                    <div class="toolbar-field">
                        <label for="filterVal">{e(filter_label)}</label>
                        <select id="filterVal" name="filter_val">{filter_options}</select>
                    </div>
                    <button type="submit" class="btn btn-primary btn-sm">Apply</button>
                    <a href="/records?record_type={e(active)}" class="btn btn-secondary btn-sm">Clear</a>
                </div>
                <a href="/records/{e(active)}/export.csv?q={e(q)}&filter_val={e(filter_val)}" class="btn btn-secondary btn-sm">Export CSV</a>
            </form>
            {table_content}
        </section>
    """

    alert_msg = ""
    if msg == "updated":
        alert_msg = "Record updated successfully."
    elif msg == "deleted":
        alert_msg = "Record deleted."

    return render_shell(
        page_title=f"{SECTION_META[active]['label']} Records",
        active_nav="records",
        page_heading="Records Directory",
        page_subtitle="Search, filter, update, delete, or export saved school records.",
        tabs_html=render_tabs(active, "/records"),
        main_html=panel_html,
        message=alert_msg,
        message_type="success",
        wide=True,
    )


@app.get("/records/{record_type}/{record_id}/edit", response_class=HTMLResponse)
def edit_record_form(record_type: str, record_id: int) -> HTMLResponse:
    if record_type not in VALID_TABS:
        return RedirectResponse("/records", status_code=303)

    with closing(connect_db()) as db:
        if record_type == "teacher":
            row = db.execute(
                "SELECT Name, Wing, Subject, Phone_Number FROM teachers WHERE ID = ?",
                (record_id,),
            ).fetchone()
            values = (
                {
                    "teacher_name": row[0],
                    "wing": row[1],
                    "subject": row[2],
                    "teacher_phone": row[3],
                }
                if row
                else None
            )
        elif record_type == "staff":
            row = db.execute(
                "SELECT Name, Role, Department, Phone_Number FROM staff WHERE ID = ?",
                (record_id,),
            ).fetchone()
            values = (
                {
                    "staff_name": row[0],
                    "role": row[1],
                    "department": row[2],
                    "staff_phone": row[3],
                }
                if row
                else None
            )
        else:
            row = db.execute(
                "SELECT Name, Class, Parent_Contact, Section, Roll_No, Teacher_Name FROM students WHERE ID = ?",
                (record_id,),
            ).fetchone()
            values = (
                {
                    "student_name": row[0],
                    "student_class": row[1],
                    "parent_contact": row[2],
                    "section": row[3],
                    "roll_no": row[4],
                    "teacher_name": row[5],
                }
                if row
                else None
            )

    if values is None:
        return RedirectResponse(f"/records?record_type={record_type}", status_code=303)

    meta = SECTION_META[record_type]
    form_html = FORM_BUILDERS[record_type](
        values,
        {},
        action=f"/records/{record_type}/{record_id}/edit",
        submit_label="Update record",
        cancel_url=f"/records?record_type={record_type}",
    )
    return render_shell(
        page_title=meta["edit_heading"],
        active_nav="records",
        page_heading=meta["edit_heading"],
        page_subtitle="Modify the fields below and save your changes.",
        main_html=render_form_panel(meta["edit_heading"], meta["subtitle"], form_html),
    )


@app.post("/records/{record_type}/{record_id}/edit", response_class=HTMLResponse)
async def update_record(record_type: str, record_id: int, request: Request):
    if record_type not in VALID_TABS:
        return RedirectResponse("/records", status_code=303)

    form = await request.form()
    meta = SECTION_META[record_type]

    if record_type == "student":
        values = {
            "student_name": str(form.get("student_name", "")).strip(),
            "student_class": str(form.get("student_class", "")).strip(),
            "parent_contact": str(form.get("parent_contact", "")).strip(),
            "section": str(form.get("section", "")).strip().upper(),
            "roll_no": str(form.get("roll_no", "")).strip(),
            "teacher_name": str(form.get("teacher_name", "")).strip(),
        }
        errors = validate_student(values)
        if not errors and student_roll_exists(
            values["student_class"], values["section"], values["roll_no"], exclude_id=record_id
        ):
            errors["roll_no"] = "Already assigned in this class and section."
        if errors:
            form_html = build_student_form(
                values,
                errors,
                action=f"/records/student/{record_id}/edit",
                submit_label="Update record",
                cancel_url="/records?record_type=student",
            )
            return render_shell(
                page_title=meta["edit_heading"],
                active_nav="records",
                page_heading=meta["edit_heading"],
                page_subtitle="Modify the fields below and save your changes.",
                main_html=render_form_panel(meta["edit_heading"], meta["subtitle"], form_html),
                message="Please review the highlighted fields before saving.",
                message_type="error",
            )
        norm_class = values["student_class"].lstrip("0") or "0"
        with closing(connect_db()) as db:
            with db:
                db.execute(
                    """
                    UPDATE students
                    SET Name = ?, Class = ?, Parent_Contact = ?, Section = ?, Roll_No = ?, Teacher_Name = ?
                    WHERE ID = ?
                    """,
                    (
                        values["student_name"],
                        norm_class,
                        values["parent_contact"],
                        values["section"],
                        values["roll_no"],
                        values["teacher_name"],
                        record_id,
                    ),
                )
                log_audit(
                    db,
                    "UPDATE",
                    "student",
                    record_id,
                    f"Updated {values['student_name']} (Class {norm_class}-{values['section']}, Roll {values['roll_no']})",
                )
        return RedirectResponse("/records?record_type=student&msg=updated", status_code=303)

    if record_type == "teacher":
        values = {
            "teacher_name": str(form.get("teacher_name", "")).strip(),
            "wing": str(form.get("wing", "")).strip(),
            "subject": str(form.get("subject", "")).strip(),
            "teacher_phone": str(form.get("teacher_phone", "")).strip(),
        }
        errors = validate_teacher(values)
        if errors:
            form_html = build_teacher_form(
                values,
                errors,
                action=f"/records/teacher/{record_id}/edit",
                submit_label="Update record",
                cancel_url="/records?record_type=teacher",
            )
            return render_shell(
                page_title=meta["edit_heading"],
                active_nav="records",
                page_heading=meta["edit_heading"],
                page_subtitle="Modify the fields below and save your changes.",
                main_html=render_form_panel(meta["edit_heading"], meta["subtitle"], form_html),
                message="Please review the highlighted fields before saving.",
                message_type="error",
            )
        with closing(connect_db()) as db:
            with db:
                db.execute(
                    "UPDATE teachers SET Name = ?, Wing = ?, Subject = ?, Phone_Number = ? WHERE ID = ?",
                    (
                        values["teacher_name"],
                        values["wing"],
                        values["subject"],
                        values["teacher_phone"],
                        record_id,
                    ),
                )
                log_audit(
                    db,
                    "UPDATE",
                    "teacher",
                    record_id,
                    f"Updated {values['teacher_name']} ({values['wing']} Wing, {values['subject']})",
                )
        return RedirectResponse("/records?record_type=teacher&msg=updated", status_code=303)

    values = {
        "staff_name": str(form.get("staff_name", "")).strip(),
        "role": str(form.get("role", "")).strip(),
        "department": str(form.get("department", "")).strip(),
        "staff_phone": str(form.get("staff_phone", "")).strip(),
    }
    errors = validate_staff(values)
    if errors:
        form_html = build_staff_form(
            values,
            errors,
            action=f"/records/staff/{record_id}/edit",
            submit_label="Update record",
            cancel_url="/records?record_type=staff",
        )
        return render_shell(
            page_title=meta["edit_heading"],
            active_nav="records",
            page_heading=meta["edit_heading"],
            page_subtitle="Modify the fields below and save your changes.",
            main_html=render_form_panel(meta["edit_heading"], meta["subtitle"], form_html),
            message="Please review the highlighted fields before saving.",
            message_type="error",
        )
    with closing(connect_db()) as db:
        with db:
            db.execute(
                "UPDATE staff SET Name = ?, Role = ?, Department = ?, Phone_Number = ? WHERE ID = ?",
                (
                    values["staff_name"],
                    values["role"],
                    values["department"],
                    values["staff_phone"],
                    record_id,
                ),
            )
            log_audit(
                db,
                "UPDATE",
                "staff",
                record_id,
                f"Updated {values['staff_name']} ({values['role']}, {values['department']})",
            )
    return RedirectResponse("/records?record_type=staff&msg=updated", status_code=303)


@app.post("/records/{record_type}/{record_id}/delete")
def delete_record(record_type: str, record_id: int):
    if record_type not in VALID_TABS:
        return RedirectResponse("/records", status_code=303)
    table = SECTION_META[record_type]["table"]
    with closing(connect_db()) as db:
        with db:
            row = db.execute(f"SELECT Name FROM {table} WHERE ID = ?", (record_id,)).fetchone()
            if row:
                db.execute(f"DELETE FROM {table} WHERE ID = ?", (record_id,))
                log_audit(db, "DELETE", record_type, record_id, f"Deleted {row[0]}")
    return RedirectResponse(f"/records?record_type={record_type}&msg=deleted", status_code=303)


@app.get("/records/{record_type}/export.csv")
def export_records_csv(record_type: str, q: str = "", filter_val: str = ""):
    if record_type not in VALID_TABS:
        return RedirectResponse("/records", status_code=303)
    rows = query_records(record_type, q, filter_val)
    buf = io.StringIO()
    writer = csv.writer(buf)
    if record_type == "teacher":
        writer.writerow(["ID", "Name", "Wing", "Subject", "Phone_Number"])
    elif record_type == "staff":
        writer.writerow(["ID", "Name", "Role", "Department", "Phone_Number"])
    else:
        writer.writerow(["ID", "Name", "Class", "Section", "Roll_No", "Parent_Contact", "Teacher_Name"])
    writer.writerows(rows)
    buf.seek(0)
    filename = f"{record_type}_records.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- Daily Attendance Module ---


@app.get("/attendance", response_class=HTMLResponse)
def attendance_page(
    att_date: str = "",
    student_class: str = "1",
    section: str = "A",
    msg: str = "",
) -> HTMLResponse:
    selected_date = att_date.strip() or date.today().isoformat()
    selected_class = student_class.strip().lstrip("0") or "1"
    if selected_class not in VALID_CLASSES:
        selected_class = "1"
    selected_section = section.strip().upper()[:1] or "A"
    if not is_valid_section(selected_section):
        selected_section = "A"

    with closing(connect_db()) as db:
        students = db.execute(
            """
            SELECT s.ID, s.Roll_No, s.Name, COALESCE(a.Status, 'Present')
            FROM students s
            LEFT JOIN attendance a
                ON a.Student_ID = s.ID AND a.Attendance_Date = ?
            WHERE CAST(s.Class AS INTEGER) = CAST(? AS INTEGER)
                AND UPPER(s.Section) = ?
            ORDER BY CAST(s.Roll_No AS INTEGER), s.Name
            """,
            (selected_date, selected_class, selected_section),
        ).fetchall()

    class_options = build_select_options(
        [(str(n), f"Class {n}") for n in range(1, 13)], selected_class, "Class"
    )

    if students:
        rows_html = "".join(
            f"<tr>"
            f"<td>{e(r[1])}</td>"
            f'<td class="cell-strong">{e(r[2])}</td>'
            f'<td><div class="att-options">'
            + "".join(
                f'<label><input type="radio" name="status_{e(r[0])}" value="{st}"'
                f'{" checked" if r[3] == st else ""}> {st}</label>'
                for st in ATTENDANCE_STATUSES
            )
            + "</div></td></tr>"
            for r in students
        )
        form_section = (
            '<form method="post" action="/attendance">'
            f'<input type="hidden" name="att_date" value="{e(selected_date)}">'
            f'<input type="hidden" name="student_class" value="{e(selected_class)}">'
            f'<input type="hidden" name="section" value="{e(selected_section)}">'
            '<div class="table-scroll"><table class="data-table">'
            "<thead><tr><th>Roll No</th><th>Student</th><th>Status</th></tr></thead>"
            f"<tbody>{rows_html}</tbody></table></div>"
            '<div class="panel-footer">'
            '<button type="submit" class="btn btn-primary">Save attendance</button>'
            "</div></form>"
        )
    else:
        form_section = (
            '<div class="empty-box">'
            f"No students registered in Class {e(selected_class)} – Section {e(selected_section)}."
            "</div>"
        )

    panel_html = f"""
        <section class="panel">
            <form method="get" action="/attendance" class="toolbar">
                <div class="toolbar-group">
                    <div class="toolbar-field">
                        <label for="attDate">Date</label>
                        <input id="attDate" name="att_date" type="date" value="{e(selected_date)}">
                    </div>
                    <div class="toolbar-field">
                        <label for="attClass">Class</label>
                        <select id="attClass" name="student_class">{class_options}</select>
                    </div>
                    <div class="toolbar-field">
                        <label for="attSection">Section</label>
                        <input id="attSection" name="section" type="text" maxlength="1" data-uppercase="true" value="{e(selected_section)}" style="width:68px;text-transform:uppercase;">
                    </div>
                    <button type="submit" class="btn btn-primary btn-sm">Load class</button>
                </div>
            </form>
            {form_section}
        </section>
    """

    return render_shell(
        page_title="Daily Attendance",
        active_nav="attendance",
        page_heading="Daily Attendance",
        page_subtitle="Select a date, class, and section to record student attendance.",
        main_html=panel_html,
        message="Attendance saved." if msg == "saved" else "",
        message_type="success",
        wide=True,
    )


@app.post("/attendance")
async def save_attendance(request: Request):
    form = await request.form()
    att_date = str(form.get("att_date", "")).strip() or date.today().isoformat()
    student_class = str(form.get("student_class", "1")).strip().lstrip("0") or "1"
    section = str(form.get("section", "A")).strip().upper()[:1] or "A"

    saved_count = 0
    with closing(connect_db()) as db:
        with db:
            for key, value in form.items():
                if not key.startswith("status_"):
                    continue
                sid_str = key.removeprefix("status_")
                status = str(value).strip()
                if sid_str.isdigit() and status in ATTENDANCE_STATUSES:
                    db.execute(
                        """
                        INSERT INTO attendance (Student_ID, Attendance_Date, Status)
                        VALUES (?, ?, ?)
                        ON CONFLICT(Student_ID, Attendance_Date)
                        DO UPDATE SET Status = excluded.Status
                        """,
                        (int(sid_str), att_date, status),
                    )
                    saved_count += 1
            if saved_count:
                log_audit(
                    db,
                    "UPDATE",
                    "attendance",
                    None,
                    f"Recorded attendance for Class {student_class}-{section} on {att_date}",
                )

    return RedirectResponse(
        f"/attendance?att_date={att_date}&student_class={student_class}&section={section}&msg=saved",
        status_code=303,
    )


# --- Audit Log Activity Page ---


@app.get("/activity", response_class=HTMLResponse)
def activity_page() -> HTMLResponse:
    with closing(connect_db()) as db:
        logs = db.execute(
            "SELECT Timestamp, Action, Record_Type, Summary FROM audit_logs ORDER BY ID DESC LIMIT 100"
        ).fetchall()

    if logs:
        rows_html = "".join(
            f"<tr>"
            f"<td>{e(r[0])}</td>"
            f'<td><span class="status-tag status-{e(r[1].lower())}">{e(r[1])}</span></td>'
            f"<td>{e(r[2].capitalize())}</td>"
            f'<td class="cell-strong">{e(r[3])}</td>'
            f"</tr>"
            for r in logs
        )
        content = (
            '<div class="table-scroll"><table class="data-table">'
            "<thead><tr><th>Timestamp</th><th>Action</th><th>Module</th><th>Details</th></tr></thead>"
            f"<tbody>{rows_html}</tbody></table></div>"
        )
    else:
        content = '<div class="empty-box">No activity logged yet.</div>'

    return render_shell(
        page_title="Activity Log",
        active_nav="activity",
        page_heading="Activity Log",
        page_subtitle="Recent create, update, and delete events recorded by the system.",
        main_html=f'<section class="panel">{content}</section>',
        wide=True,
    )
