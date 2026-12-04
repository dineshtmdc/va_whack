# Vision Testing App API

This project contains the back-end API for the "Vision Testing App with Gamification". It is built with Python and FastAPI and is designed for deployment on Render with a PostgreSQL database.

---

## Project Overview

This API serves as the central hub for the application, with the following key responsibilities:

- **Player Management:** Handles registration and username/password login. Email is collected for reports and is not a login credential.
- **Multi-Game Support:** Designed to process data from multiple types of visual acuity games (Engagement Mode, VA OKN Fast Mode & VA Scal Mode ).
- **Data Processing:** Receives raw trial data from game sessions, validates it, and uses game-specific algorithms to calculate clinical metrics like logMAR scores.
- **Data Persistence:** Securely stores all player information, game sessions, raw trial data, and calculated analysis results in a PostgreSQL database.
- **AI-Powered Reporting:** Integrates with the OpenAI API to generate user-friendly, narrative summaries of a player's performance after each session.
- **Email Notifications:** Delivers summary reports to the player's saved email through the email service. Registration and login do not send email.

---

## How to Run Locally (For First-Time Setup)

Follow these instructions to get the API running on your local machine for development.

### **Prerequisites**
- **Python** (version 3.8 or newer)
- **Docker Desktop** (must be installed and running)

---

### **Step 1: Get the Code**
Clone the repository to your local machine:
```bash
git clone git@gitlab.com:group_g4/va_whack.git
cd va_whack.api
```

### **Step 2: Set Up the Local Database**
This command will start a PostgreSQL database inside a Docker container. You only need to run this once.

In your terminal, run:
```bash
 docker run --name vision-app-db -e POSTGRES_USER=user -e POSTGRES_PASSWORD=password -e POSTGRES_DB=vision_app_db -p 5432:5432 -d postgres
```
This will run the database in the background. You can stop or start it from the Docker Desktop application.

### **Step 3: Configure Environment Variables**
1. In the project's root directory, create a new file named `.env`.
2. Copy the content below into your new `.env` file.
3. **Important:** Replace the values for your SendGrid API key, sender email, OpenAI key, and generate a new SECRET_KEY.

```env
# .env file content

# This URL connects to the local Docker database you just started
DATABASE_URL="ppostgresql://user:password@localhost:5432/vision_app_db"

# Get your API key from your SendGrid account
SENDGRID_API_KEY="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"

# This must be an email address you have verified as a sender in SendGrid
SENDER_EMAIL="visionwhack@gmail.com"```
# Get your API key from your OpenAI account
OPENAI_API_KEY="YOUR_OPENAI_API_KEY"

# --- AI Model Configuration (Optional) ---
OPENAI_MODEL="gpt-4o"
OPENAI_TEMPERATURE=0.6
OPENAI_MAX_TOKENS=200
# Generate a strong secret key by running this in a Python shell:

Generate a strong secret key. You can run this in a Python shell:
import secrets; secrets.token_hex(32)
  
SECRET_KEY="7796b7e46734d6fe1647903c981f287c0c7ceb0160f47872cc1c10c970ee1d6c"
ALGORITHM="HS256"
ACCESS_TOKEN_EXPIRE_MINUTES=30

### **Step 4: Set Up Python Environment & Install Dependencies**
1.  **Create a virtual environment:**
    From the root directory (`va_whack.api/`)    
    ```bash
    python -m venv .venv
    ```
2.  **Activate the virtual environment:**
    - On Windows: `.venv\Scripts\activate`
    - On macOS/Linux: `source .venv/bin/activate`

3.  **Install all required libraries:**
    ```bash
    pip install -r requirements.txt
    ```

### **Step 5: Run the API Server**
Now you are ready to start the application.

From the root directory (`va_whack.api/`), run:
```bash
uvicorn app.main:app --reload
```
The server will start, and you will see output confirming it's running on `http://127.0.0.1:8000`.

### **Step 6: Access the API Docs**
Open your web browser and go to the following URL to see the interactive API documentation and test the endpoints:
[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

---



## Username and password authentication

`POST /players/register` accepts `name`, `username`, `password`, `email`, and
`age_group`. It creates an active account and returns an access token immediately.
`POST /auth/token` accepts only `username` and `password`. Both responses include
`access_token`, `name`, `email`, and `ageGroup`; email is profile data for reports.
The old login PIN request and registration verification endpoints are no longer available.

Usernames are case-sensitive, trimmed, and limited to 100 characters. Passwords
must contain at least 8 characters and at most 72 UTF-8 bytes and are stored as
bcrypt hashes. Email remains required and unique at registration.

### Deployment and existing accounts

Schema changes are **not** run during API startup. Before deploying, stop API
workers and run the following once from `va_whack.api` with `DATABASE_URL` set to
a schema-owner connection, during a maintenance window:

```sh
python -m app.db.bootstrap
```

This creates missing tables, adds credential/email-confirmation columns and builds
the unique username index. The index build blocks player writes, so schedule the
maintenance window accordingly. Lock acquisition times out after five seconds;
retry in a quieter window if necessary. Start workers afterward with the normal
runtime role (SELECT/INSERT/UPDATE/DELETE privileges, including the new
`auth_rate_limits` table and sequence privileges). It does not need DDL privileges.
Back up the database before applying schema changes.

Existing players retain their email, ID, and game history. PIN-only players can
use **Forgot password / Previously registered?** on the login screen to choose a
username and password after confirming a reset code sent to their registered
email. Operators can also assign credentials after schema setup:

```sh
python -m app.db.set_credentials PLAYER_ID USERNAME
```

The command prompts for a password twice without echoing it. It supports
operator-assisted password resets, including legacy profiles with missing name
or age group. Resetting a password invalidates previously issued access tokens.
Tokens issued before this version also require a fresh sign-in.

### Report email confirmation

Login and registration never require email delivery. In Profile, players request
a six-digit code and confirm the saved address before sending reports. These
endpoints require a signed-in player and cannot issue login tokens:

- `GET /players/report-email`: current address and confirmation status.
- `POST /players/report-email/request-confirmation`: send a code (15-minute expiry).
- `POST /players/report-email/confirm`: accept `{ "code": "123456" }`.

New and migrated accounts start with an unconfirmed report address. Confirmation
codes are hashed, single-use, and invalidated when replaced; credential resets do
not confirm email. Report delivery is blocked before generation/sending until the
address is confirmed. The legacy `is_verified` field means the account is active;
`email_verified` independently records proof of report-email ownership.

### Optional seed account and abuse limits

No seed account is created unless `ADMIN_PASSWORD` is explicitly set. Configure
`ADMIN_USERNAME`, `ADMIN_EMAIL`, and `ADMIN_NAME` as needed. The password must meet
the same limits as registration. Seeding never alters an existing account based
on either username or email, and handles competing worker inserts safely. This
ordinary account has no special privileges. Existing seed accounts created with
the former default password must have that password rotated with the operator
command above (removing the default does not change stored passwords).

Login attempts use shared database counters: 10 per username and 50 per client
address in a five-minute window, returning 429 with Retry-After when exceeded.
Email confirmation allows three sends and ten verification attempts per account
per 15 minutes. All attempts count, including successful ones. Configure the ASGI
server to trust forwarded client addresses only from your known reverse proxy;
do not enable trust for arbitrary callers. Rate-limit counters expire after a day.

Run isolated authentication tests (no email or live database access):

```sh
python -m unittest discover -s tests -v
```


### Password recovery (including previous PIN-only users)

Select **Forgot password / Previously registered?** from the login screen, enter
the original registered email, then paste the emailed recovery code and a new
password. Previous PIN-only users choose an available username; users who already
have a username keep it, and it is shown after the reset. The player ID, profile,
and game history are preserved. Sign in normally afterward.

- `POST /auth/password-reset/request` accepts `{ "email": "player@example.com" }`.
  It returns the same generic message and a fresh browser challenge/reference for
  every email. Foreground work is identical; account lookup and mail delivery
  happen only in the background. Keep this form open until completion.
- `POST /auth/password-reset/complete` accepts `email`, `code`, `challenge`, `password`, and an
  optional `username` (required only when the account has no username).
- Each request has an independent 192-bit email code and 256-bit browser secret.
  Only hashes are stored. Match the reference in the email with the open form.
  Requests do not supersede each other, so reordered deliveries cannot replace a
  valid code. Codes expire after 15 minutes and are single-use; password changes
  invalidate all outstanding codes and old sessions.
- Requests are limited to 3 per email/client pair and 20 per client address per
  15 minutes. Completions allow 10 attempts per secret challenge and 50 per client.
  There is no hard victim-email quota that another client can exhaust. High-entropy
  codes prevent distributed guessing without imposing a global victim lockout.
- Inactive password accounts cannot be reactivated using password recovery.
  Legacy PIN-only accounts can establish credentials by proving email ownership.
- Report-email confirmation remains a separate step; reset codes cannot be used
  to confirm report email or as login tokens.

Before deploying this update, run `python -m app.db.bootstrap` using the deployment
procedure above to create `password_recovery_challenges`. Grant the runtime role DML privileges
on that table. Deploy the frontend and API together and configure the existing
email service for code delivery. Automated tests mock email transport; no real
recovery emails are sent by the test suite.


The earlier PR revision's `password_resets` table is no longer read and may be
retained; no destructive migration is required. Any recovery begun with that
revision must be requested again. Deploy frontend and API together because the
completion payload now includes the browser challenge. Gmail refresh and send
transports use 10-second timeouts, static discovery, no send/auth retries, and
separate transports per send. Recovery UI text and errors support English and Māori.
