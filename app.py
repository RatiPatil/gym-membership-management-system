import argparse
import csv
import io
import os
import re
import secrets
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from flask import Flask, Response, abort, flash, g, render_template, request, redirect, session, url_for
from werkzeug.security import check_password_hash

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("GYM_SECRET_KEY"),
    DATABASE=Path(app.instance_path) / "gym.sqlite3",
    SESSION_COOKIE_NAME="gym_register_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    ADMIN_PASSWORD_HASH=os.environ.get("GYM_ADMIN_PASSWORD_HASH") or (
        "scrypt:32768:8:1$2J55ui8YI3oYQ82y$5bf6e7c72200fad071064e3f2f53506e5beacd7dab01bc506333bf08e659a8e49127183964fcebc237cdab3a5195fc057a77ee79771da830118382852804d903"
    ),
)
SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
ADMIN_USERNAME = "admin"
METHODS = ("Cash", "UPI", "Card", "Bank transfer")
STATUSES = ("Active", "Expiring soon", "Expired", "Upcoming", "No plan")

MEMBERSHIPS = """
    SELECT m.*, p.name AS plan, COALESCE(t.paid, 0) AS paid
    FROM memberships m JOIN plans p ON p.id = m.plan_id
    LEFT JOIN (
        SELECT membership_id, SUM(amount) AS paid FROM payments GROUP BY membership_id
    ) t ON t.membership_id = m.id
"""


def db():
    if "db" not in g:
        path = Path(app.config["DATABASE"])
        path.parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(path)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


@app.context_processor
def template_values():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(32)
    return {"csrf_token": session["csrf"], "today": date.today().isoformat()}


@app.before_request
def protect_forms_and_pages():
    if request.endpoint is None or request.endpoint == "static":
        return None
    if request.endpoint != "login" and session.get("operator") != ADMIN_USERNAME:
        return redirect(url_for("login"), code=303)
    if request.method == "POST":
        expected = session.get("csrf")
        submitted = request.form.get("csrf", "")
        if not expected or not secrets.compare_digest(expected.encode(), submitted.encode()):
            if request.endpoint == "check_in":
                flash("Your check-in form expired. Select the member and submit it again.")
                return redirect(url_for("attendance"), code=303)
            if request.endpoint == "login":
                return redirect(url_for("login", retry="session"), code=303)
            abort(400, "Reload the form and try again.")
    return None


@app.after_request
def prevent_private_page_caching(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("operator") == ADMIN_USERNAME:
        return redirect(url_for("overview"), code=303)
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        valid_password = len(password) <= 256 and check_password_hash(app.config["ADMIN_PASSWORD_HASH"], password)
        if username == ADMIN_USERNAME and valid_password:
            session.clear()
            session.permanent = True
            session["operator"] = ADMIN_USERNAME
            return redirect(url_for("overview"), code=303)
        return render_template("login.html", error="Incorrect username or password.", username=username[:100]), 401
    error = None
    if request.args.get("retry") == "session":
        error = "Your sign-in session expired. Make sure cookies are enabled and try again."
    return render_template("login.html", error=error)


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"), code=303)


@app.template_filter()
def money(paise):
    return f"₹{Decimal(paise) / 100:,.2f}"


def required(name, maximum):
    value = request.form.get(name, "").strip()
    if not value or len(value) > maximum:
        raise ValueError(f"Enter a {name} of up to {maximum} characters.")
    return value


def amount(field, label):
    value = request.form.get(field, "").strip()
    if not re.fullmatch(r"[0-9]{1,7}(\.[0-9]{1,2})?", value):
        raise ValueError(f"Enter a valid {label} in rupees, with up to two decimal places.")
    return int(Decimal(value) * 100)


def submitted_date(field):
    value = request.form.get(field, "")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Enter a valid date.")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Enter a valid date.") from None


def get_row(table, row_id):
    # Table names are supplied by the routes, never by the request.
    row = db().execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        abort(404)
    return row


def membership_status(period, today):
    if period["expires"] < today.isoformat():
        return "Expired"
    if period["starts"] > today.isoformat():
        return "Upcoming"
    if period["expires"] <= (today + timedelta(days=7)).isoformat():
        return "Expiring soon"
    return "Active"


def member_records(today):
    members = db().execute(
        """
        SELECT members.*, current.starts, current.expires, plans.name AS plan
        FROM members
        LEFT JOIN memberships current ON current.id = (
            SELECT id FROM memberships WHERE member_id = members.id
            ORDER BY CASE
                WHEN starts <= :today AND expires >= :today THEN 0
                WHEN starts > :today THEN 1 ELSE 2 END,
                CASE WHEN starts > :today THEN starts END ASC, starts DESC, id DESC
            LIMIT 1
        )
        LEFT JOIN plans ON plans.id = current.plan_id
        ORDER BY members.name COLLATE NOCASE, members.id
        """,
        {"today": today.isoformat()},
    ).fetchall()
    return [
        dict(row, status=membership_status(row, today) if row["expires"] else "No plan")
        for row in members
    ]

@app.get("/members")
def dashboard():
    records = member_records(date.today())
    query = request.args.get("q", "").strip()
    statuses = request.args.getlist("status")
    selected = next(iter(statuses), "")
    if selected == "Current" or set(statuses) == {"Active", "Expiring soon"}:
        selected = "Current"
        statuses = ["Active", "Expiring soon"]
    visible = [
        item for item in records
        if (not statuses or item["status"] in statuses)
        and (not query or query.casefold() in f'{item["name"]} {item["phone"]} {item["email"]}'.casefold())
    ]
    return render_template("dashboard.html", members=visible, statuses=STATUSES,
                           status=selected, query=query)


def month_offset(today, offset):
    year, month = divmod(today.year * 12 + today.month - 1 + offset, 12)
    return date(year, month + 1, 1)


@app.get("/")
def overview():
    # Preserve directory URLs shared before the overview was introduced.
    if "q" in request.args or "status" in request.args:
        return redirect(url_for("dashboard", q=request.args.get("q", ""), status=request.args.getlist("status")))
    today = date.today()
    records = member_records(today)
    counts = Counter(record["status"] for record in records)
    current = month_offset(today, 0)
    monthly = dict(db().execute(
        """
        SELECT substr(paid_on, 1, 7), SUM(amount) FROM payments
        WHERE paid_on BETWEEN ? AND ?
        GROUP BY substr(paid_on, 1, 7)
        """,
        (month_offset(today, -11).isoformat(), today.isoformat()),
    ).fetchall())
    months = [month_offset(today, offset) for offset in range(-11, 1)]
    revenue = [
        {"label": month.strftime("%b"), "full": month.strftime("%B %Y"),
         "amount": monthly.get(month.isoformat()[:7], 0)}
        for month in months
    ]
    recent = db().execute(
        """
        SELECT payments.*, members.id AS member_id, members.name AS member
        FROM payments JOIN memberships ON memberships.id = payments.membership_id
        JOIN members ON members.id = memberships.member_id
        ORDER BY paid_on DESC, payments.id DESC LIMIT 4
        """
    ).fetchall()
    expiries = sorted(
        (r for r in records if r["status"] == "Expiring soon"), key=lambda row: row["expires"]
    )[:5]
    colors = ("#6943bb", "#f0bf78", "#cc798d", "#7789c8", "#ddd5ed")
    breakdown = [(label, counts[label], color) for label, color in zip(STATUSES, colors)]
    segments = []
    position = 0
    for _, count, color in breakdown:
        if count:
            next_position = position + count * 100 / len(records)
            segments.append(f"{color} {position:.4f}% {next_position:.4f}%")
            position = next_position
    return render_template(
        "overview.html", date_label=today.strftime("%d %b %Y"), total=len(records),
        active=counts["Active"] + counts["Expiring soon"], soon=counts["Expiring soon"],
        collected=monthly.get(current.isoformat()[:7], 0), breakdown=breakdown,
        ring=", ".join(segments) or "#e9e3f2 0%, #e9e3f2 100%", revenue=revenue, recent=recent, expiries=expiries,
    )


@app.route("/members/new", methods=["GET", "POST"])
@app.route("/members/<int:member_id>/edit", methods=["GET", "POST"])
def member_form(member_id=None):
    member = get_row("members", member_id) if member_id is not None else {}
    error = None
    if request.method == "POST":
        try:
            name = required("name", 100)
            phone = required("phone", 30)
            email = request.form.get("email", "").strip()
            if email and (len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)):
                raise ValueError("Enter a valid email address or leave it blank.")
            with db() as connection:
                if member_id is None:
                    member_id = connection.execute(
                        "INSERT INTO members (name, phone, email) VALUES (?, ?, ?)", (name, phone, email)
                    ).lastrowid
                else:
                    connection.execute(
                        "UPDATE members SET name = ?, phone = ?, email = ? WHERE id = ?",
                        (name, phone, email, member_id),
                    )
            flash("Member saved.")
            return redirect(url_for("member_detail", member_id=member_id))
        except ValueError as exc:
            error = str(exc)
    title = "Edit member" if member_id is not None else "Add member"
    return render_template("form.html", kind="member", title=title, values=member, error=error,
                           cancel=url_for("member_detail", member_id=member_id) if member_id else url_for("dashboard"))


@app.get("/members/<int:member_id>")
def member_detail(member_id):
    member = get_row("members", member_id)
    periods = db().execute(MEMBERSHIPS + " WHERE m.member_id = ? ORDER BY m.starts DESC, m.id DESC", (member_id,))
    memberships = [dict(row, status=membership_status(row, date.today())) for row in periods]
    payments = db().execute(
        """
        SELECT pay.*, plans.name AS plan FROM payments pay
        JOIN memberships m ON m.id = pay.membership_id JOIN plans ON plans.id = m.plan_id
        WHERE m.member_id = ? ORDER BY pay.paid_on DESC, pay.id DESC
        """, (member_id,)
    ).fetchall()
    return render_template("member.html", member=member, memberships=memberships, payments=payments)


@app.get("/plans")
def plans():
    rows = db().execute("SELECT * FROM plans ORDER BY days, name").fetchall()
    return render_template("plans.html", plans=rows)


@app.route("/plans/new", methods=["GET", "POST"])
def plan_form():
    error = None
    if request.method == "POST":
        try:
            name = required("name", 60)
            days_value = request.form.get("days", "")
            if not re.fullmatch(r"[0-9]{1,4}", days_value) or not 1 <= int(days_value) <= 3650:
                raise ValueError("Enter a duration between 1 and 3,650 days.")
            with db() as connection:
                connection.execute("INSERT INTO plans (name, days, fee) VALUES (?, ?, ?)",
                                   (name, int(days_value), amount("fee", "fee")))
            flash("Plan created.")
            return redirect(url_for("plans"))
        except sqlite3.IntegrityError:
            error = "A plan with that name already exists."
        except ValueError as exc:
            error = str(exc)
    return render_template("form.html", kind="plan", title="Add plan", values={}, error=error,
                           cancel=url_for("plans"))


@app.route("/members/<int:member_id>/assign", methods=["GET", "POST"])
def assign(member_id):
    member = get_row("members", member_id)
    rows = db().execute("SELECT * FROM plans ORDER BY days, name").fetchall()
    error = None
    if request.method == "POST":
        try:
            plan = next((p for p in rows if str(p["id"]) == request.form.get("plan")), None)
            if plan is None:
                raise ValueError("Select a valid membership plan.")
            starts = submitted_date("starts")
            expires = starts + timedelta(days=plan["days"] - 1)
            with db() as connection:
                connection.execute("BEGIN IMMEDIATE")
                overlap = connection.execute(
                    "SELECT 1 FROM memberships WHERE member_id = ? AND starts <= ? AND expires >= ?",
                    (member_id, expires.isoformat(), starts.isoformat()),
                ).fetchone()
                if overlap:
                    raise ValueError("These dates overlap an existing membership. Choose a different start date.")
                connection.execute(
                    "INSERT INTO memberships (member_id, plan_id, starts, expires, fee) VALUES (?, ?, ?, ?, ?)",
                    (member_id, plan["id"], starts.isoformat(), expires.isoformat(), plan["fee"]),
                )
            flash("Membership assigned.")
            return redirect(url_for("member_detail", member_id=member_id))
        except OverflowError:
            error = "Choose a start date that fits within the calendar."
        except ValueError as exc:
            error = str(exc)
    latest = db().execute("SELECT MAX(expires) FROM memberships WHERE member_id = ?", (member_id,)).fetchone()[0]
    earliest = date.today()
    if latest and latest >= earliest.isoformat() and latest < date.max.isoformat():
        earliest = date.fromisoformat(latest) + timedelta(days=1)
    return render_template("form.html", kind="assign", title="Assign plan", values={"starts": earliest.isoformat()},
                           member=member, plans=rows, error=error, cancel=url_for("member_detail", member_id=member_id))


@app.get("/attendance")
def attendance():
    today = date.today()
    selected_day = request.args.get("day", today.isoformat())
    try:
        selected_day = date.fromisoformat(selected_day).isoformat()
    except ValueError:
        abort(400, "Select a valid attendance date.")
    if selected_day > today.isoformat():
        abort(400, "Select today or a past date.")
    visits = db().execute(
        """
        SELECT members.id, members.name, checkins.visit_time FROM checkins
        JOIN members ON members.id = checkins.member_id
        WHERE visit_day = ? ORDER BY visit_time DESC, members.name
        """, (selected_day,)
    ).fetchall()
    visited = {visit["id"] for visit in visits}
    available = [
        member for member in member_records(today)
        if member["status"] in ("Active", "Expiring soon") and member["id"] not in visited
    ] if selected_day == today.isoformat() else []
    return (
        render_template("attendance.html", day=selected_day, visits=visits, available=available),
        {"Cache-Control": "no-store"},
    )


@app.post("/attendance/check-in")
@app.post("/attendance")
def check_in():
    now = datetime.now()
    day = now.date().isoformat()
    with db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO checkins (member_id, visit_day, visit_time)
            SELECT member_id, ?, ? FROM memberships
            WHERE CAST(member_id AS TEXT) = ? AND starts <= ? AND expires >= ?
            LIMIT 1 ON CONFLICT (member_id, visit_day) DO NOTHING
            """,
            (day, now.strftime("%H:%M"), request.form.get("member", ""), day, day),
        )
    flash("Check-in recorded." if cursor.rowcount else "Check-in requires an active membership and is limited to one per day.")
    return redirect(url_for("attendance"), code=303)


def spreadsheet_text(value):
    # Spreadsheet programs may interpret free-text cells as formulas.
    if value and (value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n"))):
        return "'" + value
    return value


def csv_download(filename, headings, rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headings)
    writer.writerows(rows)
    return Response(
        "\ufeff" + output.getvalue(),
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/members.csv")
def export_members():
    rows = (
        (item["id"], spreadsheet_text(item["name"]), spreadsheet_text(item["phone"]),
         spreadsheet_text(item["email"]), spreadsheet_text(item["plan"]), item["expires"], item["status"])
        for item in member_records(date.today())
    )
    return csv_download("members.csv", ("Member ID", "Name", "Phone", "Email", "Plan", "Expiry date", "Status"), rows)


@app.get("/payments.csv")
def export_payments():
    rows = (
        (row["member_id"], spreadsheet_text(row["member"]), spreadsheet_text(row["plan"]),
         row["paid_on"], row["method"], f'{Decimal(row["amount"]) / 100:.2f}')
        for row in payment_rows()
    )
    return csv_download("payments.csv", ("Member ID", "Name", "Plan", "Date", "Method", "Amount (INR)"), rows)


@app.get("/balances")
def balances():
    rows = db().execute(
        """
        SELECT periods.*, members.name AS member FROM (
        """ + MEMBERSHIPS + """
        ) periods JOIN members ON periods.member_id = members.id
        WHERE periods.fee > periods.paid
        ORDER BY periods.expires, members.name
        """
    ).fetchall()
    return render_template("balances.html", balances=rows, total=sum(row["fee"] - row["paid"] for row in rows))


def payment_rows():
    return db().execute(
        """
        SELECT pay.*, members.id AS member_id, members.name AS member, plans.name AS plan
        FROM payments pay JOIN memberships m ON m.id = pay.membership_id
        JOIN members ON members.id = m.member_id JOIN plans ON plans.id = m.plan_id
        ORDER BY pay.paid_on DESC, pay.id DESC
        """
    ).fetchall()


@app.get("/payments")
def payments():
    rows = payment_rows()
    return render_template("payments.html", payments=rows, total=sum(row["amount"] for row in rows))


@app.route("/memberships/<int:period_id>/pay", methods=["GET", "POST"])
def payment_form(period_id):
    period = db().execute(MEMBERSHIPS + " WHERE m.id = ?", (period_id,)).fetchone()
    if period is None:
        abort(404)
    member = get_row("members", period["member_id"])
    error = None
    if request.method == "POST":
        try:
            paid = amount("amount", "payment amount")
            paid_on = submitted_date("paid_on")
            method = request.form.get("method")
            if paid_on > date.today() or method not in METHODS:
                raise ValueError("Choose a payment method and a date no later than today.")
            with db() as connection:
                connection.execute("BEGIN IMMEDIATE")
                current = connection.execute(MEMBERSHIPS + " WHERE m.id = ?", (period_id,)).fetchone()
                if not 0 < paid <= current["fee"] - current["paid"]:
                    raise ValueError("Payment must be greater than zero and within the outstanding balance.")
                connection.execute(
                    "INSERT INTO payments (membership_id, amount, paid_on, method) VALUES (?, ?, ?, ?)",
                    (period_id, paid, paid_on.isoformat(), method),
                )
            flash("Payment recorded.")
            return redirect(url_for("member_detail", member_id=member["id"]))
        except ValueError as exc:
            error = str(exc)
            period = db().execute(MEMBERSHIPS + " WHERE m.id = ?", (period_id,)).fetchone()
    balance = period["fee"] - period["paid"]
    return render_template("form.html", kind="pay", title="Record payment", member=member,
                           balance=balance, period=period, methods=METHODS, error=error,
                           values={"amount": f"{Decimal(balance) / 100:.2f}", "paid_on": date.today().isoformat()},
                           cancel=url_for("member_detail", member_id=member["id"]))


def initialize():
    with app.app_context():
        connection = db()
        connection.executescript(SCHEMA)
        if not app.secret_key:
            with connection:
                connection.execute(
                    "INSERT INTO app_settings (name, value) VALUES ('session_key', ?) "
                    "ON CONFLICT (name) DO NOTHING",
                    (secrets.token_hex(32),),
                )
                key = connection.execute(
                    "SELECT value FROM app_settings WHERE name = 'session_key'"
                ).fetchone()[0]
            app.secret_key = key


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Gym Membership Register.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=5000, type=int)
    parser.add_argument("--starter-records", action="store_true", help="Add five example members to an empty register.")
    args = parser.parse_args()
    initialize()
    if args.starter_records:
        from starter import add_starter_records

        with app.app_context():
            added = add_starter_records(db())
        print("Added five starter members." if added else "The register already contains members.")
    app.run(host=args.host, port=args.port)
