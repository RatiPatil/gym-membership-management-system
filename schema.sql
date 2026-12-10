CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    days INTEGER NOT NULL CHECK (days BETWEEN 1 AND 3650),
    fee INTEGER NOT NULL CHECK (fee >= 0)
);
CREATE TABLE IF NOT EXISTS memberships (
    id INTEGER PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES members(id),
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    starts TEXT NOT NULL,
    expires TEXT NOT NULL,
    fee INTEGER NOT NULL,
    CHECK (expires >= starts)
);
CREATE INDEX IF NOT EXISTS memberships_member ON memberships(member_id, starts);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY,
    membership_id INTEGER NOT NULL REFERENCES memberships(id),
    amount INTEGER NOT NULL CHECK (amount > 0),
    paid_on TEXT NOT NULL,
    method TEXT NOT NULL CHECK (method IN ('Cash', 'UPI', 'Card', 'Bank transfer'))
);
CREATE INDEX IF NOT EXISTS payments_membership ON payments(membership_id);
CREATE TABLE IF NOT EXISTS checkins (
    member_id INTEGER NOT NULL REFERENCES members(id),
    visit_day TEXT NOT NULL,
    visit_time TEXT NOT NULL,
    PRIMARY KEY (member_id, visit_day)
);
CREATE INDEX IF NOT EXISTS checkins_day ON checkins(visit_day);
CREATE TABLE IF NOT EXISTS app_settings (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
