import argparse
import os
import re
import secrets
import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from flask import Flask, abort, flash, g, render_template, request, redirect, session, url_for

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("GYM_SECRET_KEY") or secrets.token_hex(32),
    DATABASE=Path(app.instance_path) / "gym.sqlite3",
    SESSION_COOKIE_SAMESITE="Lax",
)
SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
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
def check_csrf():
    if request.method == "POST":
        expected = session.get("csrf")
        submitted = request.form.get("csrf", "")
        if not expected or not secrets.compare_digest(expected.encode(), submitted.encode()):
            abort(400, "Reload the form and try again.")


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


@app.get("/")
def dashboard():
    today = date.today()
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
    records = [
        dict(row, status=membership_status(row, today) if row["expires"] else "No plan")
        for row in members
    ]
    status = request.args.get("status", "")
    query = request.args.get("q", "").strip()
    visible = [
        item for item in records
        if (status not in STATUSES or item["status"] == status)
        and (not query or query.casefold() in f'{item["name"]} {item["phone"]} {item["email"]}'.casefold())
    ]
    stats = (
        ("Total members", len(records), ""),
        ("Active memberships", sum(r["status"] in ("Active", "Expiring soon") for r in records), "active"),
        ("Expiring in 7 days", sum(r["status"] == "Expiring soon" for r in records), "soon"),
        ("Expired memberships", sum(r["status"] == "Expired" for r in records), "expired"),
    )
    return render_template("dashboard.html", members=visible, stats=stats, statuses=STATUSES,
                           status=status, query=query)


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


@app.get("/payments")
def payments():
    rows = db().execute(
        """
        SELECT pay.*, members.id AS member_id, members.name AS member, plans.name AS plan
        FROM payments pay JOIN memberships m ON m.id = pay.membership_id
        JOIN members ON members.id = m.member_id JOIN plans ON plans.id = m.plan_id
        ORDER BY pay.paid_on DESC, pay.id DESC
        """
    ).fetchall()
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
        db().executescript(SCHEMA)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Gym Membership Register.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=5000, type=int)
    args = parser.parse_args()
    initialize()
    app.run(host=args.host, port=args.port)
