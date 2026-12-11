# Gym Membership Register

A small, single-gym web app for tracking member records, membership plans, fees, and expiry dates. It uses Python, Flask, SQLite, and plain HTML and CSS. The database is created on first run.

## Run on another computer

Install Python 3.10 or newer. [Download or clone this repository](https://github.com/RatiPatil/gym-membership-management-system) and open a terminal in its folder.

### Windows (PowerShell or Command Prompt)

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

### macOS or Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open http://127.0.0.1:5000 on that computer and sign in with the operator account below. Stop the server with Ctrl+C. Internet access is needed to install Flask. After installation, the app runs offline.

## Use the register

1. Under **Plans**, create a plan with a duration in days and a fee in rupees.
2. Under **Members**, add a member and open their record.
3. Assign a plan and enter the start date. The first day counts toward the plan duration, and the expiry date is the last valid day.
4. Record a partial or full payment from **Membership history**. The balance updates immediately. **Payments** shows the full payment log.
5. Use the member directory to search by name, phone, or email and filter by membership status. A membership is **Expiring soon** when its last valid day is today or within the next seven days.

To renew, assign another membership period starting after the previous one ends. Previous plans and payments stay in the member history.

## Move records to another PC

A fresh download starts with an empty register. To move existing records, stop the app and copy `instance/gym.sqlite3` into the `instance` folder of the new checkout before launching. Create the folder if needed. The database is excluded from Git because it can contain members’ contact details and payment history.

## Operator login

The built-in account is intended for a local demo. The username is `admin` and the password is `Iron!Orbit-94-Violet`. The app stores a password hash and provides a sign-out button. There is no account registration.

Keep the default local binding when using real member records. The default demo credentials are public. To use a private password, generate a hash using the Python executable in your virtual environment:

```sh
python -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass()))"
```

Set the resulting hash as `GYM_ADMIN_PASSWORD_HASH` in the terminal before starting the app. In Windows CMD, use `set "GYM_ADMIN_PASSWORD_HASH=PASTE_HASH_HERE"`. On macOS or Linux, use `export GYM_ADMIN_PASSWORD_HASH='PASTE_HASH_HERE'`. Restart the app to apply it.

## Dashboard, attendance, and reports

The overview shows monthly fee collections, membership status, upcoming renewals, and recent payments. Pick a 3-, 6-, or 12-month range and select a month in the chart to see its total. Select a membership status to open the filtered directory.

Use **Attendance** to check in a member with an active membership and review the daily log. Each member can check in once per day. **Payments → Outstanding fees** lists unpaid balances and links to the payment form. The **Members** and **Payments** pages can export their full lists to CSV.

The app starts empty by default. To create five editable example members in an empty register, run `app.py --starter-records` with the same Python executable used above. This writes ordinary records to `instance/gym.sqlite3` and skips the import if the register already contains members. The overview calculates all figures from saved records.

Images are bundled for offline use. The dashboard photo was generated for this project. The [plans photo is from Unsplash](https://images.unsplash.com/photo-1534438327276-14e5300c3a48).
