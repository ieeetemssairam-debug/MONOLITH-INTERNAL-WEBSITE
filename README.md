# MONOLITH passes

QR passes by email, a phone scanner for check-in, and an organiser page.

| Page | Who | Protected by |
|---|---|---|
| `/p/<code>` | participant: own QR and check-in status | the unguessable code |
| `/scan` | volunteers: scan, see details, check in | `STAFF_PIN` |
| `/admin` | organisers: import sheet, numbers, CSV | `ADMIN_KEY` |

## 1. Put it on Railway

Run in this folder:

```powershell
npm install -g @railway/cli
```
```powershell
railway login
```
```powershell
railway init
```
```powershell
railway up
```

Then on railway.com, in the project:

1. **+ New → Database → PostgreSQL.**
2. On the app service → **Settings → Networking → Generate Domain.**
3. On the app service → **Variables**, add:
   - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}`
   - `BASE_URL` = the https domain from step 2
   - `STAFF_PIN` = at least 6 digits, for volunteers
   - `ADMIN_KEY` = a long random text, for organisers only

Without `DATABASE_URL` the data is lost at every redeploy, so do not skip it.

## 2. Import the registrations

Open `https://your-domain/admin`, enter the admin key, upload the `.xlsx`.

## 3. Send the mails

```powershell
pip install -r requirements.txt
```
```powershell
Copy-Item .env.example .env
```

Fill in `.env`. The app password needs 2-Step Verification switched on for
ieeetems.sairam@gmail.com. Then:

```powershell
python send_mails.py --preview
```
```powershell
python send_mails.py --test youraddress@gmail.com
```
```powershell
python send_mails.py --send
```

Check the test mail on a phone and scan its QR with `/scan` before sending to everyone.
`--send` can be run again: it only mails people who have not received their pass.
Do not change `BASE_URL` after mailing, the QR codes contain it.

## 4. At the gate

Each volunteer opens `https://your-domain/scan` on their phone, enters their name and the PIN,
and allows the camera. "Add to Home screen" makes it open like an app.

- Blue: valid, press **CHECK IN**.
- Red: already checked in (shows when and by whom).
- Amber: pass is for the other day.
- Yellow warnings: check payment or ID by hand.

The scanner needs internet on the phone.

## Run it on this computer

```powershell
$env:STAFF_PIN="123456"; $env:ADMIN_KEY="local-admin"; python -m uvicorn app.main:app --port 8000
```
