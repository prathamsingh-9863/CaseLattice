# CaseLattice

CaseLattice is a local Windows desktop application for documenting incidents, people, investigation events, evidence records, and file fingerprints. It is designed for authorized record management. It does not access or extract information from third-party devices.

## Features implemented

- First-run local administrator setup, PBKDF2-HMAC password storage, login, logout, user creation, role labels, and account activation controls.
- Database-backed incident creation, editing, status changes, search, category/priority/status/date filters, detail view, and archival that retains linked records and audit entries.
- Evidence registration against incidents, optional managed file copy, SHA-256 fingerprint, verification result, description editing, filters, and activity entries.
- Associated people registration, search, detail view, and editing.
- Chronological investigation events with separate occurrence and record-entry timestamps, editing, and audit entries.
- Database-backed dashboard totals, category counts, recent incidents, and recent activity.
- Global search across incident IDs/titles/descriptions, evidence, people, and timeline events.
- Searchable read-only activity log for administrators.
- Incident PDF export with report sections, page numbers, and disclaimer.
- Timestamped SQLite backup, validated restore, and automatic pre-restore backup.
- SQLite foreign key enforcement, parameterized queries, schema indexes, and temporary-database unit tests.
- PySide6 desktop interface with dark and light themes, bundled Inter typography and Lucide icons, a persistent one-click theme toggle, sidebar navigation, evidence inspection pane, dialogs, and searchable records.
- Isolated demo workspace with clearly labeled fictional sample incidents, people, timeline events, and verifiable sample attachments.

## Requirements and setup

- Windows 10 or newer
- Python 3.12 or newer
- PySide6 / Qt 6
- Local access to install the packages in `requirements.txt`

Open this folder in VS Code: `CaseLattice`.

In the VS Code terminal (or PowerShell):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

The project also includes `CaseLattice.code-workspace`. The first launch asks you to create an administrator account. Use a unique password of at least 12 characters. The account is stored only in the local SQLite database as a salted PBKDF2-HMAC hash.

At sign-in, choose **Explore demo workspace** to open fictional sample records. The demo database and generated sample attachments are stored separately under `storage/demo/`; the demo disables Settings so normal database backup/restore actions are unavailable. Sign out of the demo to return to the regular sign-in screen.

## Running and testing

From the project folder:

```powershell
python main.py
python -m unittest discover -s tests -v
```

The tests use temporary databases and temporary evidence paths. They cover account/password verification, account activation, role denials and investigator scoping, database foreign keys, incident creation/status/archive, evidence hashing and mismatch detection, invalid dates, people/timeline/search, PDF generation, valid/corrupt backup handling, isolated demo seeding and attachments, offscreen construction and navigation of every Qt screen, and theme preference saving.

## Storage layout

```text
CaseLattice/
  main.py
  config.py
  requirements.txt
  database/       schema, SQLite manager, backup/restore
  modules/        authentication and feature operations
  services/       permissions, audit writer, integrity, search, reporting
  ui/             Qt palette and PySide6 screens
  assets/         bundled Inter font, Lucide SVG icons, and license notices
  tests/          unittest suite using temporary storage
  storage/        database, evidence copies, PDFs, backups (created locally)
  logs/            reserved for application logs
```

`storage/caselattice.sqlite3` is created on first launch. Evidence copies, generated reports, and database backups are kept in separate subfolders under `storage/`. Demo records and sample files stay in `storage/demo/`. The original evidence source file is not edited; when an attachment is selected, CaseLattice copies it into its managed evidence directory and hashes that copy.

## Security and data handling notes

- SHA-256 verification reports whether the stored file currently matches the initially recorded fingerprint. A match alone does not prove evidence authenticity or chain of custody.
- Activity history is append-only through the application interface. It is not a cryptographically protected or tamper-proof audit system.
- Investigator records are scoped by the assigned investigator's display name. This is suitable for a local academic demonstration, not a substitute for hardened enterprise identity management.
- SQLite database files, evidence copies, and backups are not encrypted by CaseLattice. Passwords are stored as salted PBKDF2-HMAC hashes, which are one-way password verifiers and do not encrypt the database. Protect local data using Windows account and disk controls; database encryption should be addressed before handling sensitive production records.
- Viewer users can view permitted records and cannot create or modify them. Administrators manage accounts and view activity history. Investigators can work with assigned records.

## Current limitations

- PySide6 Essentials provides the Qt Core, Gui, and Widgets runtime used by the desktop interface. Install requirements before launching the application.
- The local app has not been independently security audited. It is a portfolio/academic record-management tool, not a certified forensic evidence platform.
- Long evidence hashing and PDF generation currently run in the GUI process; very large files may pause the interface.
- User account management supports create and activate/deactivate; account deletion and password reset are not provided.
- The database is local to the project directory by default. Back it up before moving the project.

## Docker demo deployment

This is a PySide6 desktop application. Docker runs the app in a virtual Linux display and serves that display through noVNC, so you can use it in a browser on the same computer. The port is bound to `127.0.0.1` and is not published to the network. This is a local demo setup, not a public web deployment.

Requirements: Docker Desktop with the Linux container engine running, Docker Compose, and an available host port `6080`.

From the project folder, build and start the app:

```powershell
docker compose up --build -d
docker compose ps
```

Open `http://localhost:6080/vnc.html?autoconnect=1&resize=scale` in your browser. On first launch, create a new administrator account. Docker stores application data in the named `caselattice_storage` volume, so records remain when the container is recreated. The existing local `storage` folder is not copied into the image or volume.

To view startup output or stop the app:

```powershell
docker compose logs -f caselattice
docker compose down
```

The localhost noVNC endpoint has no VNC password. Keep the loopback-only port mapping in place; do not change it to `0.0.0.0` or expose port `5900`. Dockerized CaseLattice is intended for a local portfolio/demo environment, not sensitive production evidence.

## Public portfolio demo

`render.yaml` defines a public Render web service for the fictional demo workspace. It uses the Docker image, binds noVNC to Render's assigned `PORT`, and starts straight into a viewer-only session with synthetic records. There is no first-run administrator screen in this mode, and the ordinary local workspace is not copied to the hosted service.

To publish it, create a Blueprint in Render and connect the private `prathamsingh-9863/CaseLattice` GitHub repository. Render will build the Docker image and provide an HTTPS `onrender.com` address. The hosted instance uses the free plan: it can sleep after 15 minutes without requests, and data stored on its local filesystem can reset when the service restarts. CaseLattice re-seeds the fictional demo data at startup.

The public demo is a shared desktop session. Visitors can view and navigate the same fictional demo screen; application-level viewer permissions block record changes. Keep real records out of the hosted demo.
