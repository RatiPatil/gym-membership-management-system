from datetime import date, timedelta


def add_starter_records(connection):
    """Populate an empty register with five editable example members."""
    profiles = (
        ("Aarav Shah", 23, 150000),
        ("Meera Desai", 4, 75000),
        ("Neel Patil", -4, 150000),
        ("Riya Sharma", 7, 0),
        ("Zoya Sheikh", 15, 150000),
    )
    today = date.today()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM members LIMIT 1").fetchone():
            return False
        connection.execute(
            "INSERT INTO plans (name, days, fee) VALUES ('Monthly', 30, 150000) ON CONFLICT(name) DO NOTHING"
        )
        plan = connection.execute("SELECT * FROM plans WHERE name = 'Monthly'").fetchone()
        for index, (name, expiry_offset, sample_payment) in enumerate(profiles, 1):
            member_id = connection.execute(
                "INSERT INTO members (name, phone, email) VALUES (?, ?, ?)",
                (name, f"000-000-{index:04}", f"member{index}@example.com"),
            ).lastrowid
            start = today + timedelta(days=expiry_offset - 29)
            expiry = start + timedelta(days=plan["days"] - 1)
            period_id = connection.execute(
                "INSERT INTO memberships (member_id, plan_id, starts, expires, fee) VALUES (?, ?, ?, ?, ?)",
                (member_id, plan["id"], start.isoformat(), expiry.isoformat(), plan["fee"]),
            ).lastrowid
            amount = min(sample_payment, plan["fee"])
            if amount:
                connection.execute(
                    "INSERT INTO payments (membership_id, amount, paid_on, method) VALUES (?, ?, ?, 'Cash')",
                    (period_id, amount, start.isoformat()),
                )
    return True
