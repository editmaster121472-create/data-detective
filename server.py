import csv
import os
from dotenv import load_dotenv
import io
import json
import re
import uuid
import secrets
import urllib.request
import urllib.error
from collections import Counter, defaultdict
from datetime import datetime
from flask import Flask, request, jsonify, render_template, send_file, abort, session, redirect, url_for
from auth import auth_is_configured, owner_required, owner_is_authenticated, verify_owner_credentials
from task_store import create_task, delete_task, list_tasks, update_task
from creative import creative_bp
from functools import wraps

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

app = Flask(__name__, template_folder="templates", static_folder="static")
app.register_blueprint(creative_bp)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "1").strip().lower() in ("1", "true", "yes"),
)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024

# Free local CSV analyzer. No API key or paid AI service is required.
sessions = {}

SAMPLE_CSV = """Region,Sales,Units,Product
North,1200,4,Alpha
South,800,2,Beta
East,600,3,Gamma
West,1500,5,Alpha
North,950,3,Beta
"""

def parse_csv_text(text):
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))
    if not rows:
        raise ValueError("CSV file is empty or has no header row.")
    return rows, list(rows[0].keys())

def numeric_values(rows, column):
    values = []
    for row in rows:
        raw = str(row.get(column, "")).strip().replace(",", "")
        raw = re.sub(r"^[\$£€₹₨]\s*", "", raw)
        try:
            if raw and raw.lower() not in ("na", "n/a", "none", "null"):
                values.append(float(raw))
        except ValueError:
            pass
    return values

def profile_data(rows, columns):
    numeric = {}
    for col in columns:
        vals = numeric_values(rows, col)
        if vals:
            numeric[col] = {
                "count": len(vals), "total": round(sum(vals), 2),
                "average": round(sum(vals) / len(vals), 2),
                "minimum": round(min(vals), 2), "maximum": round(max(vals), 2)
            }
    missing = sum(1 for row in rows for col in columns if not str(row.get(col, "")).strip())
    duplicate_count = len(rows) - len({tuple(str(row.get(c, "")) for c in columns) for row in rows})
    return {"rows": len(rows), "columns": len(columns), "column_names": columns,
            "missing_cells": missing, "duplicate_rows": duplicate_count, "numeric": numeric}

def build_chart_data(rows, columns, profile):
    """Build a small grouped bar-chart dataset without external services."""
    date_words = ("date", "time", "timestamp", "year", "month")
    category_col = None
    for col in columns:
        if col in profile["numeric"] or any(word in col.lower() for word in date_words):
            continue
        values = {str(row.get(col, "")).strip() or "(blank)" for row in rows}
        if 2 <= len(values) <= 12:
            category_col = col
            break
    if not category_col:
        return None

    preferred = ("sales", "revenue", "amount", "profit", "units", "quantity")
    metric_col = next(
        (c for name in preferred for c in profile["numeric"] if c.lower() == name),
        next(iter(profile["numeric"]), None)
    )
    if not metric_col:
        return None

    totals = defaultdict(float)
    for row in rows:
        label = str(row.get(category_col, "")).strip() or "(blank)"
        vals = numeric_values([row], metric_col)
        if vals:
            totals[label] += vals[0]
    if not totals:
        return None
    ranked = sorted(totals.items(), key=lambda item: item[1], reverse=True)
    return {
        "title": f"{metric_col} by {category_col}",
        "category": category_col,
        "metric": metric_col,
        "labels": [item[0] for item in ranked],
        "values": [round(item[1], 2) for item in ranked]
    }


def answer_question(rows, columns, question, profile):
    q = (question or "").lower()
    parts = [f"Your dataset has {profile['rows']} rows and {profile['columns']} columns."]
    if any(w in q for w in ["missing", "empty", "blank", "خالی"]):
        parts.append(f"There are {profile['missing_cells']} missing cells.")
    if any(w in q for w in ["duplicate", "duplicated", "repeat"]):
        parts.append(f"There are {profile['duplicate_rows']} duplicate rows.")
    selected = None
    for col in columns:
        if col.lower() in q and col in profile["numeric"]:
            selected = col
            break
    if selected is None:
        for col in profile["numeric"]:
            if col.lower() in ("sales", "revenue", "amount", "price", "units", "quantity", "profit") and col.lower() in q:
                selected = col
                break
    if selected is None and len(profile["numeric"]) == 1:
        selected = next(iter(profile["numeric"]))
    if selected:
        s = profile["numeric"][selected]
        parts.append(f"{selected}: total {s['total']}, average {s['average']}, minimum {s['minimum']}, maximum {s['maximum']}.")
    # Detect common grouping requests, including "for each region" and "region-wise".
    group_col = None
    for col in columns:
        col_name = col.lower().strip()
        phrases = (
            "by " + col_name, "per " + col_name,
            "for each " + col_name, "each " + col_name,
            "for every " + col_name, col_name + "-wise",
            col_name + " wise"
        )
        if any(phrase in q for phrase in phrases):
            group_col = col
            break
    if group_col:
        sum_col = selected
        if not sum_col:
            preferred = ("units", "quantity") if any(w in q for w in ["product", "most sold", "units", "quantity"]) else ("sales", "revenue", "amount", "profit")
            sum_col = next((c for name in preferred for c in profile["numeric"] if c.lower() == name), None)
        if not sum_col:
            sum_col = next(iter(profile["numeric"]), None)
        if sum_col:
            grouped = defaultdict(float)
            for row in rows:
                key = str(row.get(group_col, "")).strip() or "(blank)"
                vals = numeric_values([row], sum_col)
                if vals:
                    grouped[key] += vals[0]
            if grouped:
                ranking = sorted(grouped.items(), key=lambda x: x[1], reverse=True)
                parts.append(f"{sum_col} grouped by {group_col}: " +
                             "; ".join(f"{k}: {round(v,2)}" for k, v in ranking) + ".")
                if any(w in q for w in ["highest", "most", "top", "maximum", "best"]):
                    top_name, top_value = ranking[0]
                    parts.append(f"Highest {sum_col} by {group_col}: {top_name} ({round(top_value,2)}).")
    if not question.strip():
        parts.append("Ask a question about totals, averages, missing values, duplicates, or a column.")
    elif len(parts) == 1:
        parts.append("I can inspect this CSV for totals, averages, minimums, maximums, missing values, duplicates, and simple group totals. I am a free local data-analysis tool, not a general-purpose AI chatbot.")
    return " ".join(parts)

@app.get("/")
@owner_required
def home():
    csrf_token = secrets.token_urlsafe(32)
    session["task_csrf"] = csrf_token
    return render_template("index.html", task_csrf=csrf_token)


def private_owner_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not auth_is_configured():
            return jsonify({"error": "Configure private owner sign-in before using Task Inbox."}), 503
        if not owner_is_authenticated():
            return jsonify({"error": "Owner login required. Please sign in first."}), 401
        if request.method in ("POST", "PATCH", "DELETE"):
            expected = str(session.get("task_csrf", ""))
            supplied = str(request.headers.get("X-CSRF-Token", ""))
            if not expected or not supplied or not secrets.compare_digest(expected, supplied):
                return jsonify({"error": "Security token expired. Refresh the page and try again."}), 403
        return view(*args, **kwargs)
    return wrapped


@app.get("/api/tasks")
@private_owner_required
def get_tasks():
    return jsonify({"tasks": list_tasks(session["owner_username"])})


@app.post("/api/tasks")
@private_owner_required
def add_task():
    data = request.get_json(silent=True) or {}
    try:
        task = create_task(
            session["owner_username"],
            data.get("title", ""),
            data.get("description", ""),
            data.get("due_at"),
        )
        return jsonify({"task": task}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.patch("/api/tasks/<task_id>")
@private_owner_required
def edit_task(task_id):
    data = request.get_json(silent=True) or {}
    try:
        task = update_task(session["owner_username"], task_id, data)
        if task is None:
            return jsonify({"error": "Task not found."}), 404
        return jsonify({"task": task})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.delete("/api/tasks/<task_id>")
@private_owner_required
def remove_task(task_id):
    if not delete_task(session["owner_username"], task_id):
        return jsonify({"error": "Task not found."}), 404
    return jsonify({"deleted": True})


@app.route("/login", methods=["GET", "POST"])
def login():
    if not auth_is_configured():
        return (
            "<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>ZAHME AI owner setup</title></head><body style='font-family:system-ui;max-width:560px;margin:12vh auto;padding:24px'>"
            "<h1>Owner sign-in is not configured</h1><p>Set OWNER_USERNAME and OWNER_PASSWORD_HASH in the private server environment, then reload this page.</p>"
            "<p>Generate the password hash with Werkzeug generate_password_hash. Never put your password in a public file.</p>"
            "<p><a href='/'>Return to ZAHME AI</a></p></body></html>"
        ), 503

    if request.method == "GET":
        csrf_token = secrets.token_urlsafe(32)
        session["login_csrf"] = csrf_token
        return (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<meta name='theme-color' content='#101014'><title>ZAHME AI — Owner sign in</title>"
            "<style>body{margin:0;background:#101014;color:#f4f4f5;font:15px system-ui;display:grid;min-height:100vh;place-items:center}"
            "main{width:min(390px,calc(100% - 40px));padding:28px;background:#19191f;border:1px solid #393842;border-radius:18px}"
            "h1{font-size:25px;margin-top:0}label{display:block;margin:16px 0 7px;color:#c4b5fd}"
            "input{box-sizing:border-box;width:100%;padding:13px;border:1px solid #45434e;border-radius:9px;background:#222228;color:white}"
            "button{width:100%;margin-top:22px;padding:13px;border:0;border-radius:9px;background:#a78bfa;color:#191323;font-weight:800}</style></head>"
            "<body><main><h1>ZAHME AI</h1><p>Private owner sign in</p>"
            '<form method="post" action="/login"><input type="hidden" name="csrf_token" value="' + csrf_token + '">'
            "<label for='username'>Owner username</label><input id='username' name='username' autocomplete='username' required>"
            "<label for='password'>Password</label><input id='password' name='password' type='password' autocomplete='current-password' required>"
            "<button type='submit'>Sign in</button></form></main></body></html>"
        )

    expected = str(session.pop("login_csrf", ""))
    supplied = str(request.form.get("csrf_token", ""))
    if not expected or not supplied or not secrets.compare_digest(expected, supplied):
        return "Security token expired. Refresh and try again.", 403
    if not verify_owner_credentials(request.form.get("username"), request.form.get("password")):
        return "Invalid owner username or password.", 401

    session.clear()
    session["owner_username"] = os.getenv("OWNER_USERNAME", "").strip()
    session["task_csrf"] = secrets.token_urlsafe(32)
    return redirect(url_for("home"))

@app.get("/api/sample")
def sample():
    output = io.BytesIO(SAMPLE_CSV.encode("utf-8"))
    output.seek(0)
    return send_file(output, mimetype="text/csv", as_attachment=True,
                     download_name="sample_sales.csv")

@app.post("/api/analyze")
@owner_required
def analyze():
    uploaded = request.files.get("file")
    question = request.form.get("question", "")
    if not uploaded:
        return jsonify({"error": "Please choose a CSV file first."}), 400
    try:
        raw = uploaded.read().decode("utf-8-sig")
        rows, columns = parse_csv_text(raw)
        profile = profile_data(rows, columns)
        session_id = str(uuid.uuid4())
        sessions[session_id] = {"rows": rows, "columns": columns, "profile": profile,
                                "filename": uploaded.filename or "dataset.csv"}
        answer = answer_question(rows, columns, question, profile)
        return jsonify({"id": session_id, "session_id": session_id, "answer": answer,
                        "report_url": f"/api/report/{session_id}", "profile": profile,
                        "chart": build_chart_data(rows, columns, profile)})
    except Exception as exc:
        return jsonify({"error": f"Could not analyze this CSV: {exc}"}), 400

@app.post("/api/followup/<session_id>")
@owner_required
def followup(session_id):
    data = request.get_json(silent=True) or {}
    question = str(data.get("question", ""))
    session = sessions.get(session_id)
    if not session:
        return jsonify({"error": "This analysis session has expired. Please upload the CSV again."}), 404
    answer = answer_question(session["rows"], session["columns"], question, session["profile"])
    return jsonify({"id": session_id, "answer": answer, "report_url": f"/api/report/{session_id}",
                        "chart": build_chart_data(session["rows"], session["columns"], session["profile"])})


@app.get("/api/status")
def public_status():
    # Report readiness only; never expose secrets or provider credentials.
    fal_ready = bool(os.getenv("FAL_KEY", "").strip())
    return jsonify({
        "chat_configured": bool(os.getenv("GROQ_API_KEY", "").strip()),
        "image_configured": fal_ready,
        "video_configured": fal_ready,
        "tasks_configured": auth_is_configured(),
        "csv_analysis": True,
    })


@app.post("/api/chat")
@owner_required
def general_chat():
    data = request.get_json(silent=True) or {}
    message = str(data.get("message", "")).strip()
    history = data.get("history", [])
    if not message:
        return jsonify({"error": "Please write a message first."}), 400
    if len(message) > 4000:
        return jsonify({"error": "Message is too long. Please keep it under 4,000 characters."}), 400

    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        return jsonify({"error": "Groq API key is not configured on the server. Please add GROQ_API_KEY to the private .env file."}), 503

    messages = [{
        "role": "system",
        "content": (
            "You are ZAHME AI, a helpful, accurate general-purpose AI assistant. "
            "Answer clearly and naturally. The user may prefer Urdu; reply in the language "
            "they use. Explain uncertainty and never claim to have performed actions you did not do."
        )
    }]
    if isinstance(history, list):
        for item in history[-12:]:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            content = str(item.get("content", "")).strip()
            if role == "model":
                role = "assistant"
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content[:4000]})
    messages.append({"role": "user", "content": message})

    payload = {
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        "messages": messages,
        "max_completion_tokens": 1800
    }
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
            "User-Agent": "DataDetectiveAI/1.0"
        },
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            result = json.loads(response.read().decode("utf-8"))
        answer = str(result.get("choices", [{}])[0].get("message", {}).get("content", "")).strip()
        if not answer:
            answer = "I could not produce a text response. Please try asking in a different way."
        return jsonify({"answer": answer})
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        provider_message = "No additional details were returned."
        try:
            provider_error = json.loads(details).get("error", {})
            if isinstance(provider_error, dict):
                parts = [str(provider_error.get(k, "")).strip() for k in ("message", "code", "type")]
                provider_message = " | ".join(part for part in parts if part) or provider_message
            elif provider_error:
                provider_message = str(provider_error)[:500]
        except Exception:
            if details.strip():
                provider_message = details.strip()[:500]
        app.logger.error("Groq chat request failed with HTTP %s: %s", exc.code, details[:1000])
        return jsonify({"error": "Groq returned HTTP " + str(exc.code) + ". Details: " + provider_message}), 502
    except Exception:
        app.logger.exception("Groq chat request failed")
        return jsonify({"error": "Could not connect to Groq. Please try again later."}), 502

@app.get("/api/report/<session_id>")
@owner_required
def report(session_id):
    session = sessions.get(session_id)
    if not session:
        abort(404)
    report_data = {
        "created_at": datetime.utcnow().isoformat() + "Z",
        "filename": session["filename"],
        "profile": session["profile"],
        "note": "Generated by the free local CSV analyzer. No external AI API was used."
    }
    output = io.BytesIO(json.dumps(report_data, indent=2).encode("utf-8"))
    output.seek(0)
    return send_file(output, mimetype="application/json", as_attachment=True,
                     download_name="data_detective_report.json")

@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": "File is too large. Maximum size is 12 MB."}), 413

if __name__ == "__main__":
    app.run(debug=False)
