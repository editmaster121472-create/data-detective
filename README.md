# ZAHME AI

ZAHME AI is a Flask-based personal AI workspace. It combines a general-purpose AI chat endpoint, a local CSV analysis engine, owner task management, and optional fal.ai image/video generation.

## What works

- **General AI chat:** sends the user's message and recent conversation context to the Groq Chat Completions API.
- **CSV analysis:** inspects uploaded CSV files locally for row/column counts, missing cells, duplicates, numeric summaries, grouped totals and simple charts. This part does not need an AI API key.
- **Owner workspace:** private login, task inbox and protected creative generation endpoints.
- **Image/video studio:** optional fal.ai generation, protected by owner login and CSRF checks.
- **Browser voice basics:** speech input/output where the device browser supports it.

## AI chat setup

The chat backend uses Groq. It does **not** use an OpenAI API key, and connecting ChatGPT plugins does not automatically give this separate website an API credential.

1. Create or sign in to a Groq developer account and create an API key.
2. Add the key to the server's private `.env` file (never commit it to GitHub):

   ```env
   GROQ_API_KEY=your_private_groq_key
   GROQ_MODEL=openai/gpt-oss-20b
   ```

3. Reload the Flask web app.
4. Open the workspace and check **System Status**. The chat service should show as connected.

Groq offers a free usage tier subject to its current rate and token limits. Availability, limits and supported models can change. If the key is missing or the provider rejects a request, chat reports an error; CSV analysis remains available.

## Optional creative setup

Add a fal.ai key to the private server `.env` file:

```env
FAL_KEY=your_private_fal_key
FAL_IMAGE_MODEL=google/nano-banana-2.1
FAL_VIDEO_MODEL=minimax/h3-max/text-to-video
```

Image/video requests are blocked until owner authentication is configured. This prevents public visitors from spending the account's generation credits.

## Owner login

Set these private environment variables on the server:

- `OWNER_USERNAME`
- `OWNER_PASSWORD_HASH`
- `SECRET_KEY` (a long random secret)

Generate a password hash locally on the server with:

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash(input('Owner password: ')))"
```

Copy the resulting hash into `OWNER_PASSWORD_HASH`. Do not send the password or hash in chat or commit either value to GitHub.

## Run locally

1. Install Python 3.10 or newer.
2. Create and activate a virtual environment.
3. Install dependencies: `pip install -r requirements.txt`.
4. Add the required private environment variables to `.env`.
5. Start the app: `python server.py`.
6. Open `http://127.0.0.1:5000`.

## Deploying

Deploy this Flask app on a Python-capable host such as PythonAnywhere. Configure WSGI to import `app` from `server.py`, install dependencies from `requirements.txt`, set private environment variables, and reload the web app. A GitHub commit does not automatically deploy to PythonAnywhere.

## Important limitations

- This is a web app with a lightweight Android WebView wrapper, not a fully native Android AI model.
- Chat responses require a working Groq API key and are subject to provider limits.
- Image/video generation requires a separate fal.ai key and may incur charges.
- CSV analysis runs locally on the server and does not require an AI key.
- Uploaded CSV sessions and video job state are currently held in server memory and can be lost on restart. Do not upload confidential data.
