# Campus Lost & Found

A small Django project for students to post lost or found items, search reports, and send ownership claims. Django's built-in users handle student and admin accounts. SQLite stores the project data in `lostandfound/db.sqlite3`. Categories and campus locations are managed in Django Admin, and reports receive suggested matches based on their details.

## Run the project

Open PowerShell in this folder and run:

```powershell
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item lostandfound\.env.example lostandfound\.env
venv\Scripts\python.exe lostandfound\manage.py migrate
venv\Scripts\python.exe lostandfound\manage.py createsuperuser
venv\Scripts\python.exe lostandfound\manage.py runserver
```

Open <http://127.0.0.1:8000/> to use the site. The superuser can manage staff and workflows at <http://127.0.0.1:8000/admin/>.

## Main pages

- `/` — browse and search open reports
- `/accounts/register/` — create a student account
- `/accounts/login/` — log in
- `/items/new/` — post a lost or found item (login required)
- `/account/` — view your reports and claims (login required)
- `/admin/` — manage accounts, staff roles, items, claims, categories, locations, custody, handovers, disposals, and retention settings

The taxonomy migration adds editable item categories and LPU campus locations. It also moves any existing SQLite item's category and location text into the new tables when the migration runs against that SQLite database.

The local `.env` file is ignored by Git. Set a stable `DJANGO_SECRET_KEY` and `PRIVATE_DETAILS_ENCRYPTION_KEY` there before deploying; changing the private-details key makes existing encrypted answers unreadable. Student registration accepts only the domains in `COLLEGE_EMAIL_DOMAINS` (default `lpu.in`) and requires the student to open a time-limited link sent to that inbox. Add official student email aliases there as a comma-separated list. Local development prints verification emails in the `runserver` terminal. For real email, switch `EMAIL_BACKEND` to Django's SMTP backend and set the SMTP values in `.env`.

## Matching suggestions

Suggestions compare category, shared title/description words, location, date proximity, and a lightweight grayscale photo hash when both reports have images. The score is a ranking out of 100, not a probability. Suggested matches show broad reasons without exposing words from a private found report. Suggestions are refreshed when a report is posted or edited, and only open reports appear as matches. To rebuild all suggestions manually, run:

```powershell
venv\Scripts\python.exe lostandfound\manage.py refresh_matches
```

On Windows, install the daily Task Scheduler job from PowerShell in the project folder:

```powershell
.\scripts\install-nightly-match-refresh.ps1
```

It runs at 2:00 AM local time as the current Windows user, using the project's virtual environment and `lostandfound` folder. If the computer is off at that time, Windows runs the task when it becomes available. Remove it with `Unregister-ScheduledTask -TaskName "CampusLostAndFoundMatchRefresh" -Confirm:$false`.

## Claim verification and privacy

When posting a found item, enter two private questions and answers. A claimant must answer both correctly before a claim is submitted for staff review. Answers are encrypted in the database, and a user gets five failed attempts per item in 24 hours. Staff can approve only claims that passed both questions; approval reserves the item and rejects its other pending claims.

For a deployed system, set `PRIVATE_DETAILS_ENCRYPTION_KEY` to a securely stored Fernet key and keep it unchanged. The local demo derives its key from Django's development `SECRET_KEY`.

Found-item titles, descriptions, and photos are hidden from the public board and search. Lost-item descriptions and photos remain public. Uploads are kept in the private `private_media/` folder and served through permission-checked URLs; do not configure a web server or storage host to expose this folder directly. Existing item photos are moved there when migrations run. Photos are resized to fit within 1600 × 1600 pixels and stripped of EXIF/GPS data. JPEG, PNG, and WebP still images are supported. On phones, the report photo field offers camera capture where the browser supports it; users can also choose an existing photo. The public board loads 12 items at a time as you scroll, with a Load more button as a fallback.

Public item fields are: report type, category, campus location, date, and open/closed state. Lost reports also show their title, description, and photo. Found reports use a generic category label; their entered title, description, and photo are private. User identity, claim messages, verification attempts, private questions and answers, custody records, handovers, disposal records, and handover proof are staff-only. A claimant sees the two questions only while completing the authenticated claim form; answers are never returned in public pages.

## Staff, custody, handover, and disposal

Create staff accounts as normal Django users, set **Staff status** in Django Admin, then add a **Staff role** for each account. A superuser can create campus administrators and security personnel. Campus administrators manage categories, locations, retention settings, and staff roles. Security personnel and campus administrators can review claims, record item movements, supervise handovers, and dispose of eligible items.

When a found report is posted, the system records its reported location and marks physical custody as unconfirmed. The person who posted it can open the report, choose the campus Lost & Found location where they handed it in, and select **Mark as submitted**. This updates the displayed custody status to **Submitted** and records who reported the hand-in; the report remains open for claims. Security staff can add immutable **Custody records** when an item is received or moved. To complete a return, approve a verified claim, then add a **Handover** with the handover location and either the recipient's name as an e-signature or a proof photo. Staff can optionally link the recipient's lost report; completing the handover marks both reports returned. The system records the supervising staff member and adds a custody event. Handover records cannot be edited or deleted.

The default unclaimed-item retention period is 90 days from report creation. Campus administrators can edit it in **Retention policies**. Use the **Disposal status → Due for disposal** filter on the item list to find eligible open found reports. Add a **Disposal record** with the method and location; the system closes the item and adds a disposal event to its custody history. Disposal records cannot be edited or deleted.

The initial LPU locations are based on the [LPU campus infrastructure page](https://www.lpu.in/about-lpu/infrastructure.php), [LPU campus venues](https://lpuevents.live/category/schools), and [Happenings@LPU campus overview](https://happenings.lpu.in/a-university-that-is-just-so-cool/). Admins can edit, disable, and add locations in Django Admin.
