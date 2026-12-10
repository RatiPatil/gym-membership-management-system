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

Open http://127.0.0.1:5000 on that computer. Stop the server with Ctrl+C. Internet access is needed to install Flask. After installation, the app runs offline.

## Use the register

1. Under **Plans**, create a plan with a duration in days and a fee in rupees.
2. Under **Members**, add a member and open their record.
3. Assign a plan and enter the start date. The first day counts toward the plan duration, and the expiry date is the last valid day.
4. Record a partial or full payment from **Membership history**. The balance updates immediately. **Payments** shows the full payment log.
5. Use the member directory to search by name, phone, or email and filter by membership status. A membership is **Expiring soon** when its last valid day is today or within the next seven days.

To renew, assign another membership period starting after the previous one ends. Previous plans and payments stay in the member history.

## Move records to another PC

A fresh download starts with an empty register. To move existing records, stop the app and copy `instance/gym.sqlite3` into the `instance` folder of the new checkout before launching. Create the folder if needed. The database is excluded from Git because it can contain members’ contact details and payment history.

The default local server listens only on the computer running it. This take-home app assumes one trusted operator and has no account login. Keep the default local binding when using real member records.
