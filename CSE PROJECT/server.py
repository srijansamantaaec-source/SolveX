import csv
import functools
import html
import io
import json
import os
import re
import sqlite3
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import joblib
import pandas as pd
from flask import Flask, Response, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "decision_tree_model.pkl")
CSV_PATH = os.path.join(BASE_DIR, "complaints.csv")
METRICS_PATH = os.path.join(BASE_DIR, "metrics.json")
DB_PATH = os.path.join(BASE_DIR, "users.db")
HTML_PATH = os.path.join(BASE_DIR, "index.html")

FROM_EMAIL = "noreply@solvex.local"

ALLOWED_TYPES = {
    "Billing & Payments",
    "Account & Security",
    "Technical Issue",
    "Delivery & Service",
    "General Inquiry",
}
ALLOWED_TIERS = {"Free", "Standard", "VIP", "Enterprise"}
ALLOWED_STATUSES = {"Open", "In Progress", "Escalated", "Resolved", "Cancelled"}
ALLOWED_PRIORITIES = {"Low", "Medium", "High"}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_ADMIN_PASSWORD_LEN = 12
ADMIN_IDLE_TIMEOUT_SECONDS = 30 * 60

RESPONSE_TIME_MAP = {
    "High": "within 2 hours",
    "Medium": "12-24 hours",
    "Low": "48-72 hours",
}

CUSTOMER_STATUS_LABELS = {
    "Open": "Received",
    "In Progress": "Being worked on",
    "Escalated": "Escalated to senior team",
    "Resolved": "Resolved",
    "Cancelled": "Cancelled",
}

PRIORITY_UPGRADE = {
    "Low": "Medium",
    "Medium": "High",
    "High": "High",
}

ALLOWED_TRANSITIONS = {
    "accept": ({"Open"}, "In Progress"),
    "escalate": ({"Open", "In Progress"}, "Escalated"),
    "resolve": ({"Open", "In Progress", "Escalated"}, "Resolved"),
    "cancel": ({"Open", "In Progress", "Escalated"}, "Cancelled"),
}

NEGATIVE_WORDS = {
    "hacked", "fraud", "fraudulent", "unauthorized", "twice", "double", "failed", "error",
    "crash", "crashes", "crashed", "crashing", "freeze", "freezes", "broken", "lost",
    "missing", "delayed", "wrong", "bad", "terrible", "awful", "worst", "frustrated",
    "frustrating", "angry", "urgent", "immediately", "locked", "compromised", "damaged",
    "down", "outage", "stuck", "refund", "scam", "cannot", "can't", "unable", "slow",
    "expired", "breach", "breached", "hijacked", "shattered", "corrupted", "vanished",
}

POSITIVE_WORDS = {
    "love", "loved", "great", "awesome", "good", "nice", "helpful", "appreciate",
    "thank", "thanks", "clean", "smooth", "pleased", "happy", "enjoy",
}

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or os.urandom(24).hex()
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["LOGIN_MAX_ATTEMPTS"] = 5
app.config["LOGIN_WINDOW_SECONDS"] = 15 * 60

_LOGIN_ATTEMPTS: dict[tuple[str, str], list[float]] = defaultdict(list)


def clear_login_attempts() -> None:
    _LOGIN_ATTEMPTS.clear()


def _client_ip() -> str:
    return (request.remote_addr or "local").strip()


def _prune_attempts(key: tuple[str, str], now_ts: float) -> list[float]:
    window = int(app.config.get("LOGIN_WINDOW_SECONDS", 900))
    recent = [ts for ts in _LOGIN_ATTEMPTS[key] if now_ts - ts < window]
    _LOGIN_ATTEMPTS[key] = recent
    return recent


def is_login_throttled(email_norm: str) -> bool:
    key = (_client_ip(), email_norm)
    recent = _prune_attempts(key, time.time())
    return len(recent) >= int(app.config.get("LOGIN_MAX_ATTEMPTS", 5))


def record_failed_login(email_norm: str) -> None:
    key = (_client_ip(), email_norm)
    now_ts = time.time()
    _prune_attempts(key, now_ts)
    _LOGIN_ATTEMPTS[key].append(now_ts)


def reset_failed_login(email_norm: str) -> None:
    _LOGIN_ATTEMPTS.pop((_client_ip(), email_norm), None)


def now_utc_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def detect_sentiment(text: str) -> str:
    tokens = set(re.findall(r"[a-z']+", text.lower()))
    neg_hits = len(tokens & NEGATIVE_WORDS) + (1 if "!" in text else 0)
    pos_hits = len(tokens & POSITIVE_WORDS)

    if neg_hits > pos_hits and neg_hits >= 1:
        return "Negative"
    if pos_hits > neg_hits and pos_hits >= 1:
        return "Positive"
    return "Neutral"


def response_time_sentence(priority: str) -> str:
    window = RESPONSE_TIME_MAP.get(priority, "12-24 hours")
    if window.startswith("within "):
        return f"We will respond {window}."
    return f"We will respond within {window}."


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _table_columns(conn: sqlite3.Connection, table_name: str) -> dict[str, sqlite3.Row]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {r["name"]: r for r in rows}


def _migrate_legacy_complaints_table(conn: sqlite3.Connection) -> None:
    cols = _table_columns(conn, "complaints_log")
    if not cols or ("severity" not in cols and "urgency" not in cols):
        return

    existing_names = set(cols.keys())
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        """
        CREATE TABLE complaints_log_migrated (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            ticket_id TEXT NOT NULL,
            complaint_text TEXT NOT NULL,
            complaint_type TEXT NOT NULL,
            customer_tier TEXT NOT NULL,
            priority TEXT NOT NULL,
            sentiment TEXT NOT NULL DEFAULT 'Neutral',
            sla_target TEXT NOT NULL,
            confidence REAL NOT NULL,
            needs_review INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Open',
            product_review TEXT NOT NULL DEFAULT '',
            service_rating INTEGER,
            rating_comment TEXT NOT NULL DEFAULT '',
            rated_at TEXT,
            admin_note TEXT NOT NULL DEFAULT '',
            customer_message TEXT NOT NULL DEFAULT '',
            cancel_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        """
    )

    copy_cols = [
        ("id", "id"),
        ("user_id", "user_id"),
        ("ticket_id", "ticket_id"),
        ("complaint_text", "complaint_text"),
        ("complaint_type", "complaint_type"),
        ("customer_tier", "customer_tier"),
        ("priority", "priority"),
        ("sentiment", "sentiment" if "sentiment" in existing_names else "'Neutral'"),
        ("sla_target", "sla_target"),
        ("confidence", "confidence"),
        ("needs_review", "needs_review" if "needs_review" in existing_names else "0"),
        ("status", "status" if "status" in existing_names else "'Open'"),
        ("product_review", "product_review" if "product_review" in existing_names else "''"),
        ("service_rating", "service_rating" if "service_rating" in existing_names else "NULL"),
        ("rating_comment", "rating_comment" if "rating_comment" in existing_names else "''"),
        ("rated_at", "rated_at" if "rated_at" in existing_names else "NULL"),
        ("admin_note", "admin_note" if "admin_note" in existing_names else "''"),
        ("customer_message", "customer_message" if "customer_message" in existing_names else "''"),
        ("cancel_reason", "cancel_reason" if "cancel_reason" in existing_names else "''"),
        ("created_at", "created_at"),
        ("updated_at", "updated_at" if "updated_at" in existing_names else "created_at"),
    ]
    dest_sql = ", ".join(dest for dest, _ in copy_cols)
    src_sql = ", ".join(src for _, src in copy_cols)
    conn.execute(f"INSERT INTO complaints_log_migrated ({dest_sql}) SELECT {src_sql} FROM complaints_log")
    conn.execute("DROP TABLE complaints_log")
    conn.execute("ALTER TABLE complaints_log_migrated RENAME TO complaints_log")
    conn.execute("PRAGMA foreign_keys = ON")


def init_db() -> None:
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'customer',
                created_at TEXT NOT NULL
            )
            """
        )
        user_cols = _table_columns(conn, "users")
        if "role" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'customer'")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS complaints_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                ticket_id TEXT NOT NULL,
                complaint_text TEXT NOT NULL,
                complaint_type TEXT NOT NULL,
                customer_tier TEXT NOT NULL,
                priority TEXT NOT NULL,
                sentiment TEXT NOT NULL DEFAULT 'Neutral',
                sla_target TEXT NOT NULL,
                confidence REAL NOT NULL,
                needs_review INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'Open',
                product_review TEXT NOT NULL DEFAULT '',
                service_rating INTEGER,
                rating_comment TEXT NOT NULL DEFAULT '',
                rated_at TEXT,
                admin_note TEXT NOT NULL DEFAULT '',
                customer_message TEXT NOT NULL DEFAULT '',
                cancel_reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """
        )

        _migrate_legacy_complaints_table(conn)

        ticket_cols = _table_columns(conn, "complaints_log")
        additive_ticket_columns = [
            ("sentiment", "TEXT NOT NULL DEFAULT 'Neutral'"),
            ("status", "TEXT NOT NULL DEFAULT 'Open'"),
            ("product_review", "TEXT NOT NULL DEFAULT ''"),
            ("service_rating", "INTEGER"),
            ("rating_comment", "TEXT NOT NULL DEFAULT ''"),
            ("rated_at", "TEXT"),
            ("admin_note", "TEXT NOT NULL DEFAULT ''"),
            ("customer_message", "TEXT NOT NULL DEFAULT ''"),
            ("cancel_reason", "TEXT NOT NULL DEFAULT ''"),
            ("updated_at", "TEXT"),
        ]
        for col_name, col_def in additive_ticket_columns:
            if col_name not in ticket_cols:
                conn.execute(f"ALTER TABLE complaints_log ADD COLUMN {col_name} {col_def}")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sent_emails (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                sender TEXT NOT NULL DEFAULT 'noreply@solvex.local',
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                html_body TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """
        )
        email_cols = _table_columns(conn, "sent_emails")
        if "sender" not in email_cols:
            conn.execute(
                "ALTER TABLE sent_emails ADD COLUMN sender TEXT NOT NULL DEFAULT 'noreply@solvex.local'"
            )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ticket_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id TEXT NOT NULL,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                from_status TEXT NOT NULL,
                to_status TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                timestamp TEXT NOT NULL
            )
            """
        )

    bootstrap_env_admin()


def bootstrap_env_admin() -> None:
    admin_email = (os.environ.get("ADMIN_EMAIL") or "").strip().lower()
    admin_password = os.environ.get("ADMIN_PASSWORD") or ""
    if not admin_email or not admin_password:
        return
    if not EMAIL_RE.match(admin_email) or len(admin_password) < MIN_ADMIN_PASSWORD_LEN:
        return

    with get_db() as conn:
        exists = conn.execute("SELECT id FROM users WHERE email = ?", (admin_email,)).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO users (name, email, password_hash, role, created_at)
                VALUES (?, ?, ?, 'admin', ?)
                """,
                ("SolveX Admin", admin_email, generate_password_hash(admin_password), now_utc_str()),
            )


def load_model():
    if os.path.exists(MODEL_PATH):
        return joblib.load(MODEL_PATH)
    return None


def load_metrics() -> dict:
    if os.path.exists(METRICS_PATH):
        with open(METRICS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


MODEL = load_model()
METRICS = load_metrics()


def parse_bool(value, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("true", "1", "yes"):
            return True
        if v in ("false", "0", "no"):
            return False
    return default


def require_json_dict():
    if not request.is_json:
        return None, "Request body must be valid JSON."
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, "Request body must be a JSON object."
    return data, None


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None

    with get_db() as conn:
        row = conn.execute(
            "SELECT id, name, email, role, created_at FROM users WHERE id = ?",
            (uid,),
        ).fetchone()
    if not row:
        session.clear()
        return None

    user = dict(row)
    if user["role"] == "admin":
        last_active = session.get("last_active")
        now_ts = time.time()
        if last_active is None or (now_ts - float(last_active)) > ADMIN_IDLE_TIMEOUT_SECONDS:
            session.clear()
            return None
        session["last_active"] = now_ts

    return user


def admin_required(view_func):
    @functools.wraps(view_func)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            return jsonify({"error": "Authentication required."}), 401
        if user.get("role") != "admin":
            return jsonify({"error": "Administrator access required."}), 403
        return view_func(*args, **kwargs)

    return wrapped


def record_email(user_id: int, recipient: str, subject: str, html_body: str) -> dict:
    now_iso = now_utc_str()
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO sent_emails (user_id, sender, recipient, subject, html_body, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, FROM_EMAIL, recipient, subject, html_body, now_iso),
        )
        email_id = cur.lastrowid
    return {
        "id": email_id,
        "sender": FROM_EMAIL,
        "recipient": recipient,
        "subject": subject,
        "html_body": html_body,
        "created_at": now_iso,
    }


def _email_wrapper(title: str, inner_html: str) -> str:
    return (
        "<div style='font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;"
        "background:#F9F7F7;color:#112D4E;padding:20px;'>"
        "<div style='max-width:600px;margin:0 auto;background:#FFFFFF;"
        "border:1px solid #DBE2EF;border-radius:10px;overflow:hidden;'>"
        "<div style='background:#112D4E;color:#FFFFFF;padding:16px 20px;'>"
        "<div style='font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:#DBE2EF;'>SolveX Support</div>"
        f"<h2 style='margin:4px 0 0;font-size:18px;color:#FFFFFF;'>{html.escape(title)}</h2>"
        "</div>"
        f"<div style='padding:20px;color:#112D4E;line-height:1.55;font-size:14px;'>{inner_html}</div>"
        "<div style='background:#DBE2EF;color:#112D4E;padding:12px 20px;font-size:12px;'>"
        f"From: SolveX &lt;{FROM_EMAIL}&gt; · Automated SolveX mailbox receipt"
        "</div></div></div>"
    )


def build_signin_receipt(name: str, email: str) -> tuple[str, str]:
    safe_name = html.escape(name)
    safe_email = html.escape(email)
    subject = "SolveX - Sign-In Confirmation Receipt"
    inner = (
        f"<p>Hello <strong>{safe_name}</strong> ({safe_email}),</p>"
        "<p>Your sign-in to SolveX was confirmed and your session is active.</p>"
    )
    return subject, _email_wrapper("Sign-In Confirmed", inner)


def build_ticket_receipt(name: str, email: str, ticket: dict) -> tuple[str, str]:
    safe_name = html.escape(name)
    safe_email = html.escape(email)
    safe_ticket = html.escape(ticket["ticket_id"])
    safe_priority = html.escape(ticket["priority"])
    safe_sentiment = html.escape(ticket["sentiment"])
    safe_type = html.escape(ticket["complaint_type"])
    safe_text = html.escape(ticket["complaint_text"])
    safe_review = html.escape(ticket.get("product_review") or "")
    resp_sentence = html.escape(response_time_sentence(ticket["priority"]))

    review_block = ""
    if safe_review:
        review_block = (
            "<div style='margin-top:12px;padding:12px;background:#DBE2EF;border-radius:8px;'>"
            f"<strong>Product Review:</strong><br/>{safe_review}</div>"
        )

    subject = f"SolveX - Ticket {safe_ticket} [{safe_priority} Priority]"
    inner = (
        f"<p>Hello <strong>{safe_name}</strong> ({safe_email}),</p>"
        f"<p>We received your complaint under ticket <strong style='font-family:monospace;'>{safe_ticket}</strong>.</p>"
        f"<p><strong>Priority: {safe_priority}. {resp_sentence}</strong></p>"
        f"<p><strong>Category:</strong> {safe_type}<br/>"
        f"<strong>Customer Tone:</strong> {safe_sentiment}</p>"
        f"<p><strong>Complaint Details:</strong><br/>{safe_text}</p>"
        f"{review_block}"
    )
    return subject, _email_wrapper(f"Complaint Receipt ({safe_ticket})", inner)


def build_status_change_email(
    name: str,
    ticket_id: str,
    new_status: str,
    priority: str,
    customer_message: str = "",
    cancel_reason: str = "",
) -> tuple[str, str]:
    friendly = CUSTOMER_STATUS_LABELS.get(new_status, new_status)
    safe_name = html.escape(name)
    safe_ticket = html.escape(ticket_id)
    safe_friendly = html.escape(friendly)
    safe_priority = html.escape(priority)
    resp_sentence = html.escape(response_time_sentence(priority))

    extra = ""
    if customer_message:
        extra += (
            "<div style='margin-top:12px;padding:12px;background:#DBE2EF;border-radius:8px;'>"
            f"<strong>Message from our team:</strong><br/>{html.escape(customer_message)}</div>"
        )
    if cancel_reason:
        extra += (
            "<div style='margin-top:12px;padding:12px;background:#F9F7F7;border:1px solid #DBE2EF;border-radius:8px;'>"
            f"<strong>Cancellation reason:</strong><br/>{html.escape(cancel_reason)}</div>"
        )

    subject = f"Your SolveX ticket {safe_ticket} is now {safe_friendly}"
    inner = (
        f"<p>Hello <strong>{safe_name}</strong>,</p>"
        f"<p>Your SolveX ticket <strong style='font-family:monospace;'>{safe_ticket}</strong> "
        f"is now <strong>{safe_friendly}</strong>.</p>"
        f"<p><strong>Priority: {safe_priority}. {resp_sentence}</strong></p>"
        f"{extra}"
    )
    return subject, _email_wrapper(f"Ticket Update ({safe_ticket})", inner)


def log_ticket_event(
    conn: sqlite3.Connection,
    ticket_id: str,
    actor: str,
    action: str,
    from_status: str,
    to_status: str,
    note: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO ticket_events (ticket_id, actor, action, from_status, to_status, note, timestamp)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (ticket_id, actor, action, from_status, to_status, note, now_utc_str()),
    )


def validate_register_payload(data):
    name = data.get("name")
    email = data.get("email")
    password = data.get("password")

    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        return None, "Name must be a non-empty string up to 80 characters."
    if not isinstance(email, str) or not EMAIL_RE.match(email.strip()) or len(email.strip()) > 120:
        return None, "Please enter a valid email address."
    if not isinstance(password, str) or len(password) < 6 or len(password) > 128:
        return None, "Password must be between 6 and 128 characters."

    return {
        "name": name.strip(),
        "email": email.strip().lower(),
        "password_hash": generate_password_hash(password),
    }, None


def validate_complaint_payload(data):
    text = data.get("text") if "text" in data else data.get("complaint_text")
    if not isinstance(text, str) or not text.strip():
        return None, "Complaint text is required."
    text = text.strip()
    if len(text) > 2000:
        return None, "Complaint text must be 2,000 characters or fewer."

    ctype = data.get("complaint_type", "General Inquiry")
    tier = data.get("customer_tier", "Standard")
    product_review = data.get("product_review", "")

    if not isinstance(ctype, str) or ctype not in ALLOWED_TYPES:
        return None, "Invalid complaint category."
    if not isinstance(tier, str) or tier not in ALLOWED_TIERS:
        return None, "Invalid customer tier."
    if product_review is None:
        product_review = ""
    if not isinstance(product_review, str):
        return None, "Product review must be text."
    product_review = product_review.strip()
    if len(product_review) > 500:
        return None, "Product review must be 500 characters or fewer."

    return {
        "Complaint_Text": text,
        "Complaint_Type": ctype,
        "Customer_Tier": tier,
        "Product_Review": product_review,
        "file_ticket": parse_bool(data.get("file_ticket"), default=True),
    }, None


def find_ticket_row(conn: sqlite3.Connection, ticket_ref: str):
    if ticket_ref.isdigit():
        return conn.execute(
            """
            SELECT c.*, u.name AS customer_name, u.email AS customer_email
            FROM complaints_log c
            JOIN users u ON u.id = c.user_id
            WHERE c.id = ?
            """,
            (int(ticket_ref),),
        ).fetchone()
    return conn.execute(
        """
        SELECT c.*, u.name AS customer_name, u.email AS customer_email
        FROM complaints_log c
        JOIN users u ON u.id = c.user_id
        WHERE c.ticket_id = ?
        """,
        (ticket_ref.strip().upper(),),
    ).fetchone()


def serialize_customer_ticket(row: sqlite3.Row) -> dict:
    d = dict(row)
    status = d.get("status") or "Open"
    return {
        "id": d["id"],
        "ticket_id": d["ticket_id"],
        "complaint_text": d["complaint_text"],
        "complaint_type": d["complaint_type"],
        "customer_tier": d["customer_tier"],
        "priority": d["priority"],
        "sentiment": d.get("sentiment") or "Neutral",
        "expected_response": d["sla_target"],
        "confidence": d["confidence"],
        "needs_review": bool(d["needs_review"]),
        "status": status,
        "status_label": CUSTOMER_STATUS_LABELS.get(status, status),
        "product_review": d.get("product_review") or "",
        "service_rating": d.get("service_rating"),
        "rating_comment": d.get("rating_comment") or "",
        "rated_at": d.get("rated_at"),
        "customer_message": d.get("customer_message") or "",
        "cancel_reason": d.get("cancel_reason") or "",
        "created_at": d["created_at"],
        "updated_at": d.get("updated_at") or d["created_at"],
    }


def serialize_admin_ticket(row: sqlite3.Row) -> dict:
    d = serialize_customer_ticket(row)
    raw = dict(row)
    d["customer_name"] = raw.get("customer_name", "")
    d["customer_email"] = raw.get("customer_email", "")
    d["admin_note"] = raw.get("admin_note") or ""
    return d


def sanitize_csv_cell(value) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _build_admin_tickets_query(args):
    where = ["1=1"]
    params: list = []

    q = (args.get("q") or "").strip()
    if q:
        like = f"%{q}%"
        where.append("(c.ticket_id LIKE ? OR u.email LIKE ? OR c.complaint_text LIKE ?)")
        params.extend([like, like, like])

    status = (args.get("status") or "").strip()
    if status and status in ALLOWED_STATUSES:
        where.append("c.status = ?")
        params.append(status)

    priority = (args.get("priority") or "").strip()
    if priority and priority in ALLOWED_PRIORITIES:
        where.append("c.priority = ?")
        params.append(priority)

    category = (args.get("category") or "").strip()
    if category and category in ALLOWED_TYPES:
        where.append("c.complaint_type = ?")
        params.append(category)

    rating = (args.get("rating") or "").strip().lower()
    if rating == "rated":
        where.append("c.service_rating IS NOT NULL")
    elif rating == "unrated":
        where.append("c.service_rating IS NULL")
    elif rating in {"1", "2", "3", "4", "5"}:
        where.append("c.service_rating = ?")
        params.append(int(rating))

    sort = (args.get("sort") or "newest").strip().lower()
    order_map = {
        "newest": "c.id DESC",
        "oldest": "c.id ASC",
        "priority": "CASE c.priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END ASC, c.id DESC",
        "rating": "CASE WHEN c.service_rating IS NULL THEN 1 ELSE 0 END ASC, c.service_rating DESC, c.id DESC",
        "status": "c.status ASC, c.id DESC",
    }
    order_sql = order_map.get(sort, "c.id DESC")
    return " AND ".join(where), params, order_sql


@app.errorhandler(400)
def handle_400(err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Bad request."}), 400
    return err


@app.errorhandler(404)
def handle_404(err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Resource not found."}), 404
    return err


@app.errorhandler(405)
def handle_405(err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Method not allowed."}), 405
    return err


@app.errorhandler(500)
def handle_500(err):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Internal server error."}), 500
    return err


@app.route("/")
def index():
    if os.path.exists(HTML_PATH):
        return send_from_directory(BASE_DIR, "index.html")
    return jsonify({"status": "ok", "app": "SolveX"}), 200


@app.route("/api/health", methods=["GET"])
def api_health():
    return jsonify(
        {
            "status": "ok",
            "app": "SolveX",
            "model_loaded": MODEL is not None,
            "metrics": METRICS,
        }
    ), 200


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    user = current_user()
    if not user:
        return jsonify({"authenticated": False, "user": None}), 200
    return jsonify({"authenticated": True, "user": user}), 200


@app.route("/api/auth/register", methods=["POST"])
def auth_register():
    data, err = require_json_dict()
    if err:
        return jsonify({"error": err}), 400

    clean, err = validate_register_payload(data)
    if err:
        return jsonify({"error": err}), 400

    now_iso = now_utc_str()
    try:
        with get_db() as conn:
            cur = conn.execute(
                """
                INSERT INTO users (name, email, password_hash, role, created_at)
                VALUES (?, ?, ?, 'customer', ?)
                """,
                (clean["name"], clean["email"], clean["password_hash"], now_iso),
            )
            user_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return jsonify({"error": "An account with this email already exists."}), 409

    session.clear()
    session["user_id"] = user_id
    return jsonify(
        {
            "user": {
                "id": user_id,
                "name": clean["name"],
                "email": clean["email"],
                "role": "customer",
                "created_at": now_iso,
            }
        }
    ), 201


def _handle_role_login(expected_role: str):
    data, err = require_json_dict()
    if err:
        return jsonify({"error": err}), 400

    email = data.get("email")
    password = data.get("password")
    if not isinstance(email, str) or not isinstance(password, str) or not email.strip():
        return jsonify({"error": "Email and password are required."}), 400

    email_norm = email.strip().lower()
    if is_login_throttled(email_norm):
        return jsonify({"error": "Too many failed sign-in attempts. Please wait and try again."}), 429

    with get_db() as conn:
        row = conn.execute(
            "SELECT id, name, email, password_hash, role, created_at FROM users WHERE email = ?",
            (email_norm,),
        ).fetchone()

    generic_err = "Invalid email or password."
    if not row or row["role"] != expected_role or not check_password_hash(row["password_hash"], password):
        record_failed_login(email_norm)
        return jsonify({"error": generic_err}), 401

    reset_failed_login(email_norm)
    session.clear()
    session["user_id"] = row["id"]
    if expected_role == "admin":
        session["last_active"] = time.time()

    email_receipt = None
    if expected_role == "customer":
        subj, body = build_signin_receipt(row["name"], row["email"])
        email_receipt = record_email(row["id"], row["email"], subj, body)

    return jsonify(
        {
            "user": {
                "id": row["id"],
                "name": row["name"],
                "email": row["email"],
                "role": row["role"],
                "created_at": row["created_at"],
            },
            "email_receipt": email_receipt,
        }
    ), 200


@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    return _handle_role_login("customer")


@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    return _handle_role_login("admin")


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    session.clear()
    return jsonify({"ok": True}), 200


@app.route("/api/predict", methods=["POST"])
def predict():
    user = current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401

    if MODEL is None:
        return jsonify({"error": "Trained model not found. Run train_model.py first."}), 503

    data, err = require_json_dict()
    if err:
        return jsonify({"error": err}), 400

    clean, err = validate_complaint_payload(data)
    if err:
        return jsonify({"error": err}), 400

    row_df = pd.DataFrame(
        [
            {
                "Complaint_Text": clean["Complaint_Text"],
                "Complaint_Type": clean["Complaint_Type"],
                "Customer_Tier": clean["Customer_Tier"],
            }
        ]
    )

    if hasattr(MODEL, "predict_proba"):
        probs = MODEL.predict_proba(row_df)[0]
        classes = list(MODEL.classes_)
        best_idx = int(probs.argmax())
        priority = classes[best_idx]
        confidence = round(float(probs[best_idx]), 4)
        prob_map = {cls: round(float(p), 4) for cls, p in zip(classes, probs)}
    else:
        priority = str(MODEL.predict(row_df)[0])
        confidence = 1.0
        prob_map = {priority: 1.0}

    sentiment = detect_sentiment(clean["Complaint_Text"])
    needs_review = confidence < 0.60
    expected_resp = RESPONSE_TIME_MAP.get(priority, "12-24 hours")
    now_iso = now_utc_str()

    ticket_payload = None
    email_receipt = None

    if clean["file_ticket"]:
        with get_db() as conn:
            cur = conn.execute(
                """
                INSERT INTO complaints_log (
                    user_id, ticket_id, complaint_text, complaint_type,
                    customer_tier, priority, sentiment, sla_target,
                    confidence, needs_review, status, product_review,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Open', ?, ?, ?)
                """,
                (
                    user["id"],
                    "PENDING",
                    clean["Complaint_Text"],
                    clean["Complaint_Type"],
                    clean["Customer_Tier"],
                    priority,
                    sentiment,
                    expected_resp,
                    confidence,
                    1 if needs_review else 0,
                    clean["Product_Review"],
                    now_iso,
                    now_iso,
                ),
            )
            row_id = cur.lastrowid
            ticket_id = f"TKT-{1000 + row_id}"
            conn.execute(
                "UPDATE complaints_log SET ticket_id = ? WHERE id = ?",
                (ticket_id, row_id),
            )
            log_ticket_event(conn, ticket_id, user["email"], "created", "New", "Open", "Complaint filed")
            saved_row = find_ticket_row(conn, str(row_id))

        ticket_payload = serialize_customer_ticket(saved_row)
        subj, body = build_ticket_receipt(user["name"], user["email"], ticket_payload)
        email_receipt = record_email(user["id"], user["email"], subj, body)

    return jsonify(
        {
            "priority": priority,
            "sentiment": sentiment,
            "confidence": confidence,
            "probabilities": prob_map,
            "expected_response": expected_resp,
            "needs_review": needs_review,
            "ticket": ticket_payload,
            "email_receipt": email_receipt,
        }
    ), 200


@app.route("/api/tickets", methods=["GET"])
def list_tickets():
    user = current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401

    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT c.*, u.name AS customer_name, u.email AS customer_email
            FROM complaints_log c
            JOIN users u ON u.id = c.user_id
            WHERE c.user_id = ?
            ORDER BY c.id DESC
            LIMIT 100
            """,
            (user["id"],),
        ).fetchall()

    return jsonify({"tickets": [serialize_customer_ticket(r) for r in rows]}), 200


@app.route("/api/tickets/<ticket_ref>/rating", methods=["POST"])
def rate_ticket(ticket_ref: str):
    user = current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401

    data, err = require_json_dict()
    if err:
        return jsonify({"error": err}), 400

    rating = data.get("rating")
    if isinstance(rating, bool) or not isinstance(rating, int) or not (1 <= rating <= 5):
        return jsonify({"error": "Rating must be an integer between 1 and 5."}), 400

    comment = data.get("comment", "")
    if comment is None:
        comment = ""
    if not isinstance(comment, str):
        return jsonify({"error": "Comment must be text."}), 400
    comment = comment.strip()
    if len(comment) > 300:
        return jsonify({"error": "Comment must be 300 characters or fewer."}), 400

    with get_db() as conn:
        row = find_ticket_row(conn, ticket_ref)
        if not row:
            return jsonify({"error": "Ticket not found."}), 404
        if row["user_id"] != user["id"]:
            return jsonify({"error": "You can only rate your own tickets."}), 403
        if row["service_rating"] is not None:
            return jsonify({"error": "This ticket has already been rated."}), 409

        now_iso = now_utc_str()
        conn.execute(
            """
            UPDATE complaints_log
            SET service_rating = ?, rating_comment = ?, rated_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (rating, comment, now_iso, now_iso, row["id"]),
        )
        updated = find_ticket_row(conn, str(row["id"]))

    return jsonify({"ticket": serialize_customer_ticket(updated)}), 200


@app.route("/api/tickets/<ticket_ref>/cancel", methods=["POST"])
def customer_cancel_ticket(ticket_ref: str):
    user = current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401

    data, err = require_json_dict()
    if err:
        return jsonify({"error": err}), 400

    reason = data.get("reason", "")
    if not isinstance(reason, str) or not (3 <= len(reason.strip()) <= 300):
        return jsonify({"error": "Cancellation reason must be between 3 and 300 characters."}), 400
    reason = reason.strip()

    with get_db() as conn:
        row = find_ticket_row(conn, ticket_ref)
        if not row:
            return jsonify({"error": "Ticket not found."}), 404
        if row["user_id"] != user["id"]:
            return jsonify({"error": "You can only cancel your own tickets."}), 403
        if row["status"] != "Open":
            return jsonify({"error": "Only tickets that are still Received can be cancelled."}), 400

        now_iso = now_utc_str()
        conn.execute(
            """
            UPDATE complaints_log
            SET status = 'Cancelled', cancel_reason = ?, updated_at = ?
            WHERE id = ?
            """,
            (reason, now_iso, row["id"]),
        )
        log_ticket_event(
            conn,
            row["ticket_id"],
            user["email"],
            "customer_cancel",
            row["status"],
            "Cancelled",
            reason,
        )
        updated = find_ticket_row(conn, str(row["id"]))

    subj, body = build_status_change_email(
        updated["customer_name"],
        updated["ticket_id"],
        "Cancelled",
        updated["priority"],
        cancel_reason=reason,
    )
    email_receipt = record_email(updated["user_id"], updated["customer_email"], subj, body)
    return jsonify({"ticket": serialize_customer_ticket(updated), "email_receipt": email_receipt}), 200


@app.route("/api/emails", methods=["GET"])
def list_emails():
    user = current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401

    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, sender, recipient, subject, html_body, created_at
            FROM sent_emails
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 100
            """,
            (user["id"],),
        ).fetchall()

    return jsonify({"emails": [dict(r) for r in rows]}), 200


@app.route("/api/analytics", methods=["GET"])
def analytics():
    user = current_user()
    if not user:
        return jsonify({"error": "Authentication required."}), 401

    if not os.path.exists(CSV_PATH):
        return jsonify({"error": "complaints.csv not found."}), 404

    df = pd.read_csv(CSV_PATH)
    priority_counts = df["Priority"].value_counts().to_dict() if "Priority" in df.columns else {}
    type_counts = (
        df["Complaint_Type"].value_counts().to_dict() if "Complaint_Type" in df.columns else {}
    )
    return jsonify(
        {
            "total_rows": int(len(df)),
            "priority_counts": priority_counts,
            "type_counts": type_counts,
            "metrics": METRICS,
        }
    ), 200


@app.route("/api/admin/dashboard", methods=["GET"])
@admin_required
def admin_dashboard():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT status, priority, service_rating, created_at FROM complaints_log"
        ).fetchall()

    total = len(rows)
    by_status = {s: 0 for s in ["Open", "In Progress", "Escalated", "Resolved", "Cancelled"]}
    by_priority = {"High": 0, "Medium": 0, "Low": 0}
    rating_dist = {str(i): 0 for i in range(1, 6)}
    ratings_list = []
    high_open = 0

    today = datetime.now(timezone.utc).date()
    day_keys = [(today - timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(13, -1, -1)]
    daily_counts = {d: 0 for d in day_keys}

    for r in rows:
        st = r["status"] or "Open"
        pr = r["priority"] or "Medium"
        by_status[st] = by_status.get(st, 0) + 1
        by_priority[pr] = by_priority.get(pr, 0) + 1

        if pr == "High" and st in ("Open", "In Progress", "Escalated"):
            high_open += 1

        if r["service_rating"] is not None:
            rv = int(r["service_rating"])
            if 1 <= rv <= 5:
                rating_dist[str(rv)] += 1
                ratings_list.append(rv)

        day_str = (r["created_at"] or "")[:10]
        if day_str in daily_counts:
            daily_counts[day_str] += 1

    avg_rating = round(sum(ratings_list) / len(ratings_list), 2) if ratings_list else None

    return jsonify(
        {
            "kpis": {
                "total": total,
                "open": by_status["Open"],
                "high_priority_open": high_open,
                "escalated": by_status["Escalated"],
                "resolved": by_status["Resolved"],
                "avg_rating": avg_rating,
                "rating_count": len(ratings_list),
            },
            "charts": {
                "by_status": by_status,
                "by_priority": by_priority,
                "rating_distribution": rating_dist,
                "daily_14d": [{"date": d, "count": daily_counts[d]} for d in day_keys],
            },
        }
    ), 200


@app.route("/api/admin/tickets", methods=["GET"])
@admin_required
def admin_list_tickets():
    where_sql, params, order_sql = _build_admin_tickets_query(request.args)

    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    try:
        per_page = max(1, min(50, int(request.args.get("per_page", 10))))
    except ValueError:
        per_page = 10

    offset = (page - 1) * per_page

    with get_db() as conn:
        total = conn.execute(
            f"""
            SELECT COUNT(*) AS cnt
            FROM complaints_log c
            JOIN users u ON u.id = c.user_id
            WHERE {where_sql}
            """,
            params,
        ).fetchone()["cnt"]

        rows = conn.execute(
            f"""
            SELECT c.*, u.name AS customer_name, u.email AS customer_email
            FROM complaints_log c
            JOIN users u ON u.id = c.user_id
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            params + [per_page, offset],
        ).fetchall()

    total_pages = max(1, (total + per_page - 1) // per_page)
    return jsonify(
        {
            "tickets": [serialize_admin_ticket(r) for r in rows],
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
        }
    ), 200


@app.route("/api/admin/tickets/export", methods=["GET"])
@admin_required
def admin_export_tickets():
    where_sql, params, order_sql = _build_admin_tickets_query(request.args)

    with get_db() as conn:
        rows = conn.execute(
            f"""
            SELECT c.*, u.name AS customer_name, u.email AS customer_email
            FROM complaints_log c
            JOIN users u ON u.id = c.user_id
            WHERE {where_sql}
            ORDER BY {order_sql}
            """,
            params,
        ).fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Ticket ID",
            "Status",
            "Priority",
            "Expected Response",
            "Category",
            "Customer Name",
            "Customer Email",
            "Customer Tier",
            "Sentiment",
            "Confidence",
            "Complaint Text",
            "Product Review",
            "Service Rating",
            "Rating Comment",
            "Internal Note",
            "Cancel Reason",
            "Created At",
        ]
    )

    for r in rows:
        t = serialize_admin_ticket(r)
        writer.writerow(
            [
                sanitize_csv_cell(t["ticket_id"]),
                sanitize_csv_cell(t["status"]),
                sanitize_csv_cell(t["priority"]),
                sanitize_csv_cell(t["expected_response"]),
                sanitize_csv_cell(t["complaint_type"]),
                sanitize_csv_cell(t["customer_name"]),
                sanitize_csv_cell(t["customer_email"]),
                sanitize_csv_cell(t["customer_tier"]),
                sanitize_csv_cell(t["sentiment"]),
                sanitize_csv_cell(f"{t['confidence'] * 100:.1f}%"),
                sanitize_csv_cell(t["complaint_text"]),
                sanitize_csv_cell(t["product_review"]),
                sanitize_csv_cell(t["service_rating"] if t["service_rating"] is not None else ""),
                sanitize_csv_cell(t["rating_comment"]),
                sanitize_csv_cell(t["admin_note"]),
                sanitize_csv_cell(t["cancel_reason"]),
                sanitize_csv_cell(t["created_at"]),
            ]
        )

    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=solvex_tickets.csv"},
    )


@app.route("/api/admin/tickets/<ticket_ref>", methods=["GET"])
@admin_required
def admin_ticket_detail(ticket_ref: str):
    with get_db() as conn:
        row = find_ticket_row(conn, ticket_ref)
        if not row:
            return jsonify({"error": "Ticket not found."}), 404
        events = conn.execute(
            """
            SELECT id, ticket_id, actor, action, from_status, to_status, note, timestamp
            FROM ticket_events
            WHERE ticket_id = ?
            ORDER BY id ASC
            """,
            (row["ticket_id"],),
        ).fetchall()

    return jsonify(
        {
            "ticket": serialize_admin_ticket(row),
            "events": [dict(e) for e in events],
        }
    ), 200


@app.route("/api/admin/tickets/<ticket_ref>/action", methods=["POST"])
@admin_required
def admin_ticket_action(ticket_ref: str):
    admin = current_user()
    data, err = require_json_dict()
    if err:
        return jsonify({"error": err}), 400

    action = data.get("action")
    if not isinstance(action, str) or action not in ALLOWED_TRANSITIONS:
        return jsonify({"error": "Invalid action. Use accept, escalate, resolve, or cancel."}), 400

    admin_note = data.get("admin_note", "")
    customer_message = data.get("customer_message", "")
    reason = data.get("reason", "")

    if admin_note is None:
        admin_note = ""
    if customer_message is None:
        customer_message = ""
    if reason is None:
        reason = ""

    if not isinstance(admin_note, str) or len(admin_note.strip()) > 500:
        return jsonify({"error": "Internal note must be text up to 500 characters."}), 400
    if not isinstance(customer_message, str) or len(customer_message.strip()) > 500:
        return jsonify({"error": "Customer message must be text up to 500 characters."}), 400

    admin_note = admin_note.strip()
    customer_message = customer_message.strip()

    if action == "cancel":
        if not isinstance(reason, str) or not (3 <= len(reason.strip()) <= 300):
            return jsonify({"error": "Cancel reason is required (3 to 300 characters)."}), 400
        reason = reason.strip()
    else:
        reason = ""

    allowed_from, target_status = ALLOWED_TRANSITIONS[action]

    with get_db() as conn:
        row = find_ticket_row(conn, ticket_ref)
        if not row:
            return jsonify({"error": "Ticket not found."}), 404

        from_status = row["status"] or "Open"
        if from_status in ("Resolved", "Cancelled"):
            return jsonify({"error": f"Ticket is already {from_status} and cannot be changed."}), 400
        if from_status not in allowed_from:
            return jsonify(
                {"error": f"Cannot '{action}' a ticket currently in '{from_status}' status."}
            ), 400

        new_priority = row["priority"]
        new_resp_time = row["sla_target"]
        if action == "escalate":
            new_priority = PRIORITY_UPGRADE.get(row["priority"], "High")
            new_resp_time = RESPONSE_TIME_MAP.get(new_priority, "within 2 hours")

        now_iso = now_utc_str()
        combined_note = admin_note if admin_note else (row["admin_note"] or "")
        combined_msg = customer_message if customer_message else (row["customer_message"] or "")
        cancel_val = reason if action == "cancel" else (row["cancel_reason"] or "")

        conn.execute(
            """
            UPDATE complaints_log
            SET status = ?, priority = ?, sla_target = ?, admin_note = ?,
                customer_message = ?, cancel_reason = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                target_status,
                new_priority,
                new_resp_time,
                combined_note,
                combined_msg,
                cancel_val,
                now_iso,
                row["id"],
            ),
        )

        event_note_parts = []
        if action == "escalate" and new_priority != row["priority"]:
            event_note_parts.append(f"Priority raised {row['priority']} -> {new_priority}")
        if reason:
            event_note_parts.append(f"Reason: {reason}")
        if admin_note:
            event_note_parts.append(admin_note)
        event_note = " | ".join(event_note_parts)

        log_ticket_event(
            conn,
            row["ticket_id"],
            admin["email"],
            action,
            from_status,
            target_status,
            event_note,
        )
        updated = find_ticket_row(conn, str(row["id"]))
        events = conn.execute(
            """
            SELECT id, ticket_id, actor, action, from_status, to_status, note, timestamp
            FROM ticket_events
            WHERE ticket_id = ?
            ORDER BY id ASC
            """,
            (row["ticket_id"],),
        ).fetchall()

    subj, body = build_status_change_email(
        updated["customer_name"],
        updated["ticket_id"],
        target_status,
        updated["priority"],
        customer_message=customer_message,
        cancel_reason=reason,
    )
    record_email(updated["user_id"], updated["customer_email"], subj, body)

    return jsonify(
        {
            "ticket": serialize_admin_ticket(updated),
            "events": [dict(e) for e in events],
        }
    ), 200


@app.route("/api/admin/ratings", methods=["GET"])
@admin_required
def admin_ratings():
    star_filter = (request.args.get("rating") or "").strip()
    q = (request.args.get("q") or "").strip()

    with get_db() as conn:
        all_rated = conn.execute(
            "SELECT service_rating FROM complaints_log WHERE service_rating IS NOT NULL"
        ).fetchall()

        where = ["c.service_rating IS NOT NULL"]
        params: list = []
        if star_filter in {"1", "2", "3", "4", "5"}:
            where.append("c.service_rating = ?")
            params.append(int(star_filter))
        if q:
            like = f"%{q}%"
            where.append("(c.ticket_id LIKE ? OR u.email LIKE ? OR c.rating_comment LIKE ?)")
            params.extend([like, like, like])

        rows = conn.execute(
            f"""
            SELECT c.id, c.ticket_id, c.service_rating, c.rating_comment, c.rated_at,
                   c.priority, c.status, c.complaint_type, u.name AS customer_name, u.email AS customer_email
            FROM complaints_log c
            JOIN users u ON u.id = c.user_id
            WHERE {' AND '.join(where)}
            ORDER BY c.rated_at DESC, c.id DESC
            LIMIT 200
            """,
            params,
        ).fetchall()

    dist = {str(i): 0 for i in range(1, 6)}
    vals = []
    for r in all_rated:
        rv = int(r["service_rating"])
        if 1 <= rv <= 5:
            dist[str(rv)] += 1
            vals.append(rv)

    avg = round(sum(vals) / len(vals), 2) if vals else None
    return jsonify(
        {
            "average_rating": avg,
            "total_ratings": len(vals),
            "distribution": dist,
            "ratings": [dict(r) for r in rows],
        }
    ), 200


@app.route("/api/admin/activity", methods=["GET"])
@admin_required
def admin_activity():
    action = (request.args.get("action") or "").strip()
    q = (request.args.get("q") or "").strip()

    where = ["1=1"]
    params: list = []
    if action:
        where.append("action = ?")
        params.append(action)
    if q:
        like = f"%{q}%"
        where.append("(ticket_id LIKE ? OR actor LIKE ? OR note LIKE ?)")
        params.extend([like, like, like])

    with get_db() as conn:
        rows = conn.execute(
            f"""
            SELECT id, ticket_id, actor, action, from_status, to_status, note, timestamp
            FROM ticket_events
            WHERE {' AND '.join(where)}
            ORDER BY id DESC
            LIMIT 200
            """,
            params,
        ).fetchall()

    return jsonify({"events": [dict(r) for r in rows]}), 200


init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)