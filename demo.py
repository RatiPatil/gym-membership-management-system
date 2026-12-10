from datetime import date, timedelta


def seed_demo(connection):
    """Load fictional records once into the separate demonstration database."""
    names = (
        "Aarav Shah", "Ananya Rao", "Dev Mehta", "Isha Kulkarni",
        "Kabir Joshi", "Meera Desai", "Neel Patil", "Riya Sharma",
        "Sai Naik", "Tara Bhat", "Veer Kapoor", "Zoya Sheikh",
    )
    plans = (("Monthly", 30, 150000), ("Quarterly", 90, 390000), ("Annual", 365, 1320000))
    expiry_offsets = (3, 27, -2, 5, 53, 14, 7, 101, -13, 21, 17, 65)
    today = date.today()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM plans LIMIT 1").fetchone():
            return
        plan_ids = [
            connection.execute("INSERT INTO plans (name, days, fee) VALUES (?, ?, ?)", plan).lastrowid
            for plan in plans
        ]
        for index, (name, offset) in enumerate(zip(names, expiry_offsets)):
            member_id = connection.execute(
                "INSERT INTO members (name, phone, email) VALUES (?, ?, ?)",
                (name, f"000-000-{index + 1:04}", f"member{index + 1}@example.com"),
            ).lastrowid
            plan_index = 2 if offset > 90 else 1 if offset >= 28 else 0
            _, duration, fee = plans[plan_index]
            expiry = today + timedelta(days=offset)
            start = expiry - timedelta(days=duration - 1)

            # Give established members a short payment history before their current plan.
            for back in range(min(index, 5), 0, -1):
                previous_start = start - timedelta(days=30 * back)
                previous_expiry = previous_start + timedelta(days=29)
                membership_id = connection.execute(
                    """INSERT INTO memberships (member_id, plan_id, starts, expires, fee)
                    VALUES (?, ?, ?, ?, ?)""",
                    (member_id, plan_ids[0], previous_start.isoformat(),
                     previous_expiry.isoformat(), plans[0][2]),
                ).lastrowid
                connection.execute(
                    "INSERT INTO payments (membership_id, amount, paid_on, method) VALUES (?, ?, ?, ?)",
                    (membership_id, plans[0][2], previous_start.isoformat(), "UPI"),
                )

            membership_id = connection.execute(
                """INSERT INTO memberships (member_id, plan_id, starts, expires, fee)
                VALUES (?, ?, ?, ?, ?)""",
                (member_id, plan_ids[plan_index], start.isoformat(), expiry.isoformat(), fee),
            ).lastrowid
            partial = index % 4 == 0
            payment_date = max(start, today - timedelta(days=index % 8)) if partial else start
            connection.execute(
                "INSERT INTO payments (membership_id, amount, paid_on, method) VALUES (?, ?, ?, ?)",
                (membership_id, fee // 2 if partial else fee, min(today, payment_date).isoformat(),
                 ("UPI", "Cash", "Card")[index % 3]),
            )
