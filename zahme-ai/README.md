# ZAHME AI — Urdu Personal Assistant

This folder contains the first installable web-app prototype.

## Enable free GitHub Pages hosting

The deployment workflow is already included at `.github/workflows/deploy-zahme-pages.yml`.

1. Open the repository: https://github.com/editmaster121472-create/data-detective
2. Switch to branch `zahme-ai-assistant`.
3. Open **Settings → Pages**.
4. Under **Build and deployment**, set **Source** to **GitHub Actions**.
5. Save, then open the **Actions** tab and rerun the workflow named **Deploy ZAHME AI to GitHub Pages**.

After a successful run, GitHub will show the published website URL in the workflow run.

## Current prototype features

- Urdu right-to-left chat interface
- Browser speech recognition and Urdu speech synthesis where supported
- Local notes and reminders stored in this browser
- Basic time command

## Important limitations

- This is not yet a full AI assistant; no AI model/server is connected.
- Notes and reminders stay in the browser/device where they were created.
- Reminders require this page to remain open.
- The web app cannot control other Android apps or phone settings.

## Safety and privacy

Never put an API key in `index.html` or any other public frontend file. A future AI backend must keep provider credentials on the server.
