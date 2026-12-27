# CBIT Attendance Portal

A faculty attendance prototype built with Flask, MongoDB and vanilla JavaScript.
Record attendance by semester, section, subject and period. Review history,
find students below 75%, calculate recovery requirements and export Excel reports.

## Run locally

Install Python 3.11+ and start MongoDB on localhost port 27017.
From the project folder in Windows PowerShell run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open http://127.0.0.1:5050. On an empty faculty collection, the terminal prints
a generated password for the account `faculty`. Change it after signing in.
Keep this development server local.

## Data and testing

The demo uses fictional CSE IDs. Use Students to manage a semester roster.
An optional private `local_rosters.json` beside app.py can supply initial CSE
roll numbers as a JSON object with keys A, B and C and arrays of unique IDs.
Keep this file, credentials, database backups and exports out of Git.

Run `python test_portal.py` with dependencies installed and MongoDB running.
The tests create a temporary database and remove it when finished.
