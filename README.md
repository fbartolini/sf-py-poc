# Salesforce Meetings PoC (Python)

This is a small Python demo you can run against **your own Salesforce org**
to see the integration in action. It authenticates via a Salesforce
**External Client App** using the **OAuth 2.0 Client Credentials Flow**,
then **reads and writes meetings** (standard `Event` records) associated
with a `Contact` in your org.

The PoC supports **two authentication methods** so you can see how the
integration would fit different deployment models:

- **Option A — Customer-side ECA + Client Credentials Flow.**
  You create an External Client App in your own org and hand the Consumer
  Key/Secret to the integration. The integration runs as a designated
  *Run As* user you choose. No browser consent screen.
- **Option B — Vendor-side ECA + OAuth Web Server Flow.**
  The service provider hosts the External Client App in their org. You
  authorize it once via a browser consent screen (`python main.py login`).
  The integration runs as the user who authorized.

Pick whichever fits your deployment story. The CLI subcommands are
identical either way:

| Command | What it does |
| --- | --- |
| `login` | (Option B only) Authorize the vendor app via OAuth in a browser |
| `setup-demo-data` | Creates a sample `Account` + `Contact` to demo against |
| `contacts` | Searches existing `Contact` records by name |
| `list-meetings` | Lists meetings linked to a Contact |
| `create-meeting` | Creates a new meeting linked to a Contact |
| `update-meeting` | Updates an existing meeting by Id |

The code is deliberately small (only `requests` + `python-dotenv`) so the
exact OAuth and REST API calls made against your org are easy to inspect.

```
sf-py-poc/
├── sf_client.py    # OAuth + REST helpers (dispatches on SF_AUTH_METHOD)
├── auth_oauth.py   # Web Server OAuth Flow with PKCE (Option B)
├── meetings.py     # List/create/update Events for a Contact
├── seed.py         # Create demo Account + Contact
├── main.py         # CLI entry point
├── requirements.txt
└── .env.example
```

## What you'll need

- A Salesforce org you can administer (a free Developer Edition org works).
- 5–10 minutes to create an External Client App in Setup.
- Python 3.9+.

---

## 1. Set up authentication

Pick the option that matches how the integration will run.

| | Option A (Client Credentials) | Option B (Web Server OAuth) |
| --- | --- | --- |
| ECA lives in | **Your** org | The **service provider's** org |
| You create an ECA? | Yes (steps below) | No — vendor handles it |
| Setup steps in **your** Salesforce Setup pages | ~5 minutes | None |
| Consent screen | None | Once, in a browser |
| Runs as | A *Run As* user you pick | The user who authorized |
| You configure | `SF_CLIENT_ID`, `SF_CLIENT_SECRET`, `SF_LOGIN_URL` | `SF_VENDOR_CLIENT_ID`, `SF_VENDOR_CLIENT_SECRET`, `SF_LOGIN_URL` |

Skip to [Option B](#option-b-vendor-side-eca--oauth-web-server-flow) if the
service provider will host the integration. Otherwise continue with Option A.

---

## Option A: Customer-side ECA + Client Credentials Flow

> External Client Apps (ECAs) are the modern replacement for Connected Apps.
> The Client Credentials Flow lets a server authenticate without a user
> interaction — the API call runs *as* a designated "Run As" user.

### 1a. Prerequisites in your Dev Org

1. **My Domain** must be enabled (it is by default on new Dev Orgs).
   - Setup → **My Domain** → note the **Current My Domain URL**
     (e.g. `https://yourname-dev-ed.my.salesforce.com`). This is the
     `SF_LOGIN_URL` the PoC needs.
2. An **active user** to run as. The simplest option is your admin user.
   For a real integration, create a dedicated *Integration User* with the
   minimum permissions needed.
   - That user needs: **API Enabled**, **Read** on `Contact` and
     **Read/Create** on `Event`. For the optional `setup-demo-data` command
     it also needs **Create** on `Account` and `Contact`.

### 1b. Create the External Client App

1. Setup → search **External Client App Manager** → **New External Client App**.
2. **Basic Information**
   - Name: `Meetings PoC`
   - API Name: `Meetings_PoC`
   - Contact Email: your email
   - Distribution State: `Local` (org-internal)
3. **API (Enable OAuth Settings)**
   - Check **Enable OAuth**.
   - Callback URL: `https://localhost/callback`
     *(required by the form; not used by Client Credentials)*
   - OAuth Scopes — add at least:
     - `Manage user data via APIs (api)`
     - `Perform requests at any time (refresh_token, offline_access)`
       *(harmless to include; convenient if you later switch flows)*
   - Check **Enable Client Credentials Flow**.
4. **Security (Identify)** — leave defaults.
5. **Save**.

### 1c. Configure the Policy (set the Run As user)

The Run As user lives on the **Policy**, not on the app itself.

1. From the External Client App's detail page, open the **Policies** tab.
2. Click **Edit** on the **OAuth Policies** (sometimes labelled
   "App Policies → OAuth").
3. Under **Client Credentials Flow**:
   - **Run As**: pick the integration / admin user from step 1a.
4. Optional but recommended under **Permitted Users**: `Admin approved users
   are pre-authorized`, and assign the relevant Permission Set / Profile to
   the Run As user.
5. **Save**.

> Salesforce can take **a few minutes** to propagate ECA changes — if you get
> `invalid_client_id` immediately after saving, wait 2–5 minutes and retry.

### 1d. Copy the Consumer Key & Secret

1. From the External Client App's detail page, open **Settings → OAuth Settings**
   (or the **API (Enable OAuth Settings)** section).
2. Click **Consumer Key and Secret → Manage Consumer Details**
   (Salesforce will require a verification code by email).
3. Copy:
   - **Consumer Key**  →  `SF_CLIENT_ID`
   - **Consumer Secret** →  `SF_CLIENT_SECRET`

Set `SF_AUTH_METHOD=client_credentials` in your `.env` (this is the default).

---

## Option B: Vendor-side ECA + OAuth Web Server Flow

In this model, the service provider has already created the External Client
App in **their** org. You don't touch your Salesforce Setup pages at all —
you just approve the app once in a browser and tokens are cached locally
for subsequent runs.

### 1e. Get credentials from the service provider

The team running the integration will give you:

- A **Consumer Key**  →  `SF_VENDOR_CLIENT_ID`
- A **Consumer Secret**  →  `SF_VENDOR_CLIENT_SECRET`
- A login URL for `SF_LOGIN_URL` — typically `https://login.salesforce.com`
  (or `https://test.salesforce.com` for sandboxes).

Set in your `.env`:

```
SF_AUTH_METHOD=web_server
SF_LOGIN_URL=https://login.salesforce.com
SF_VENDOR_CLIENT_ID=<from the team>
SF_VENDOR_CLIENT_SECRET=<from the team>
```

### 1f. Authorize the app

Run the one-time login command:

```bash
python main.py login
```

Your default browser opens to the Salesforce consent screen. Log into your
org and approve the requested scopes. The PoC catches the redirect on
`http://localhost:1717/callback`, exchanges the code for tokens, and
stores them in `./tokens.json` (mode 0600).

> The cached refresh token is good for as long as your org's session
> policy allows (typically up to 90 days of inactivity). Subsequent
> `list-meetings` / `create-meeting` calls reuse it transparently — you
> only run `login` again if the token is revoked or expires.

---

## 2. Run the PoC locally

```bash
cd sf-py-poc
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# edit .env and fill in SF_LOGIN_URL, SF_CLIENT_ID, SF_CLIENT_SECRET
```

### 2a. (Optional) Create demo Account + Contact

If your org doesn't already have a Contact you want to demo against, the
CLI can create a recognizable Account + Contact pair for you:

```bash
python main.py setup-demo-data
```

Output:

```
Created Account 001Ab00000PQR45IAB
Created Contact 003Ab00000XyZ12IAB

Next, create a meeting against the new Contact, e.g.:
  python main.py create-meeting --contact-id 003Ab00000XyZ12IAB --subject "Demo meeting" --start "2026-06-15T14:00:00Z"
```

Defaults — override with `--account-name`, `--first-name`, `--last-name`,
`--email`:

| Field | Default |
| --- | --- |
| Account Name | `Meetings PoC Demo Account` |
| Contact LastName | `Demo Contact` |
| Contact Email | `demo@meetings-poc.example` |

> Each run creates **new** records (no upsert). After a few demo runs you
> may want to delete the leftover records in the Salesforce UI — filter
> Accounts by name `Meetings PoC Demo Account` to find them.

### 2b. Find a Contact Id

If you skipped 2a and want to demo against an existing Contact, the CLI
ships with a `contacts` helper so you don't need to open the UI to grab
an Id:

```bash
python main.py contacts --query "Smith"
```

Output:

```json
[
  {
    "attributes": { "type": "Contact", "url": "/services/data/v60.0/sobjects/Contact/003..." },
    "Id": "003Ab00000XyZ12IAB",
    "Name": "John Smith",
    "Email": "john.smith@example.com"
  }
]
```

### 2c. List meetings for a Contact

```bash
python main.py list-meetings --contact-id 003Ab00000XyZ12IAB
```

Returns every `Event` whose `WhoId` points at that Contact, newest first.

### 2d. Create a meeting for a Contact

```bash
python main.py create-meeting \
  --contact-id 003Ab00000XyZ12IAB \
  --subject "Quarterly check-in" \
  --start "2026-06-15T14:00:00Z" \
  --duration 45 \
  --location "Zoom" \
  --description "Review Q2 pipeline and open opportunities."
```

Output:

```
Created Event 00UAb000001abcDMAQ
```

Verify it in Salesforce: open the Contact's record → **Activity** tab → the
new meeting appears under **Past Activities** or **Upcoming & Overdue**
depending on the start date.

### 2e. Update an existing meeting by Id

Pass the `Event` Id (from the create step, or from `list-meetings`) and any
subset of fields to change. Only the fields you supply are sent to Salesforce.

```bash
# Reschedule + rename + extend duration
python main.py update-meeting \
  --event-id 00UAb000001abcDMAQ \
  --subject "Quarterly check-in (rescheduled)" \
  --start "2026-06-16T15:00:00Z" \
  --duration 60

# Just update the description
python main.py update-meeting \
  --event-id 00UAb000001abcDMAQ \
  --description "Agenda: pipeline, renewals, exec asks."
```

Output:

```
Updated Event 00UAb000001abcDMAQ
```

> If `--start` is provided, `EndDateTime` is recomputed from `--duration`
> (defaulting to 30 minutes if omitted) so the two stay consistent. A
> standalone `--duration` is ignored — pass `--start` with it to reschedule.

---

## 3. How it works

### Authentication — `sf_client.authenticate`

The Client Credentials Flow is a single `POST` to the org's token endpoint:

```
POST https://<my-domain>.my.salesforce.com/services/oauth2/token
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials
&client_id=<consumer key>
&client_secret=<consumer secret>
```

The response includes an `access_token` and an `instance_url`. Subsequent
REST calls use `Authorization: Bearer <access_token>` and target
`<instance_url>/services/data/v60.0/...`.

> Always POST to your **My Domain** host, not `login.salesforce.com` —
> Client Credentials is rejected on the generic login endpoint.

### Fetching meetings — `meetings.list_meetings_for_contact`

A SOQL query against the standard `Event` sObject filtered on `WhoId`
(the polymorphic relationship that links an Event to a Contact or Lead):

```sql
SELECT Id, Subject, StartDateTime, EndDateTime, Location,
       Description, WhoId, Who.Name, OwnerId, Owner.Name
FROM Event
WHERE WhoId = '003...'
ORDER BY StartDateTime DESC
```

### Creating meetings — `meetings.create_meeting_for_contact`

A `POST /services/data/v60.0/sobjects/Event/` with the minimum required
fields plus the contact link:

```json
{
  "Subject": "Quarterly check-in",
  "StartDateTime": "2026-06-15T14:00:00Z",
  "EndDateTime":   "2026-06-15T14:45:00Z",
  "WhoId":         "003Ab00000XyZ12IAB",
  "Location":      "Zoom",
  "Description":   "Review Q2 pipeline and open opportunities."
}
```

`OwnerId` defaults to the Run As user configured on the External Client App.

### Updating meetings — `meetings.update_meeting`

A `PATCH /services/data/v60.0/sobjects/Event/<EventId>` with only the fields
to change. Salesforce returns `204 No Content` on success.

```json
PATCH /services/data/v60.0/sobjects/Event/00UAb000001abcDMAQ
{
  "Subject": "Quarterly check-in (rescheduled)",
  "StartDateTime": "2026-06-16T15:00:00Z",
  "EndDateTime":   "2026-06-16T16:00:00Z"
}
```

Unspecified fields are left untouched — there is no need to GET-then-PUT
the whole record.

---

## 4. Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| `invalid_client_id` | Consumer Key/Secret wrong, or ECA changes still propagating (wait 2–5 min). |
| `invalid_grant: ... not enabled for user` | Client Credentials Flow not enabled on the ECA policy, or no Run As user set. |
| `unsupported_grant_type` | You posted to `login.salesforce.com` instead of your My Domain URL. |
| `INSUFFICIENT_ACCESS_OR_READONLY` on create | Run As user lacks Create on `Event` (or org-wide defaults restrict it). |
| `MALFORMED_QUERY` listing meetings | The `--contact-id` is not a valid Contact Id (`003...`). |
| `INVALID_FIELD: No such column 'WhoId'` | Activities are disabled for `Contact` in your org — re-enable under Setup → Activity Settings. |

---

## 5. Cleaning up

If you ran `setup-demo-data` and want to remove the demo records:

1. Salesforce UI → **Accounts** tab.
2. Filter by name `Meetings PoC Demo Account`.
3. Delete the Account — the linked `Contact` and any `Event` records you
   created against it are deleted with it.

To revoke the integration entirely, deactivate or delete the External
Client App under **Setup → External Client App Manager**.
