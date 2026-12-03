# canvas_master — Step 1: deadlines that won't go away

Every hour, GitHub Actions pulls your unsubmitted Canvas assignments and puts
them in a Google Tasks list called **School**. That list shows up in Gmail, Google
Calendar, and the Google Tasks app on your phone. Each task stays there until either:

- Canvas shows the assignment as submitted, so the task completes on its own, or
- you check it off yourself, and it's never re-created.

If an instructor moves a due date, the task moves too. Google Tasks only stores
due *dates*, so the exact time goes in the title, e.g. `[CS101] HW3 — due Fri 11:59 PM`.

## Setup (about 15 minutes)

1. **Canvas token:** Canvas → Account → Settings → *New Access Token*.
2. **Google OAuth client** (one time, at https://console.cloud.google.com):
   - Create a project and enable the **Google Tasks API**.
   - Set up the **OAuth consent screen**: External, then add yourself as a test user.
     Then click **Publish app** ("In production"). Otherwise the token expires every 7 days.
     You'll see an "unverified app" warning when you sign in. That's fine, because it's your own app.
   - **Credentials → Create credentials → OAuth client ID → Desktop app**, then download the JSON.
3. On your computer, run:
   ```bash
   pip install google-auth-oauthlib
   python get_google_token.py ~/Downloads/client_secret_XXXX.json
   ```
   Sign in, and it prints the three Google values.
4. In this repo on GitHub, go to **Settings → Secrets and variables → Actions** and add:
   `CANVAS_BASE_URL` (e.g. `https://canvas.myschool.edu`), `CANVAS_TOKEN`,
   `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`.
5. Set `TIMEZONE` in `.github/workflows/sync.yml` if you're not on US Eastern time.
6. Go to **Actions → Sync deadlines to Google Tasks → Run workflow** to run it once now.
7. On your phone, install Google Tasks and add its widget to your home screen.

Try the Canvas side locally first (dry run, prints what it would add):

```bash
pip install requests
CANVAS_BASE_URL=https://canvas.myschool.edu CANVAS_TOKEN=... python sync_tasks.py
```

## Pearson and other deadlines

Add them to `manual_deadlines.json`. They get pushed the same way, and you check them off by hand:

```json
[
  {"id": "pearson-ch3", "course": "CHEM101", "title": "Mastering Ch.3", "due": "2026-12-10T23:59:00-05:00"}
]
```

## Next steps (not built yet)

2. Pull syllabi and files into `course_context.md` to use as LLM context.
3. Add Gradescope, and run saved prompts every day.
