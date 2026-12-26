import base64
import os
import hashlib
import hmac
import json
import time
import shutil
import sqlite3
import tempfile
import threading
import re
import secrets
import urllib.request
from urllib.parse import urlsplit
from flask import Flask, jsonify, request, redirect, url_for
from datetime import datetime, timedelta, timezone as dt_timezone
from dotenv import load_dotenv
import razorpay
from google.oauth2 import id_token, service_account
from google.auth.transport import requests as google_requests
from google.auth.transport.requests import AuthorizedSession
from twilio.rest import Client
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid
from pywebpush import webpush, WebPushException
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps

load_dotenv(override=True)

app = Flask(__name__)

# This value was once the fallback in this public repository, so it must never sign logins.
LEAKED_SECRET_KEY = 'dhwani-dance-school-secret-key-123'
MIN_SECRET_KEY_LENGTH = 24


def load_secret_key():
    """Return the key that signs login cookies. It must never be guessable from the code."""
    value = os.getenv('FLASK_SECRET_KEY', '').strip()
    if len(value) >= MIN_SECRET_KEY_LENGTH and value != LEAKED_SECRET_KEY:
        return value
    # Derive a key from another private setting, so every worker and restart gets the same one.
    value = os.getenv('RAZORPAY_KEY_SECRET', '').strip()
    if len(value) >= 16 and 'mock' not in value.lower():
        print('FLASK_SECRET_KEY is missing or weak; using a key derived from RAZORPAY_KEY_SECRET.')
        return hmac.new(value.encode('utf-8'), b'dhwani-login-cookie-v1', hashlib.sha256).hexdigest()
    print('FLASK_SECRET_KEY is missing or weak; using a random key. Logins end when the server restarts.')
    return secrets.token_hex(32)


app.secret_key = load_secret_key()
if os.getenv('FLASK_ENV', 'production') != 'development':
    app.config['SESSION_COOKIE_SAMESITE'] = 'None'
    app.config['SESSION_COOKIE_SECURE'] = True
    app.config['REMEMBER_COOKIE_SAMESITE'] = 'None'
    app.config['REMEMBER_COOKIE_SECURE'] = True
app.config['SESSION_PERMANENT'] = True

# Admin and Trainer email lists for dynamic login role mapping
# The school's owners. They get full admin rights when Google confirms their email address.
OWNER_EMAILS = ('artist.shripallavi@gmail.com', 'eshriee@gmail.com')
ADMIN_EMAILS = [e.strip() for e in os.getenv('ADMIN_EMAILS', 'admin@dhwanidanceschool.com').split(',') if e.strip()]
TRAINER_EMAILS = [e.strip() for e in os.getenv('TRAINER_EMAILS', 'trainer@dhwanidanceschool.com').split(',') if e.strip()]

# Flask-Login Configuration
login_manager = LoginManager()
login_manager.init_app(app)

class User(UserMixin):
    def __init__(self, id, name, email, role, avatar_url=None, status='active', is_super_admin=0):
        self.id = id
        self.name = name
        self.email = email
        self.role = role
        self.avatar_url = avatar_url
        self.status = status
        self.is_super_admin = is_super_admin

    def get_id(self):
        # Marking admin logins separately ends any older login when an account becomes an admin.
        return f'{self.id}:admin' if self.role == 'admin' else str(self.id)

@login_manager.user_loader
def load_user(session_id):
    user_id, _, marker = str(session_id).partition(':')
    conn = get_db_connection()
    user_row = conn.execute('SELECT id, name, email, role, avatar_url, status, is_super_admin FROM users WHERE id = ?', (user_id,)).fetchone()
    conn.close()
    if user_row:
        # Check if column values exist in DB dictionary record
        status = user_row['status'] if 'status' in user_row.keys() else 'active'
        is_sa = user_row['is_super_admin'] if 'is_super_admin' in user_row.keys() else 0
        user = User(user_row['id'], user_row['name'], user_row['email'], user_row['role'], user_row['avatar_url'], status, is_sa)
        if (marker == 'admin') == (user.role == 'admin'):
            return user
    return None

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return jsonify({'error': 'Authentication required'}), 401
            if current_user.role not in roles:
                return jsonify({'error': 'Access denied: insufficient privileges'}), 403
            if getattr(current_user, 'status', 'active') == 'suspended':
                return jsonify({'error': 'Your user profile has been suspended'}), 403
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def approved_trainer_required(f):
    """Allow admins and trainers an admin has approved. Anyone can sign up as a trainer."""
    @wraps(f)
    @role_required('trainer', 'admin')
    def decorated_function(*args, **kwargs):
        if current_user.role != 'admin':
            conn = get_db_connection()
            try:
                row = conn.execute('SELECT verification_status FROM trainer_profiles WHERE user_id = ?', (current_user.id,)).fetchone()
            finally:
                conn.close()
            if not row or row['verification_status'] != 'approved':
                return jsonify({'error': 'Your trainer account is waiting for admin approval.'}), 403
        return f(*args, **kwargs)
    return decorated_function

def super_admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({'error': 'Authentication required'}), 401
        if current_user.role != 'admin' or not getattr(current_user, 'is_super_admin', 0):
            return jsonify({'error': 'Access denied: Super Admin privileges required'}), 403
        if getattr(current_user, 'status', 'active') == 'suspended':
            return jsonify({'error': 'Your user profile has been suspended'}), 403
        return f(*args, **kwargs)
    return decorated_function

# Configure Razorpay Client
razorpay_key_id = os.getenv('RAZORPAY_KEY_ID', '')
razorpay_key_secret = os.getenv('RAZORPAY_KEY_SECRET', '')

is_mock_razorpay = (
    not razorpay_key_id
    or not razorpay_key_secret
    or 'mock' in razorpay_key_id.lower()
    or 'mock' in razorpay_key_secret.lower()
)

if not is_mock_razorpay:
    razorpay_client = razorpay.Client(auth=(razorpay_key_id, razorpay_key_secret))
else:
    razorpay_client = None
    print("[DEVELOPER MODE] Razorpay is in Mock Sandbox Mode.")

# Simulated payments are only for local development. On the live server, missing keys must
# stop payments instead of giving courses away.
simulated_payments = is_mock_razorpay and os.getenv('FLASK_ENV', 'production') == 'development'
PAYMENTS_UNAVAILABLE = 'Payments are not available right now. Please message us on WhatsApp.'


def payment_is_genuine(order_id, payment_id, signature):
    """True only if Razorpay signed this payment for this order."""
    if simulated_payments:
        return str(order_id).startswith('order_mock_')
    if razorpay_client is None or not signature:
        return False
    try:
        razorpay_client.utility.verify_payment_signature({
            'razorpay_order_id': order_id,
            'razorpay_payment_id': payment_id,
            'razorpay_signature': signature
        })
        return True
    except Exception as e:
        print('Payment signature verification failed:', type(e).__name__)
        return False


def paid_order_amount(order_id, order_type, email, simulated_amount):
    """Return what was paid for an order, or None if it was for another product or student.

    A signature alone only proves that some order was paid, so a receipt for the trial
    must not be able to unlock the annual course.
    """
    if simulated_payments:
        return simulated_amount
    order = razorpay_client.order.fetch(order_id)
    notes = order.get('notes') or {}
    if not isinstance(notes, dict) or notes.get('type') != order_type:
        return None
    if str(notes.get('student_email') or '').strip().lower() != str(email or '').strip().lower():
        return None
    return int(round(order['amount'] / 100))


def order_booking_owner(conn, order_id):
    """Return the email that already used this order, or None if it is unused."""
    row = conn.execute('SELECT user_email FROM bookings WHERE razorpay_order_id = ? LIMIT 1', (order_id,)).fetchone()
    return (row['user_email'] or '').strip().lower() if row else None


IST = dt_timezone(timedelta(hours=5, minutes=30))
WEEKDAY_SLOTS = ('03:30 PM IST', '05:00 PM IST', '06:30 PM IST', '08:00 PM IST')
SUNDAY_SLOTS = ('10:00 AM IST', '11:30 AM IST', '01:00 PM IST', '02:30 PM IST', '04:00 PM IST', '05:30 PM IST', '07:00 PM IST')
RESCHEDULE_NOTICE = timedelta(hours=12)
MAX_SLOTS_PER_BOOKING = 3
BOOKABLE_PLANS = ('3-Day Pass', 'Certification Year')


def slot_start(date, ist_time):
    """Return the start of a class slot, or None if the values are not a dated slot."""
    try:
        return datetime.strptime(f'{date} {ist_time}', '%a %b %d %Y %I:%M %p IST').replace(tzinfo=IST)
    except (TypeError, ValueError):
        return None


def is_open_slot(date, ist_time):
    """True if the slot is one the school offers and it has not started yet."""
    start = slot_start(date, ist_time)
    if start is None or start <= datetime.now(IST):
        return False
    return ist_time in (SUNDAY_SLOTS if start.weekday() == 6 else WEEKDAY_SLOTS)

DB_PATH = os.environ.get('DB_PATH', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bookings.db'))

GEO_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "geo", "dbip-country-lite.mmdb")
_geo_reader = None

PLAN_PRICING_USD = {
    '3-Day Trial': 50.00,
    '3-Day Pass': 50.00,
    'Trial Class': 50.00,
    'Trial Pass': 50.00,
    'Single Class': 20.00,
    'Weekly Class': 75.00,
    'Certification Year': 2999.00,
    '1-Year Course': 2999.00,
}


def _geo():
    global _geo_reader
    if _geo_reader is None:
        try:
            import maxminddb
            _geo_reader = maxminddb.open_database(GEO_DB_PATH)
        except Exception as e:
            print(f"Geo database not loaded ({e}); falling back to headers/default.")
            _geo_reader = False
    return _geo_reader or None


def _client_ip(req):
    if req is None:
        return ""
    fwd = (req.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
    return fwd or (req.remote_addr or "")


def visitor_country(req):
    try:
        ip = _client_ip(req)
        r = _geo()
        if r and ip and ip not in ("127.0.0.1", "::1", "localhost"):
            d = r.get(ip) or {}
            cc = ((d.get("country") or {}).get("iso_code") or "").upper()
            if cc:
                return cc
    except Exception:
        pass
    cf_cc = (req.headers.get("CF-IPCountry") or "").strip().upper()
    if cf_cc and cf_cc not in ("XX", "T1"):
        return cf_cc
    return ""


CURRENCY_SYMBOLS = {"USD": "$"}
CURRENCY_RATES = {"USD": 1.0}


def currency_for_country(cc):
    return "USD"


def resolve_country_for_request(req, override_country=""):
    ip_cc = visitor_country(req)
    req_cc = (override_country or "").strip().upper()
    if req_cc in ("IN", "EU"):
        return ip_cc if ip_cc not in ("IN", "EU", "") else "US"
    return req_cc or ip_cc


def currency_for_visitor(req, override_country=""):
    return "USD"


def price_for_plan(plan_name, currency="USD"):
    return PLAN_PRICING_USD.get(plan_name, 50.00)


def price_from_usd(usd_amount, currency="USD"):
    return float(usd_amount)


def is_test_promo_valid(email, promo_code):
    # The email in a request can be typed by anyone, so it must match the signed-in account.
    if not current_user.is_authenticated or current_user.email.strip().lower() != (email or '').strip().lower():
        return False
    return (email or '').strip().lower() == 'eshriee@gmail.com' and (promo_code or '').strip() == 'DDS@119'


MAX_ANNUAL_SEATS = 8


def get_seat_availability(conn=None):
    own_conn = conn is None
    if own_conn:
        conn = get_db_connection()
    try:
        row = conn.execute('''
            SELECT COUNT(DISTINCT email) AS taken FROM (
                SELECT LOWER(TRIM(user_email)) AS email
                FROM bookings
                WHERE user_email IS NOT NULL AND TRIM(user_email) != ''
                  AND payment_status = 'completed'
                UNION
                SELECT LOWER(TRIM(u.email)) AS email
                FROM enrollments e
                JOIN users u ON e.learner_id = u.id
                WHERE e.status = 'active' AND u.email IS NOT NULL AND TRIM(u.email) != ''
            )
        ''').fetchone()
        taken = int(row['taken']) if row else 0
        remaining = max(0, MAX_ANNUAL_SEATS - taken)
        return {
            'max_seats': MAX_ANNUAL_SEATS,
            'seats_taken': min(MAX_ANNUAL_SEATS, taken),
            'seats_remaining': remaining,
            'is_full': remaining == 0,
        }
    finally:
        if own_conn:
            conn.close()


def is_user_seated(conn, email):
    norm = (email or '').strip().lower()
    if not norm:
        return False
    row = conn.execute('''
        SELECT 1 FROM bookings
        WHERE LOWER(TRIM(user_email)) = ? AND payment_status = 'completed'
        UNION
        SELECT 1 FROM enrollments e
        JOIN users u ON e.learner_id = u.id
        WHERE LOWER(TRIM(u.email)) = ? AND e.status = 'active'
        LIMIT 1
    ''', (norm, norm)).fetchone()
    return row is not None


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


GDRIVE_SYNC_FOLDER_ID = os.getenv('GDRIVE_SYNC_FOLDER_ID', '').strip()
GDRIVE_SERVICE_ACCOUNT_JSON = os.getenv('GDRIVE_SERVICE_ACCOUNT_JSON', '').strip()
_gdrive_sync_lock = threading.Lock()


def _gdrive_session():
    """Return an authorized Google Drive v3 session if sync env vars are configured."""
    if not GDRIVE_SYNC_FOLDER_ID or not GDRIVE_SERVICE_ACCOUNT_JSON:
        return None
    info = json.loads(GDRIVE_SERVICE_ACCOUNT_JSON)
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=['https://www.googleapis.com/auth/drive']
    )
    return AuthorizedSession(creds)


def _find_gdrive_db_file_id(session):
    """Find the existing bookings.db file ID inside GDRIVE_SYNC_FOLDER_ID, or None."""
    resp = session.get(
        'https://www.googleapis.com/drive/v3/files',
        params={
            'q': f"'{GDRIVE_SYNC_FOLDER_ID}' in parents and name = 'bookings.db' and trashed = false",
            'fields': 'files(id, name)',
            'pageSize': 1,
        },
        timeout=15,
    )
    resp.raise_for_status()
    files = resp.json().get('files', [])
    return files[0]['id'] if files else None


def restore_db_from_gdrive():
    """Restore bookings.db from Google Drive on startup if local DB does not exist yet."""
    if os.path.exists(DB_PATH) and os.path.getsize(DB_PATH) > 0:
        return
    try:
        session = _gdrive_session()
        if not session:
            return
        file_id = _find_gdrive_db_file_id(session)
        if not file_id:
            return
        resp = session.get(
            f'https://www.googleapis.com/drive/v3/files/{file_id}',
            params={'alt': 'media'},
            timeout=30,
        )
        resp.raise_for_status()
        tmp_path = f'{DB_PATH}.restore.tmp'
        with open(tmp_path, 'wb') as f:
            f.write(resp.content)
        os.replace(tmp_path, DB_PATH)
        print(f"Restored bookings.db from Google Drive (file ID: {file_id}).")
    except Exception as e:
        print("Google Drive DB restore skipped/failed:", e)


def _sync_db_to_gdrive_worker():
    """Safely snapshot bookings.db via SQLite backup API and upload to Google Drive."""
    if not _gdrive_sync_lock.acquire(blocking=False):
        return
    tmp_path = None
    try:
        session = _gdrive_session()
        if not session or not os.path.exists(DB_PATH):
            return
        fd, tmp_path = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        src = sqlite3.connect(DB_PATH)
        dst = sqlite3.connect(tmp_path)
        src.backup(dst)
        dst.close()
        src.close()

        with open(tmp_path, 'rb') as f:
            db_bytes = f.read()

        file_id = _find_gdrive_db_file_id(session)
        if file_id:
            resp = session.patch(
                f'https://www.googleapis.com/upload/drive/v3/files/{file_id}',
                params={'uploadType': 'media'},
                headers={'Content-Type': 'application/x-sqlite3'},
                data=db_bytes,
                timeout=30,
            )
            resp.raise_for_status()
        else:
            boundary = '===dhwani_db_sync_boundary==='
            meta = json.dumps({'name': 'bookings.db', 'parents': [GDRIVE_SYNC_FOLDER_ID]}).encode('utf-8')
            body = (
                f'--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n'.encode('utf-8')
                + meta
                + f'\r\n--{boundary}\r\nContent-Type: application/x-sqlite3\r\n\r\n'.encode('utf-8')
                + db_bytes
                + f'\r\n--{boundary}--\r\n'.encode('utf-8')
            )
            resp = session.post(
                'https://www.googleapis.com/upload/drive/v3/files',
                params={'uploadType': 'multipart'},
                headers={'Content-Type': f'multipart/related; boundary={boundary}'},
                data=body,
                timeout=30,
            )
            resp.raise_for_status()
    except Exception as e:
        print("Google Drive DB sync failed:", e)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        _gdrive_sync_lock.release()


def sync_db_to_gdrive_async():
    if GDRIVE_SYNC_FOLDER_ID and GDRIVE_SERVICE_ACCOUNT_JSON:
        threading.Thread(target=_sync_db_to_gdrive_worker, daemon=True).start()

# CORS Response Header Configuration
@app.after_request
def add_cors_headers(response):
    origin = request.headers.get('Origin')
    # Allow-list of trusted origins
    trusted_origins = [
        'https://dhwanidanceschool.com',
        'https://shri-ws.github.io',
        'http://localhost:3000',
        'http://127.0.0.1:5500',
        'http://127.0.0.1:8080'
    ]
    
    # Check if origin is trusted, or fallback to dev matches
    is_trusted = False
    if origin:
        if origin in trusted_origins:
            is_trusted = True
        elif origin.startswith('http://localhost:') or origin.startswith('http://127.0.0.1:'):
            is_trusted = True
            
    if is_trusted:
        response.headers['Access-Control-Allow-Origin'] = origin
        response.headers['Access-Control-Allow-Credentials'] = 'true'
    else:
        # Fallback default non-credentialed options
        response.headers['Access-Control-Allow-Origin'] = 'https://dhwanidanceschool.com'
        
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type,Authorization'
    response.headers['Access-Control-Allow-Methods'] = 'GET,POST,OPTIONS'
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and response.status_code < 400:
        sync_db_to_gdrive_async()
    return response

# Verify Google client ID token
def verify_google_token(token):
    google_client_id = os.getenv('GOOGLE_CLIENT_ID')
    if not google_client_id:
        print("Google Auth token verification blocked: GOOGLE_CLIENT_ID is not configured.")
        return None

    try:
        idinfo = id_token.verify_oauth2_token(token, google_requests.Request(), google_client_id)
        return idinfo
    except Exception as e:
        print("Google OAuth verification failed:", e)
        return None

# ---------------------------------------------------------------------------
# Phone notifications for the installed admin app (Web Push)
# ---------------------------------------------------------------------------
# Only the browsers' own push services, so the server can never be pointed at another address.
PUSH_HOSTS = ('.googleapis.com', '.google.com', '.push.apple.com', '.push.services.mozilla.com', '.notify.windows.com')
MAX_PUSH_DEVICES = 10


def _load_push_key():
    """Derive the push signing key from the login key, so no extra setting is needed."""
    digest = hmac.new(app.secret_key.encode('utf-8'), b'dhwani-web-push-v1', hashlib.sha512).digest()
    p256_order = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
    return ec.derive_private_key(int.from_bytes(digest, 'big') % (p256_order - 1) + 1, ec.SECP256R1())


PUSH_KEY = _load_push_key()
PUSH_PUBLIC_KEY = base64.urlsafe_b64encode(PUSH_KEY.public_key().public_bytes(
    serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)).decode().rstrip('=')


def _is_push_endpoint(url):
    try:
        parts = urlsplit(url)
        return parts.scheme == 'https' and parts.port in (None, 443) and ('.' + (parts.hostname or '')).endswith(PUSH_HOSTS)
    except ValueError:
        return False


def push_to_users(user_ids, title, body, tab='enquiries', url='/admin.html', badge_tag=None):
    """Notify devices belonging to the specified active user IDs. Returns how many accepted it."""
    clean_ids = []
    for uid in (user_ids or []):
        try:
            clean_ids.append(int(uid))
        except (TypeError, ValueError):
            continue
    clean_ids = list(dict.fromkeys(clean_ids))
    if not clean_ids:
        return 0
    placeholders = ','.join('?' for _ in clean_ids)
    conn = get_db_connection()
    try:
        devices = conn.execute(f'''
            SELECT s.id, s.endpoint, s.p256dh, s.auth FROM push_subscriptions s
            JOIN users u ON u.id = s.user_id
            WHERE u.id IN ({placeholders}) AND COALESCE(u.status, 'active') = 'active'
        ''', tuple(clean_ids)).fetchall()
    finally:
        conn.close()

    payload_obj = {'title': title, 'body': body[:300], 'tab': tab, 'url': url}
    if badge_tag:
        payload_obj['tag'] = badge_tag
    payload = json.dumps(payload_obj)
    sent, gone = 0, []
    for device in devices:
        try:
            webpush(
                {'endpoint': device['endpoint'], 'keys': {'p256dh': device['p256dh'], 'auth': device['auth']}},
                data=payload,
                vapid_private_key=Vapid(PUSH_KEY),
                vapid_claims={'sub': 'https://dhwanidanceschool.com'},
                ttl=86400,
                headers={'Urgency': 'high'},
                timeout=10,
            )
            sent += 1
        except WebPushException as e:
            status = e.response.status_code if e.response is not None else None
            if status in (404, 410):
                gone.append((device['id'],))
            print('Phone notification failed: status', status)
        except Exception as e:
            print('Phone notification failed:', type(e).__name__)
    if gone:
        conn = get_db_connection()
        try:
            conn.executemany('DELETE FROM push_subscriptions WHERE id = ?', gone)
            conn.commit()
        finally:
            conn.close()
    return sent


def push_to_admins(title, body, tab, user_id=None):
    """Notify the devices of every active admin, or of one of them. Returns how many accepted it."""
    conn = get_db_connection()
    try:
        if user_id is not None:
            rows = conn.execute(
                "SELECT id FROM users WHERE role = 'admin' AND COALESCE(status, 'active') = 'active' AND id = ?",
                (user_id,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id FROM users WHERE role = 'admin' AND COALESCE(status, 'active') = 'active'"
            ).fetchall()
    finally:
        conn.close()
    return push_to_users([r['id'] for r in rows], title, body, tab=tab, url='/admin.html')


def _save_push_subscription(user_id, data):
    data = data if isinstance(data, dict) else {}
    keys = data.get('keys') if isinstance(data.get('keys'), dict) else {}
    values = [data.get('endpoint'), keys.get('p256dh'), keys.get('auth')]
    if not all(isinstance(v, str) and 0 < len(v) <= 2000 for v in values) or not _is_push_endpoint(values[0]):
        return jsonify({'error': 'This browser sent an unknown notification address.'}), 400
    conn = get_db_connection()
    try:
        conn.execute('DELETE FROM push_subscriptions WHERE endpoint = ?', (values[0],))
        conn.execute('INSERT INTO push_subscriptions (user_id, endpoint, p256dh, auth) VALUES (?, ?, ?, ?)', (user_id, *values))
        conn.execute('''
            DELETE FROM push_subscriptions WHERE user_id = ? AND id NOT IN
            (SELECT id FROM push_subscriptions WHERE user_id = ? ORDER BY id DESC LIMIT ?)
        ''', (user_id, user_id, MAX_PUSH_DEVICES))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'status': 'success'})


def _delete_push_subscription(user_id, data):
    endpoint = data.get('endpoint') if isinstance(data, dict) else None
    conn = get_db_connection()
    try:
        conn.execute('DELETE FROM push_subscriptions WHERE endpoint = ? AND user_id = ?', (str(endpoint), user_id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'status': 'success'})


@app.route('/api/admin/push/key', methods=['GET'])
@role_required('admin')
def admin_push_key():
    return jsonify({'key': PUSH_PUBLIC_KEY})


@app.route('/api/admin/push/subscribe', methods=['POST'])
@role_required('admin')
def admin_push_subscribe():
    return _save_push_subscription(current_user.id, request.get_json(silent=True))


@app.route('/api/admin/push/unsubscribe', methods=['POST'])
@role_required('admin')
def admin_push_unsubscribe():
    return _delete_push_subscription(current_user.id, request.get_json(silent=True))


@app.route('/api/admin/push/test', methods=['POST'])
@role_required('admin')
def admin_push_test():
    sent = push_to_admins('Dhwani Admin test', 'Notifications are working on this device.', 'enquiries', user_id=current_user.id)
    return jsonify({'status': 'success', 'sent': sent})


# Dispatches WhatsApp SMS Alert notifications to Owner
def send_whatsapp_notification(name, email, slots, tz):
    threading.Thread(target=push_to_admins, daemon=True, args=(
        'New paid booking', f"{name}: " + ', '.join(f"{s['date']} {s['ist_time']}" for s in slots), 'bookings')).start()

    account_sid = os.getenv('TWILIO_ACCOUNT_SID')
    auth_token = os.getenv('TWILIO_AUTH_TOKEN')
    from_number = os.getenv('TWILIO_WHATSAPP_NUMBER', 'whatsapp:+14155238886')
    to_number = os.getenv('OWNER_WHATSAPP_NUMBER', 'whatsapp:+918874826336')
    
    slots_text = ""
    for idx, s in enumerate(slots):
        slots_text += f"\n*Session {idx+1}:*\n  📅 Date: {s['date']}\n  ⏰ Local: {s['time']}\n  🇮🇳 IST: {s['ist_time']}\n"
        
    if not account_sid or not auth_token or 'mock' in account_sid:
        print("\n=== [MOCK WHATSAPP PIPELINE DISPATCH] ===")
        print(f"To: {to_number}")
        print(f"Body: 🌟 New Booking Notification!\nStudent: {name} ({email})\nTimezone: {tz}\nSessions:\n{slots_text}")
        print("==========================================\n")
        return True
        
    try:
        client = Client(account_sid, auth_token)
        message_body = (
            f"🌟 *New Trial Booking Confirmation* 🌟\n\n"
            f"👤 *Student Name:* {name}\n"
            f"📧 *Email:* {email}\n"
            f"🌍 *Timezone:* {tz}\n"
            f"📅 *Selected Sessions:* {slots_text}\n"
            f"Coordinate video classroom invitations accordingly."
        )
        message = client.messages.create(
            body=message_body,
            from_=from_number,
            to=to_number
        )
        print(f"Real Twilio WhatsApp notification sent successfully! SID: {message.sid}")
        return True
    except Exception as e:
        print("Failed to dispatch Twilio WhatsApp notification:", e)
        return False


# ---------------------------------------------------------------------------
# Enquiries: free demo requests and contact messages
# ---------------------------------------------------------------------------
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
LEAD_STATUSES = ('new', 'contacted', 'demo_booked', 'joined', 'closed')
ENQUIRY_LIMIT = 5
ENQUIRY_WINDOW_SECONDS = 600
_enquiry_hits = {}
_enquiry_lock = threading.Lock()


def _enquiry_rate_limited(req):
    """Allow a few public submissions per visitor, since each one alerts the owner."""
    now = time.time()
    # Behind Cloudflare, the forwarded address can be a proxy shared by many visitors.
    ip = (req.headers.get('CF-Connecting-IP') or '').strip() or _client_ip(req)
    with _enquiry_lock:
        for key in [k for k, hits in _enquiry_hits.items() if now - hits[-1] > ENQUIRY_WINDOW_SECONDS]:
            del _enquiry_hits[key]
        hits = [t for t in _enquiry_hits.get(ip, []) if now - t < ENQUIRY_WINDOW_SECONDS]
        if len(hits) >= ENQUIRY_LIMIT:
            _enquiry_hits[ip] = hits
            return True
        _enquiry_hits[ip] = hits + [now]
        return False


def _clean_text(value, max_len):
    return str(value or '').strip()[:max_len]


def _send_owner_telegram(text):
    token = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
    chat_id = os.getenv('TELEGRAM_CHAT_ID', '').strip()
    if not token or not chat_id:
        return False
    try:
        req = urllib.request.Request(
            f'https://api.telegram.org/bot{token}/sendMessage',
            data=json.dumps({'chat_id': chat_id, 'text': text}).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except Exception as e:
        # The request URL contains the bot token, so log only the error type.
        print('Telegram alert failed:', type(e).__name__)
        return False


def _send_owner_whatsapp(text):
    account_sid = os.getenv('TWILIO_ACCOUNT_SID', '')
    auth_token = os.getenv('TWILIO_AUTH_TOKEN', '')
    if not account_sid or not auth_token or 'mock' in account_sid:
        return False
    try:
        Client(account_sid, auth_token).messages.create(
            body=text,
            from_=os.getenv('TWILIO_WHATSAPP_NUMBER', 'whatsapp:+14155238886'),
            to=os.getenv('OWNER_WHATSAPP_NUMBER', 'whatsapp:+918874826336'),
        )
        return True
    except Exception as e:
        print('WhatsApp alert failed:', type(e).__name__)
        return False


def alert_owner(text, title, summary):
    """Alert the owner on every configured channel. The enquiry is already saved."""
    sent = [push_to_admins(title, summary, 'enquiries'), _send_owner_telegram(text), _send_owner_whatsapp(text)]
    if not any(sent):
        print('Owner alert was not sent: no working channel. The enquiry is saved in the admin panel.')
    return any(sent)


def alert_owner_async(text, title, summary):
    threading.Thread(target=alert_owner, args=(text, title, summary), daemon=True).start()


@app.route('/api/demo-request', methods=['POST'])
def submit_demo_request():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    # Hidden field that people never see; only bots fill it in.
    if _clean_text(data.get('website'), 50):
        return jsonify({'status': 'success'})

    name = _clean_text(data.get('name'), 100)
    age = _clean_text(data.get('student_age'), 20)
    country = _clean_text(data.get('country'), 60)
    whatsapp = _clean_text(data.get('whatsapp'), 30)
    preferred_time = _clean_text(data.get('preferred_time'), 100)
    timezone = _clean_text(data.get('timezone'), 60)
    source = _clean_text(data.get('source'), 60)

    if not name or not age or not country or not whatsapp:
        return jsonify({'error': 'Please fill in name, age, country and WhatsApp number.'}), 400
    digits = re.sub(r'\D', '', whatsapp)
    if not 8 <= len(digits) <= 15 or not re.fullmatch(r'[+\d\s().-]+', whatsapp):
        return jsonify({'error': 'Please enter a valid WhatsApp number with country code.'}), 400
    if _enquiry_rate_limited(request):
        return jsonify({'error': 'Too many requests. Please message us on WhatsApp instead.'}), 429

    conn = get_db_connection()
    try:
        conn.execute('''
            INSERT INTO demo_requests (name, student_age, country, whatsapp, preferred_time, timezone, source)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (name, age, country, whatsapp, preferred_time, timezone, source))
        conn.commit()
    except Exception as e:
        print('Demo request could not be saved:', e)
        return jsonify({'error': 'We could not save your request.'}), 500
    finally:
        conn.close()

    alert_owner_async(
        'New FREE DEMO request\n'
        f'Name: {name}\nStudent age: {age}\nCountry: {country}\nWhatsApp: {whatsapp}\n'
        f"Preferred time: {preferred_time or '-'} ({timezone or 'timezone unknown'})\n"
        f'Chat: https://wa.me/{digits}',
        'New free demo request',
        f"{name}, age {age}, {country}. Time: {preferred_time or 'flexible'}"
    )
    return jsonify({'status': 'success'})


@app.route('/api/admin/enquiries', methods=['GET'])
@role_required('admin')
def admin_enquiries():
    conn = get_db_connection()
    try:
        demos = [dict(r) for r in conn.execute('SELECT * FROM demo_requests ORDER BY id DESC').fetchall()]
        messages = [dict(r) for r in conn.execute(
            'SELECT id, name, email, message, status, created_at FROM queries ORDER BY id DESC').fetchall()]
        return jsonify({'demos': demos, 'messages': messages})
    finally:
        conn.close()


@app.route('/api/admin/enquiries/status', methods=['POST'])
@role_required('admin')
def admin_enquiry_status():
    data = request.get_json(silent=True) or {}
    table = {'demo': 'demo_requests', 'message': 'queries'}.get(data.get('type'))
    if not table or data.get('status') not in LEAD_STATUSES:
        return jsonify({'error': 'Invalid enquiry update'}), 400
    conn = get_db_connection()
    try:
        cur = conn.execute(f'UPDATE {table} SET status = ? WHERE id = ?', (data['status'], data.get('id')))
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({'error': 'Enquiry not found'}), 404
        return jsonify({'status': 'success'})
    finally:
        conn.close()


@app.route('/api/config', methods=['GET'])
def get_config():
    override_cc = (request.args.get('country') or '').strip().upper()
    ip_cc = visitor_country(request)
    cc = resolve_country_for_request(request, override_cc)
    currency = currency_for_country(cc)
    return jsonify({
        'google_client_id': os.getenv('GOOGLE_CLIENT_ID', ''),
        'razorpay_key_id': razorpay_key_id,
        'country': cc,
        'visitor_country': ip_cc,
        'version': os.getenv('RENDER_GIT_COMMIT', '')[:7],
        'currency': currency,
        'seats': get_seat_availability(),
        'pricing': {
            'currency': 'USD',
            'symbol': '$',
            'hourly_rate': 19.22,
            'trial_pass': price_for_plan('3-Day Pass', 'USD'),
            'certification_year': price_for_plan('Certification Year', 'USD'),
        }
    })


@app.route('/api/google-auth', methods=['POST'])
def google_auth():
    data = request.json or {}
    token = data.get('id_token')
    selected_role = data.get('role', 'learner')
    
    if not token:
        return jsonify({'error': 'Token missing'}), 400
        
    user_info = verify_google_token(token)
    if not user_info:
        return jsonify({'error': 'Invalid Google token'}), 401
        
    email = user_info.get('email')
    name = user_info.get('name', 'Student')
    is_owner = user_info.get('email_verified') is True and str(email).lower() in OWNER_EMAILS
    
    conn = get_db_connection()
    try:
        # Check if user already exists
        existing = conn.execute('SELECT id, role, avatar_url FROM users WHERE email = ?', (email,)).fetchone()
        if not existing:
            # The browser sends this value, so it must never be able to grant admin rights.
            role = selected_role if selected_role in ('learner', 'trainer') else 'learner'
            if is_owner or email in ADMIN_EMAILS:
                role = 'admin'
            elif email in TRAINER_EMAILS:
                role = 'trainer'
            cursor = conn.execute('INSERT INTO users (email, name, role) VALUES (?, ?, ?)', (email, name, role))
            conn.commit()
            user_id = cursor.lastrowid
            avatar_url = None
            
            # Seed profiles
            if role == 'trainer':
                conn.execute("INSERT OR IGNORE INTO trainer_profiles (user_id, verification_status) VALUES (?, 'pending')", (user_id,))
                conn.commit()
            elif role == 'learner':
                conn.execute("INSERT OR IGNORE INTO learner_profiles (user_id) VALUES (?)", (user_id,))
                conn.commit()
        else:
            role = existing['role']
            avatar_url = existing['avatar_url']
            user_id = existing['id']

        if is_owner:
            if role != 'admin':
                # Someone else could have set this password before Google confirmed the owner.
                conn.execute("UPDATE users SET role = 'admin', password_hash = NULL, status = 'active' WHERE id = ?", (user_id,))
                role = 'admin'
            conn.execute('UPDATE users SET is_super_admin = 1 WHERE id = ?', (user_id,))
            conn.commit()
            
        # Check if learner has paid
        has_paid = False
        if role == 'learner':
            p_row = conn.execute('''
                SELECT COUNT(*) as count 
                FROM payments p 
                JOIN enrollments e ON p.enrollment_id = e.id 
                WHERE e.learner_id = ? AND p.status = 'completed'
            ''', (user_id,)).fetchone()
            b_row = conn.execute('''
                SELECT COUNT(*) as count 
                FROM bookings 
                WHERE LOWER(TRIM(user_email)) = LOWER(TRIM(?)) AND payment_status = 'completed'
            ''', (email,)).fetchone()
            has_paid = (p_row['count'] > 0 or b_row['count'] > 0)
            
        # Initialize Flask-Login session
        login_user(User(user_id, name, email, role, avatar_url), remember=True)
    except Exception as e:
        print("Error saving user:", e)
        role = 'learner'
        avatar_url = None
        has_paid = False
    finally:
        conn.close()
        
    return jsonify({
        'status': 'success',
        'user': {
            'email': email,
            'name': name,
            'role': role,
            'avatar_url': avatar_url,
            'has_paid': has_paid
        }
    })


@app.route('/api/check-slots', methods=['GET'])
def check_slots():
    date = request.args.get('date')
    if not date:
        return jsonify({'error': 'Date parameter missing'}), 400
        
    conn = get_db_connection()
    bookings = conn.execute(
        "SELECT ist_time FROM bookings WHERE date = ? AND payment_status = 'completed'",
        (date,)
    ).fetchall()
    conn.close()
    
    booked_slots = [b['ist_time'] for b in bookings]
    return jsonify({'booked_slots': booked_slots})


@app.route('/api/apply-promo', methods=['POST'])
def apply_promo():
    data = request.json or {}
    email = data.get('email') or (current_user.email if current_user.is_authenticated else '')
    promo_code = data.get('promo_code', '')
    if is_test_promo_valid(email, promo_code):
        return jsonify({
            'valid': True,
            'currency': 'INR',
            'amount': 1,
            'message': 'Promo DDS@119 applied! Payment set to ₹1.00.'
        })
    return jsonify({'valid': False, 'error': 'Invalid promo code for this email.'}), 400


@app.route('/api/create-razorpay-order', methods=['POST'])
def create_razorpay_order():
    data = request.json or {}
    name = data.get('name')
    email = data.get('email') or (current_user.email if current_user.is_authenticated else '')
    slots = data.get('slots', [])
    timezone = data.get('timezone')
    plan_name = data.get('plan_name')
    promo_code = data.get('promo_code', '')
    selected_country = (data.get('country') or '').strip().upper()
    
    if is_mock_razorpay and not simulated_payments:
        return jsonify({'error': PAYMENTS_UNAVAILABLE}), 503
    if plan_name not in BOOKABLE_PLANS:
        return jsonify({'error': 'Please choose a valid plan.'}), 400
    if not isinstance(slots, list) or not 1 <= len(slots) <= MAX_SLOTS_PER_BOOKING:
        return jsonify({'error': f'Please choose up to {MAX_SLOTS_PER_BOOKING} class slots.'}), 400
    if not all(isinstance(s, dict) and is_open_slot(s.get('date'), s.get('istTime')) for s in slots):
        return jsonify({'error': 'One of the chosen slots is no longer available. Please pick another slot.'}), 400

    currency = currency_for_visitor(request, selected_country)
    price_amount = price_for_plan(plan_name, currency)
    if is_test_promo_valid(email, promo_code):
        currency = 'INR'
        price_amount = 1

    # 1. Annual 8-seat cap & Double Booking check at database level
    conn = get_db_connection()
    seats = get_seat_availability(conn)
    if seats['is_full'] and not is_user_seated(conn, email):
        conn.close()
        return jsonify({'error': 'All 8 annual seats are currently filled. A 9th seat cannot be booked.'}), 409
    for s in slots:
        existing = conn.execute(
            "SELECT id FROM bookings WHERE date = ? AND ist_time = ? AND payment_status = 'completed'",
            (s.get('date'), s.get('istTime'))
        ).fetchone()
        if existing:
            conn.close()
            return jsonify({'error': f"The slot {s.get('date')} @ {s.get('istTime')} was just booked by another student. Please pick another slot."}), 409
        
    # Clear any abandoned unpaid pending locks on these slots before creating new checkout reservation
    temp_order_id = f"order_temp_{secrets.token_hex(8)}"
    try:
        for s in slots:
            conn.execute(
                "DELETE FROM bookings WHERE date = ? AND ist_time = ? AND payment_status = 'pending'",
                (s.get('date'), s.get('istTime'))
            )
            conn.execute('''
                INSERT INTO bookings (user_email, date, time, timezone, ist_time, plan_name, amount, payment_status, razorpay_order_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            ''', (email, s.get('date'), s.get('time'), timezone, s.get('istTime'), plan_name, int(price_amount), temp_order_id))
        conn.commit()
    except Exception as e:
        conn.close()
        return jsonify({'error': 'Slot locking failed. It might have been selected just now.'}), 409
    conn.close()

    # 2. Generate Razorpay Order
    amount_in_cents = int(price_amount * 100)
    
    if is_mock_razorpay:
        # Simulate Razorpay Order payload for local dev
        mock_id = f"order_mock_{secrets.token_hex(8)}"
        
        conn = get_db_connection()
        conn.execute('UPDATE bookings SET razorpay_order_id = ? WHERE razorpay_order_id = ?', (mock_id, temp_order_id))
        conn.commit()
        conn.close()
        
        return jsonify({
            'order_id': mock_id,
            'amount': amount_in_cents,
            'currency': currency,
            'key': razorpay_key_id,
            'prefill': {
                'name': name,
                'email': email
            }
        })

    try:
        # Create real Razorpay order in visitor's currency (INR for India, USD abroad)
        order_data = {
            'amount': amount_in_cents,
            'currency': currency,
            'receipt': f"dds_booking_{int(time.time())}",
            'payment_capture': 1,
            'notes': {
                'brand': 'Dhwani Dance School',
                'website': 'dhwanidanceschool.com',
                'type': 'class_booking',
                'plan_name': str(plan_name or '')[:200],
                'student_email': str(email or '')[:200]
            }
        }
        order = razorpay_client.order.create(data=order_data)
        
        # Link real Razorpay order ID to bookings
        conn = get_db_connection()
        conn.execute('UPDATE bookings SET razorpay_order_id = ? WHERE razorpay_order_id = ?', (order['id'], temp_order_id))
        conn.commit()
        conn.close()
        
        return jsonify({
            'order_id': order['id'],
            'amount': amount_in_cents,
            'currency': currency,
            'key': razorpay_key_id,
            'prefill': {
                'name': name,
                'email': email
            }
        })
    except Exception as e:
        # Release the locks if order creation fails
        conn = get_db_connection()
        conn.execute('DELETE FROM bookings WHERE razorpay_order_id = ?', (temp_order_id,))
        conn.commit()
        conn.close()
        return jsonify({'error': str(e)}), 400


@app.route('/api/verify-razorpay-payment', methods=['POST'])
def verify_razorpay_payment():
    data = request.json or {}
    order_id = data.get('razorpay_order_id')
    payment_id = data.get('razorpay_payment_id')
    signature = data.get('razorpay_signature')
    
    if not order_id or not payment_id:
        return jsonify({'error': 'Order ID or Payment ID missing'}), 400
        
    conn = get_db_connection()
    bookings = conn.execute('SELECT * FROM bookings WHERE razorpay_order_id = ?', (order_id,)).fetchall()
    
    if not bookings:
        conn.close()
        return jsonify({'error': 'Booking order not found'}), 404
        
    ref_booking = bookings[0]
    
    # Check if payment is already confirmed
    if ref_booking['payment_status'] == 'completed':
        user = conn.execute('SELECT name FROM users WHERE email = ?', (ref_booking['user_email'],)).fetchone()
        slots_list = [{'date': b['date'], 'time': b['time'], 'ist_time': b['ist_time']} for b in bookings]
        conn.close()
        return jsonify({
            'status': 'success',
            'booking': {
                'name': user['name'] if user else 'Student',
                'email': ref_booking['user_email'],
                'slots': slots_list,
                'timezone': ref_booking['timezone'],
                'plan_name': ref_booking['plan_name'],
                'price': f"${ref_booking['amount']}.00"
            }
        })
        
    # Verify transaction signature authenticity
    is_valid = payment_is_genuine(order_id, payment_id, signature)
            
    if is_valid:
        conn.execute(
            "UPDATE bookings SET payment_status = 'completed' WHERE razorpay_order_id = ?",
            (order_id,)
        )
        conn.commit()
        
        # Send WhatsApp Alert
        user = conn.execute('SELECT name FROM users WHERE email = ?', (ref_booking['user_email'],)).fetchone()
        name = user['name'] if user else 'Student'
        
        slots_list = [{'date': b['date'], 'time': b['time'], 'ist_time': b['ist_time']} for b in bookings]
        
        send_whatsapp_notification(
            name=name,
            email=ref_booking['user_email'],
            slots=slots_list,
            tz=ref_booking['timezone']
        )
        
        conn.close()
        return jsonify({
            'status': 'success',
            'booking': {
                'name': name,
                'email': ref_booking['user_email'],
                'slots': slots_list,
                'timezone': ref_booking['timezone'],
                'plan_name': ref_booking['plan_name'],
                'price': f"${ref_booking['amount']}.00"
            }
        })
    else:
        conn.close()
        return jsonify({'status': 'failed', 'error': 'Signature verification failed'}), 400
# --- ADMIN & TRAINER MODULE ENDPOINTS ---

@app.route('/api/admin/data', methods=['GET'])
@role_required('admin')
def admin_data():
    conn = get_db_connection()
    try:
        # Fetch Users
        users_rows = conn.execute('SELECT email, name, role, created_at FROM users').fetchall()
        users = [dict(u) for u in users_rows]
        
        # Fetch Bookings with student details
        bookings_rows = conn.execute('''
            SELECT b.*, u.name as user_name 
            FROM bookings b 
            LEFT JOIN users u ON b.user_email = u.email 
            ORDER BY b.created_at DESC
        ''').fetchall()
        bookings = [dict(b) for b in bookings_rows]
        
        # Fetch Queries
        queries_rows = conn.execute('SELECT id, name, email, message, created_at FROM queries ORDER BY created_at DESC').fetchall()
        queries = [dict(q) for q in queries_rows]
        
        # Calculate Stats
        total_rev_row = conn.execute("SELECT SUM(amount) as rev FROM bookings WHERE payment_status = 'completed'").fetchone()
        total_revenue = total_rev_row['rev'] if total_rev_row['rev'] else 0
        
        total_bookings = len(bookings)
        total_users = len(users)
        
        active_trainers_row = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'trainer'").fetchone()
        active_trainers = active_trainers_row['count'] if active_trainers_row['count'] else 0
        
        stats = {
            'total_revenue': total_revenue,
            'total_bookings': total_bookings,
            'total_users': total_users,
            'active_trainers': active_trainers
        }
        
        return jsonify({
            'status': 'success',
            'users': users,
            'bookings': bookings,
            'queries': queries,
            'stats': stats
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/update-role', methods=['POST'])
@role_required('admin')
def admin_update_role():
    data = request.json or {}
    email = data.get('email')
    role = data.get('role')
    
    if not email or not role:
        return jsonify({'error': 'Email or role missing'}), 400
        
    if role not in ['learner', 'trainer', 'admin']:
        return jsonify({'error': 'Invalid role specified'}), 400
        
    conn = get_db_connection()
    try:
        conn.execute('UPDATE users SET role = ? WHERE email = ?', (role, email))
        conn.commit()
        return jsonify({'status': 'success', 'message': f'Role updated successfully for {email}'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/trainer/bookings', methods=['GET'])
@approved_trainer_required
def trainer_bookings():
    conn = get_db_connection()
    try:
        # Fetch all paid bookings
        bookings_rows = conn.execute('''
            SELECT b.*, u.name as user_name 
            FROM bookings b 
            LEFT JOIN users u ON b.user_email = u.email 
            WHERE b.payment_status = 'completed'
            ORDER BY b.date DESC, b.ist_time DESC
        ''').fetchall()
        bookings = [dict(b) for b in bookings_rows]
        return jsonify({
            'status': 'success',
            'bookings': bookings
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/trainer/update-class', methods=['POST'])
@approved_trainer_required
def trainer_update_class():
    data = request.json or {}
    booking_id = data.get('booking_id')
    class_status = data.get('class_status')
    
    if not booking_id or not class_status:
        return jsonify({'error': 'Booking ID or class status missing'}), 400
        
    if class_status not in ['scheduled', 'attended', 'missed']:
        return jsonify({'error': 'Invalid class status specified'}), 400
        
    conn = get_db_connection()
    try:
        conn.execute('UPDATE bookings SET class_status = ? WHERE id = ?', (class_status, booking_id))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Class status updated successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/verify-password', methods=['POST'])
def verify_admin_password():
    data = request.json or {}
    password = data.get('password')
    admin_password = os.getenv('ADMIN_PASSWORD')
    
    conn = get_db_connection()
    admin_count_row = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin'").fetchone()
    conn.close()
    
    if admin_count_row['count'] > 0:
        return jsonify({'error': 'Shared password entry is permanently disabled. Access requires admin session authentication.'}), 403
        
    if password == admin_password:
        return jsonify({'status': 'fallback', 'message': 'Verification success. Create first admin account.'})
    else:
        return jsonify({'error': 'Invalid administrator security password'}), 401


@app.route('/api/reschedule-slot', methods=['POST'])
@role_required('learner', 'admin')
def reschedule_slot():
    data = request.json or {}
    booking_id = data.get('booking_id')
    new_date = data.get('date')
    new_time = data.get('time')
    new_ist_time = data.get('ist_time')
    
    if not booking_id or not new_date or not new_time or not new_ist_time:
        return jsonify({'error': 'Missing parameters'}), 400
        
    if not is_open_slot(new_date, new_ist_time):
        return jsonify({'error': 'Please choose an available class slot.'}), 400

    conn = get_db_connection()
    try:
        booking = conn.execute(
            "SELECT user_email, date, ist_time, class_status FROM bookings WHERE id = ? AND payment_status = 'completed'",
            (booking_id,)
        ).fetchone()
        is_admin = current_user.role == 'admin'
        owner = (booking['user_email'] or '').strip().lower() if booking else None
        if not booking or not (is_admin or owner == current_user.email.strip().lower()):
            return jsonify({'error': 'Booking not found'}), 404
        if not is_admin:
            if booking['class_status'] != 'scheduled':
                return jsonify({'error': 'This class can no longer be rescheduled.'}), 409
            current_start = slot_start(booking['date'], booking['ist_time'])
            if current_start and current_start - datetime.now(IST) < RESCHEDULE_NOTICE:
                return jsonify({'error': 'Classes can be rescheduled up to 12 hours before they start.'}), 409

        # Check if the target slot is already booked
        existing = conn.execute(
            "SELECT id FROM bookings WHERE date = ? AND ist_time = ? AND payment_status = 'completed' AND id != ?",
            (new_date, new_ist_time, booking_id)
        ).fetchone()
        
        if existing:
            conn.close()
            return jsonify({'error': f"The slot {new_date} @ {new_ist_time} is already booked. Please choose a different slot."}), 409
            
        # Perform reschedule update
        conn.execute('''
            UPDATE bookings 
            SET date = ?, time = ?, ist_time = ? 
            WHERE id = ?
        ''', (new_date, new_time, new_ist_time, booking_id))
        conn.commit()
        
        return jsonify({'status': 'success', 'message': 'Slot rescheduled successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/submit-query', methods=['POST'])
def submit_query():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    name = _clean_text(data.get('name'), 100)
    email = _clean_text(data.get('email'), 200)
    message = _clean_text(data.get('message'), 3000)

    if not name or not email or not message:
        return jsonify({'error': 'Name, email, and message are required'}), 400
    if not EMAIL_RE.match(email):
        return jsonify({'error': 'Please enter a valid email address.'}), 400
    if _enquiry_rate_limited(request):
        return jsonify({'error': 'Too many requests. Please message us on WhatsApp instead.'}), 429

    conn = get_db_connection()
    try:
        conn.execute('''
            INSERT INTO queries (name, email, message)
            VALUES (?, ?, ?)
        ''', (name, email, message))
        conn.commit()
    except Exception as e:
        print('Contact message could not be saved:', e)
        return jsonify({'error': 'We could not save your message.'}), 500
    finally:
        conn.close()

    alert_owner_async(f'New website message\nName: {name}\nEmail: {email}\n\n{message[:1000]}',
                      'New website message', f'{name}: {message}')
    return jsonify({'status': 'success', 'message': 'Message sent successfully!'})


@app.route('/api/user/upload-avatar', methods=['POST'])
def upload_avatar():
    data = request.json or {}
    email = data.get('email')
    avatar_data = data.get('avatar_data')
    
    if not email or not avatar_data:
        return jsonify({'error': 'Email and avatar data are required'}), 400
        
    try:
        # Strip base64 headers if present
        if ',' in avatar_data:
            avatar_data = avatar_data.split(',')[1]
            
        import base64
        import hashlib
        image_bytes = base64.b64decode(avatar_data)
        
        # Hash email to avoid special characters in filename
        email_hash = hashlib.md5(email.lower().encode('utf-8')).hexdigest()
        filename = f"{email_hash}.png"
        
        # Ensure uploads path directory exists
        uploads_dir = os.path.join('static', 'uploads', 'avatars')
        os.makedirs(uploads_dir, exist_ok=True)
        
        filepath = os.path.join(uploads_dir, filename)
        with open(filepath, 'wb') as f:
            f.write(image_bytes)
            
        avatar_url = f"static/uploads/avatars/{filename}"
        
        conn = get_db_connection()
        conn.execute('UPDATE users SET avatar_url = ? WHERE email = ?', (avatar_url, email))
        conn.commit()
        conn.close()
        
        return jsonify({
            'status': 'success',
            'avatar_url': avatar_url
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/register', methods=['POST'])
def register():
    data = request.json or {}
    email = data.get('email')
    name = data.get('name')
    role = data.get('role', 'learner')
    phone = data.get('phone')
    password = data.get('password')
    
    if not email or not name or not password:
        return jsonify({'error': 'Name, email, and password are required'}), 400
        
    if role not in ['learner', 'trainer']:
        return jsonify({'error': 'Invalid registration role specified'}), 400
    if str(email).strip().lower() in OWNER_EMAILS:
        return jsonify({'error': 'Please use Google sign-in for this email address.'}), 403
        
    password_hash = generate_password_hash(password)
    
    conn = get_db_connection()
    try:
        # Check unique constraint on email
        existing = conn.execute('SELECT id FROM users WHERE email = ?', (email,)).fetchone()
        if existing:
            conn.close()
            return jsonify({'error': 'An account with this email address already exists'}), 409
            
        cursor = conn.execute('''
            INSERT INTO users (name, email, phone, password_hash, role) 
            VALUES (?, ?, ?, ?, ?)
        ''', (name, email, phone, password_hash, role))
        conn.commit()
        user_id = cursor.lastrowid
        
        # Seed profile table
        if role == 'trainer':
            conn.execute("INSERT INTO trainer_profiles (user_id, verification_status) VALUES (?, 'pending')", (user_id,))
            conn.commit()
        elif role == 'learner':
            conn.execute("INSERT INTO learner_profiles (user_id) VALUES (?)", (user_id,))
            conn.commit()
            
        # Log in user automatically
        login_user(User(user_id, name, email, role, None), remember=True)
        
        return jsonify({
            'status': 'success',
            'message': 'Account registered successfully',
            'redirect_url': 'dashboard.html',
            'user': {
                'email': email,
                'name': name,
                'role': role
            }
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/login', methods=['POST'])
def login():
    data = request.json or {}
    email = data.get('email')
    password = data.get('password')
    
    if not email or not password:
        return jsonify({'error': 'Email and password are required'}), 400
        
    conn = get_db_connection()
    try:
        user_row = conn.execute('SELECT id, name, email, password_hash, role, avatar_url, status, is_super_admin FROM users WHERE LOWER(TRIM(email)) = LOWER(TRIM(?))', (email,)).fetchone()
        if not user_row or not user_row['password_hash'] or not check_password_hash(user_row['password_hash'], password):
            conn.close()
            return jsonify({'error': 'Invalid email address or password'}), 401
            
        status = user_row['status'] if 'status' in user_row.keys() else 'active'
        is_sa = user_row['is_super_admin'] if 'is_super_admin' in user_row.keys() else 0
        
        if status == 'suspended':
            conn.close()
            return jsonify({'error': 'Your user profile has been suspended'}), 403
            
        role = user_row['role']
        has_paid = False
        if role == 'learner':
            p_row = conn.execute('''
                SELECT COUNT(*) as count 
                FROM payments p 
                JOIN enrollments e ON p.enrollment_id = e.id 
                WHERE e.learner_id = ? AND p.status = 'completed'
            ''', (user_row['id'],)).fetchone()
            b_row = conn.execute('''
                SELECT COUNT(*) as count 
                FROM bookings 
                WHERE LOWER(TRIM(user_email)) = LOWER(TRIM(?)) AND payment_status = 'completed'
            ''', (user_row['email'],)).fetchone()
            has_paid = (p_row['count'] > 0 or b_row['count'] > 0)
            
        login_user(User(user_row['id'], user_row['name'], user_row['email'], role, user_row['avatar_url'], status, is_sa), remember=True)
        
        redirect_url = 'admin.html' if role == 'admin' else 'dashboard.html'
        return jsonify({
            'status': 'success',
            'message': 'Logged in successfully',
            'redirect_url': redirect_url,
            'user': {
                'email': user_row['email'],
                'name': user_row['name'],
                'role': role,
                'is_super_admin': is_sa,
                'avatar_url': user_row['avatar_url'],
                'has_paid': has_paid
            }
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/logout', methods=['GET', 'POST'])
def logout():
    logout_user()
    return jsonify({
        'status': 'success',
        'message': 'Logged out successfully',
        'redirect_url': 'index.html'
    })


@app.route('/api/user-session', methods=['GET'])
def user_session():
    if current_user.is_authenticated:
        verification_status = None
        has_paid = False
        conn = get_db_connection()
        if current_user.role == 'trainer':
            status_row = conn.execute('SELECT verification_status FROM trainer_profiles WHERE user_id = ?', (current_user.id,)).fetchone()
            verification_status = status_row['verification_status'] if status_row else 'pending'
        elif current_user.role == 'learner':
            p_row = conn.execute('''
                SELECT COUNT(*) as count 
                FROM payments p 
                JOIN enrollments e ON p.enrollment_id = e.id 
                WHERE e.learner_id = ? AND p.status = 'completed'
            ''', (current_user.id,)).fetchone()
            b_row = conn.execute('''
                SELECT COUNT(*) as count 
                FROM bookings 
                WHERE LOWER(TRIM(user_email)) = LOWER(TRIM(?)) AND payment_status = 'completed'
            ''', (current_user.email,)).fetchone()
            has_paid = (p_row['count'] > 0 or b_row['count'] > 0)
        conn.close()
            
        return jsonify({
            'logged_in': True,
            'user': {
                'id': current_user.id,
                'name': current_user.name,
                'email': current_user.email,
                'role': current_user.role,
                'avatar_url': current_user.avatar_url,
                'is_super_admin': bool(current_user.is_super_admin),
                'verification_status': verification_status,
                'has_paid': has_paid
            }
        })
    else:
        return jsonify({
            'logged_in': False
        })


@app.route('/api/admin/register-first', methods=['POST'])
def register_first_admin():
    data = request.json or {}
    name = data.get('name')
    email = data.get('email')
    phone = data.get('phone')
    password = data.get('password')
    admin_verify_pass = data.get('admin_verify_password')
    
    admin_password = os.getenv('ADMIN_PASSWORD')
    if admin_verify_pass != admin_password:
        return jsonify({'error': 'Invalid administrator verification security password'}), 401
        
    conn = get_db_connection()
    try:
        admin_count_row = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin'").fetchone()
        if admin_count_row['count'] > 0:
            return jsonify({'error': 'First admin already seeded. Action forbidden.'}), 403
            
        password_hash = generate_password_hash(password)
        cursor = conn.execute('''
            INSERT INTO users (name, email, phone, password_hash, role) 
            VALUES (?, ?, ?, ?, 'admin')
        ''', (name, email, phone, password_hash))
        conn.commit()
        user_id = cursor.lastrowid
        
        # Log in the new admin
        login_user(User(user_id, name, email, 'admin', None), remember=True)
        
        return jsonify({
            'status': 'success',
            'message': 'First Admin account registered and logged in successfully!',
            'redirect_url': 'admin.html'
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/learner/classes', methods=['GET'])
@role_required('learner', 'admin')
def get_learner_classes():
    conn = get_db_connection()
    try:
        enrolls = conn.execute('''
            SELECT e.id as enrollment_id, e.status, e.payment_status,
                   c.title as course_title, c.style, c.level, c.price,
                   b.id as batch_id, b.schedule as batch_schedule, b.mode as batch_mode, b.start_date as batch_start,
                   u.name as trainer_name, u.avatar_url as trainer_avatar
            FROM enrollments e
            JOIN batches b ON e.batch_id = b.id
            JOIN courses c ON b.course_id = c.id
            JOIN users u ON c.trainer_id = u.id
            WHERE e.learner_id = ? AND e.status = 'active'
        ''', (current_user.id,)).fetchall()
        
        classes_list = []
        for row in enrolls:
            e_id = row['enrollment_id']
            # Calculate attendance stats
            att_row = conn.execute('SELECT COUNT(*) as total, SUM(present) as present FROM attendance WHERE enrollment_id = ?', (e_id,)).fetchone()
            total = att_row['total'] if att_row else 0
            present = att_row['present'] if att_row and att_row['present'] else 0
            att_pct = round((present / total) * 100, 1) if total > 0 else 100.0
            
            import json
            try:
                sched = json.loads(row['batch_schedule'])
                sched_str = f"{', '.join(sched.get('days', []))} @ {sched.get('time', '')}"
            except Exception:
                sched_str = row['batch_schedule']
                
            next_session = f"{row['batch_start']} ({sched_str}) via {row['batch_mode'].capitalize()}"
            
            classes_list.append({
                'enrollment_id': e_id,
                'course_title': row['course_title'],
                'style': row['style'],
                'level': row['level'],
                'price': row['price'],
                'trainer_name': row['trainer_name'],
                'trainer_avatar': row['trainer_avatar'],
                'attendance_pct': att_pct,
                'next_session': next_session
            })
            
        return jsonify({'status': 'success', 'classes': classes_list})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/trainers', methods=['GET'])
def get_trainers():
    style = request.args.get('style')
    city = request.args.get('city')
    max_price = request.args.get('max_price')
    
    conn = get_db_connection()
    try:
        rows = conn.execute('''
            SELECT u.id, u.name, u.email, u.avatar_url,
                   tp.bio, tp.specializations, tp.experience_years, tp.hourly_rate, tp.city, tp.rating_avg
            FROM users u
            JOIN trainer_profiles tp ON u.id = tp.user_id
            WHERE u.role = 'trainer' AND tp.verification_status = 'approved'
        ''').fetchall()
        
        trainers_list = []
        for r in rows:
            # Apply filters in Python
            if style and style.lower() not in r['specializations'].lower():
                continue
            if city and city.lower() not in r['city'].lower():
                continue
            if max_price and r['hourly_rate'] > float(max_price):
                continue
                
            trainers_list.append(dict(r))
            
        return jsonify({'status': 'success', 'trainers': trainers_list})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/trainer/<int:trainer_id>', methods=['GET'])
def get_trainer_details(trainer_id):
    conn = get_db_connection()
    try:
        trainer = conn.execute('''
            SELECT u.id, u.name, u.email, u.avatar_url,
                   tp.bio, tp.specializations, tp.experience_years, tp.hourly_rate, tp.city, tp.rating_avg, tp.availability, tp.intro_video_url
            FROM users u
            JOIN trainer_profiles tp ON u.id = tp.user_id
            WHERE u.id = ? AND u.role = 'trainer'
        ''', (trainer_id,)).fetchone()
        
        if not trainer:
            conn.close()
            return jsonify({'error': 'Trainer not found'}), 404
            
        # Get active courses
        courses_rows = conn.execute('SELECT * FROM courses WHERE trainer_id = ? AND is_active = 1', (trainer_id,)).fetchall()
        courses_list = []
        for c in courses_rows:
            # Get batches for each course
            batches_rows = conn.execute('SELECT * FROM batches WHERE course_id = ?', (c['id'],)).fetchall()
            batches_list = [dict(b) for b in batches_rows]
            
            c_dict = dict(c)
            c_dict['batches'] = batches_list
            courses_list.append(c_dict)
            
        # Get reviews
        reviews_rows = conn.execute('''
            SELECT r.rating, r.comment, r.created_at, u.name as learner_name
            FROM reviews r
            JOIN users u ON r.learner_id = u.id
            WHERE r.trainer_id = ?
            ORDER BY r.created_at DESC
        ''', (trainer_id,)).fetchall()
        reviews_list = [dict(rev) for rev in reviews_rows]
        
        t_dict = dict(trainer)
        t_dict['courses'] = courses_list
        t_dict['reviews'] = reviews_list
        
        return jsonify({'status': 'success', 'trainer': t_dict})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/enroll', methods=['POST'])
@role_required('learner', 'admin')
def enroll_in_batch():
    data = request.json or {}
    batch_id = data.get('batch_id')
    
    if not batch_id:
        return jsonify({'error': 'Batch ID is required'}), 400
        
    conn = get_db_connection()
    try:
        # Check annual 8-seat cap
        seats = get_seat_availability(conn)
        if seats['is_full'] and not is_user_seated(conn, current_user.email):
            conn.close()
            return jsonify({'error': 'All 8 annual seats are currently filled. A 9th seat cannot be booked.'}), 409

        # Check if already enrolled in this batch
        existing = conn.execute('SELECT id FROM enrollments WHERE learner_id = ? AND batch_id = ? AND status != "cancelled"', (current_user.id, batch_id)).fetchone()
        if existing:
            conn.close()
            return jsonify({'error': 'You are already enrolled in this batch.'}), 409
            
        # Fetch Batch and Course details
        batch = conn.execute('''
            SELECT b.*, c.price, c.title as course_title 
            FROM batches b 
            JOIN courses c ON b.course_id = c.id 
            WHERE b.id = ?
        ''', (batch_id,)).fetchone()
        
        if not batch:
            conn.close()
            return jsonify({'error': 'Selected batch not found'}), 404
            
        if batch['seats_filled'] >= batch['max_seats']:
            conn.close()
            return jsonify({'error': 'This batch is fully booked.'}), 409
            
        currency = currency_for_visitor(request)
        price = price_from_usd(batch['price'], currency)
        
        if is_mock_razorpay and not simulated_payments:
            return jsonify({'error': PAYMENTS_UNAVAILABLE}), 503

        # Create Razorpay Order
        order_amount_paise = int(price * 100)
        order_id = f"order_mock_{int(time.time())}_{current_user.id}"
        
        if not is_mock_razorpay:
            try:
                razorpay_order = razorpay_client.order.create({
                    'amount': order_amount_paise,
                    'currency': currency,
                    'receipt': f"dds_enroll_{batch_id}_{int(time.time())}",
                    'payment_capture': '1',
                    'notes': {
                        'brand': 'Dhwani Dance School',
                        'website': 'dhwanidanceschool.com',
                        'type': 'batch_enrollment',
                        'course_title': str(batch['course_title'])[:200],
                        'student_email': str(current_user.email)[:200]
                    }
                })
                order_id = razorpay_order['id']
            except Exception as e:
                print("Error creating Razorpay order:", e)
                return jsonify({'error': PAYMENTS_UNAVAILABLE}), 502
                
        # Insert Enrollment (pending_payment state)
        cursor = conn.execute('''
            INSERT INTO enrollments (learner_id, batch_id, status, payment_status)
            VALUES (?, ?, 'pending_payment', 'pending')
        ''', (current_user.id, batch_id))
        enrollment_id = cursor.lastrowid
        
        # Insert Payment record
        conn.execute('''
            INSERT INTO payments (enrollment_id, amount, razorpay_order_id, status)
            VALUES (?, ?, ?, 'pending')
        ''', (enrollment_id, price, order_id))
        
        conn.commit()
        
        return jsonify({
            'status': 'success',
            'order_id': order_id,
            'amount': price,
            'currency': currency,
            'course_title': batch['course_title'],
            'enrollment_id': enrollment_id,
            'key_id': razorpay_key_id,
            'is_mock': simulated_payments
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/verify-enroll-payment', methods=['POST'])
@role_required('learner', 'admin')
def verify_enroll_payment():
    data = request.json or {}
    order_id = data.get('razorpay_order_id')
    payment_id = data.get('razorpay_payment_id')
    signature = data.get('razorpay_signature')
    
    if not order_id or not payment_id:
        return jsonify({'error': 'Order ID or Payment ID missing'}), 400
        
    conn = get_db_connection()
    try:
        payment = conn.execute('SELECT * FROM payments WHERE razorpay_order_id = ?', (order_id,)).fetchone()
        if not payment:
            conn.close()
            return jsonify({'error': 'Payment order reference not found'}), 404
            
        enrollment_id = payment['enrollment_id']
        enrollment = conn.execute('SELECT * FROM enrollments WHERE id = ?', (enrollment_id,)).fetchone()
        if payment['status'] == 'completed':
            return jsonify({'status': 'success', 'message': 'Enrollment payment completed and verified successfully!'})
        
        # Verify transaction signature authenticity
        is_valid = payment_is_genuine(order_id, payment_id, signature)
                
        if is_valid:
            # Update payments & enrollments to active
            conn.execute("UPDATE payments SET status = 'completed', razorpay_payment_id = ? WHERE id = ?", (payment_id, payment['id']))
            conn.execute("UPDATE enrollments SET status = 'active', payment_status = 'completed' WHERE id = ?", (enrollment_id,))
            
            # Increment batch seats filled count
            conn.execute("UPDATE batches SET seats_filled = seats_filled + 1 WHERE id = ?", (enrollment['batch_id'],))
            
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Enrollment payment completed and verified successfully!'})
        else:
            return jsonify({'status': 'failed', 'error': 'Signature verification failed'}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/learner/buy-pass', methods=['POST'])
@role_required('learner')
def learner_buy_pass():
    conn = get_db_connection()
    seats = get_seat_availability(conn)
    already_seated = is_user_seated(conn, current_user.email)
    conn.close()
    if seats['is_full'] and not already_seated:
        return jsonify({'error': 'All 8 annual seats are currently filled. A 9th seat cannot be booked.'}), 409

    currency = currency_for_visitor(request)
    amount = price_for_plan('3-Day Pass', currency)
    promo_code = (request.json or {}).get('promo_code', '') if request.is_json else ''
    if is_test_promo_valid(current_user.email, promo_code):
        currency = 'INR'
        amount = 1
    order_id = f"pass_{int(time.time())}"
    
    if is_mock_razorpay and not simulated_payments:
        return jsonify({'error': PAYMENTS_UNAVAILABLE}), 503
    if simulated_payments:
        return jsonify({
            'status': 'success',
            'is_mock': True,
            'order_id': f"order_mock_{secrets.token_hex(8)}",
            'amount': amount,
            'currency': currency,
            'key_id': 'mock_key'
        })
        
    try:
        order_data = {
            'amount': int(amount * 100),
            'currency': currency,
            'receipt': f"dds_pass_{current_user.id}_{int(time.time())}",
            'payment_capture': 1,
            'notes': {
                'brand': 'Dhwani Dance School',
                'website': 'dhwanidanceschool.com',
                'type': 'trial_pass',
                'student_email': str(current_user.email)[:200]
            }
        }
        rz_order = razorpay_client.order.create(data=order_data)
        return jsonify({
            'status': 'success',
            'is_mock': False,
            'order_id': rz_order['id'],
            'amount': amount,
            'currency': currency,
            'key_id': razorpay_key_id
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/learner/verify-pass', methods=['POST'])
@role_required('learner')
def learner_verify_pass():
    data = request.json or {}
    order_id = data.get('razorpay_order_id')
    payment_id = data.get('razorpay_payment_id')
    signature = data.get('razorpay_signature')
    
    if not order_id or not payment_id:
        return jsonify({'error': 'Missing parameters'}), 400
        
    is_valid = payment_is_genuine(order_id, payment_id, signature)
            
    if not is_valid:
        return jsonify({'error': 'Invalid payment signature'}), 400
        
    try:
        paid_amount = paid_order_amount(order_id, 'trial_pass', current_user.email, 50)
    except Exception as e:
        print('Could not read the Razorpay order:', type(e).__name__)
        return jsonify({'error': 'We could not confirm your payment yet. Do not pay again. Please message us on WhatsApp with payment ID ' + str(payment_id)}), 502
    if paid_amount is None:
        return jsonify({'error': 'This payment is not for this course or account.'}), 400

    conn = get_db_connection()
    try:
        # Lock first, so the same payment cannot be used twice at the same moment.
        conn.execute('BEGIN IMMEDIATE')
        used_by = order_booking_owner(conn, order_id)
        if used_by is not None:
            if used_by == current_user.email.strip().lower():
                return jsonify({'status': 'success', 'message': 'Account activated successfully!'})
            return jsonify({'error': 'This payment has already been used.'}), 409
        pass_ts = int(time.time())
        conn.execute('''
            INSERT INTO bookings (user_email, date, time, timezone, ist_time, plan_name, amount, payment_status, razorpay_order_id)
            VALUES (?, ?, 'Unscheduled', 'Asia/Kolkata', ?, '3-Day Pass', ?, 'completed', ?)
        ''', (current_user.email, f'Pass-{pass_ts}', f'Pass-{pass_ts}', paid_amount, order_id))
        
        conn.execute('''
            INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
            VALUES (?, 'learner_activate_pass', 'users', ?, ?)
        ''', (current_user.id, current_user.id, f"Learner activated account by purchasing Trial Pass. Payment ID: {payment_id}"))
        
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Account activated successfully!'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/learner/upgrade-annual', methods=['POST'])
@role_required('learner', 'admin')
def learner_upgrade_annual():
    data = request.json if request.is_json else {}
    promo_code = (data.get('promo_code') or '').strip()
    selected_country = (data.get('country') or '').strip().upper()

    conn = get_db_connection()
    try:
        already_annual = conn.execute('''
            SELECT 1 FROM bookings
            WHERE LOWER(TRIM(user_email)) = LOWER(TRIM(?))
              AND payment_status = 'completed'
              AND (LOWER(plan_name) LIKE '%certification%' OR LOWER(plan_name) LIKE '%1-year%' OR LOWER(plan_name) LIKE '%year%')
            LIMIT 1
        ''', (current_user.email,)).fetchone()
        if already_annual:
            return jsonify({'error': 'You are already enrolled in the 1-Year Course.'}), 409

        seats = get_seat_availability(conn)
        if seats['is_full'] and not is_user_seated(conn, current_user.email):
            return jsonify({'error': 'All 8 annual seats are currently filled. A 9th seat cannot be booked.'}), 409
    finally:
        conn.close()

    currency = currency_for_visitor(request, selected_country)
    amount = price_for_plan('Certification Year', currency)
    if is_test_promo_valid(current_user.email, promo_code):
        currency = 'INR'
        amount = 1

    if is_mock_razorpay and not simulated_payments:
        return jsonify({'error': PAYMENTS_UNAVAILABLE}), 503
    if simulated_payments:
        return jsonify({
            'status': 'success',
            'is_mock': True,
            'order_id': f"order_mock_{secrets.token_hex(8)}",
            'amount': amount,
            'currency': currency,
            'key_id': 'mock_key'
        })

    try:
        order_data = {
            'amount': int(round(amount * 100)),
            'currency': currency,
            'receipt': f"dds_annual_{current_user.id}_{int(time.time())}",
            'payment_capture': 1,
            'notes': {
                'brand': 'Dhwani Dance School',
                'website': 'dhwanidanceschool.com',
                'type': 'annual_course_upgrade',
                'plan_name': 'Certification Year',
                'student_email': str(current_user.email)[:200]
            }
        }
        rz_order = razorpay_client.order.create(data=order_data)
        return jsonify({
            'status': 'success',
            'is_mock': False,
            'order_id': rz_order['id'],
            'amount': amount,
            'currency': currency,
            'key_id': razorpay_key_id
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/learner/verify-annual-upgrade', methods=['POST'])
@role_required('learner', 'admin')
def learner_verify_annual_upgrade():
    data = request.json or {}
    order_id = data.get('razorpay_order_id')
    payment_id = data.get('razorpay_payment_id')
    signature = data.get('razorpay_signature')

    if not order_id or not payment_id:
        return jsonify({'error': 'Missing parameters'}), 400

    is_valid = payment_is_genuine(order_id, payment_id, signature)

    if not is_valid:
        return jsonify({'error': 'Invalid payment signature'}), 400

    try:
        paid_amount = paid_order_amount(order_id, 'annual_course_upgrade', current_user.email, 2999)
    except Exception as e:
        print('Could not read the Razorpay order:', type(e).__name__)
        return jsonify({'error': 'We could not confirm your payment yet. Do not pay again. Please message us on WhatsApp with payment ID ' + str(payment_id)}), 502
    if paid_amount is None:
        return jsonify({'error': 'This payment is not for this course or account.'}), 400

    conn = get_db_connection()
    try:
        # Lock first, so the same payment cannot be used twice at the same moment.
        conn.execute('BEGIN IMMEDIATE')
        used_by = order_booking_owner(conn, order_id)
        if used_by is not None:
            if used_by == current_user.email.strip().lower():
                return jsonify({'status': 'success', 'message': '1-Year Course booked successfully!'})
            return jsonify({'error': 'This payment has already been used.'}), 409
        pass_ts = int(time.time())
        conn.execute('''
            INSERT INTO bookings (user_email, date, time, timezone, ist_time, plan_name, amount, payment_status, razorpay_order_id)
            VALUES (?, ?, '156 Classes / Year', 'Asia/Kolkata', ?, 'Certification Year', ?, 'completed', ?)
        ''', (current_user.email, f'Annual-Course-{pass_ts}', f'Annual-{pass_ts}', paid_amount, order_id))

        conn.execute('''
            INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
            VALUES (?, 'learner_book_annual_course', 'users', ?, ?)
        ''', (current_user.id, current_user.id, f"Learner upgraded to 1-Year Course. Payment ID: {payment_id}"))

        slot_rows = conn.execute('''
            SELECT date, time, timezone, ist_time FROM bookings
            WHERE LOWER(TRIM(user_email)) = LOWER(TRIM(?))
              AND payment_status = 'completed'
              AND date NOT LIKE 'Annual-Course-%'
            ORDER BY id ASC
        ''', (current_user.email,)).fetchall()
        conn.commit()

        send_whatsapp_notification(
            name=current_user.name,
            email=current_user.email,
            slots=[dict(r) for r in slot_rows] if slot_rows else [{'date': f'Annual-Course-{pass_ts}', 'time': '156 Classes / Year', 'ist_time': 'Annual Plan'}],
            tz=slot_rows[0]['timezone'] if slot_rows else 'Asia/Kolkata'
        )
        return jsonify({'status': 'success', 'message': '1-Year Course booked successfully!'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/learner/trial-slots', methods=['GET'])
@role_required('learner', 'admin')
def get_learner_trial_slots():
    conn = get_db_connection()
    try:
        rows = conn.execute('''
            SELECT id, user_email, date, time, timezone, ist_time, plan_name, amount, payment_status, class_status, razorpay_order_id, created_at
            FROM bookings
            WHERE LOWER(TRIM(user_email)) = LOWER(TRIM(?)) AND payment_status = 'completed'
            ORDER BY id ASC
        ''', (current_user.email,)).fetchall()
        return jsonify({'status': 'success', 'bookings': [dict(r) for r in rows]})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/learner/bookings', methods=['GET'])
@role_required('learner', 'admin')
def get_learner_bookings():
    conn = get_db_connection()
    try:
        rows = conn.execute('''
            SELECT e.id as enrollment_id, e.status as enrollment_status, e.enrolled_at,
                   c.title as course_title, c.price,
                   p.razorpay_order_id, p.razorpay_payment_id, p.status as payment_status
            FROM enrollments e
            JOIN batches b ON e.batch_id = b.id
            JOIN courses c ON b.course_id = c.id
            LEFT JOIN payments p ON e.id = p.enrollment_id
            WHERE e.learner_id = ?
            ORDER BY e.enrolled_at DESC
        ''', (current_user.id,)).fetchall()
        
        bookings = [dict(r) for r in rows]
        return jsonify({'status': 'success', 'bookings': bookings})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/learner/profile', methods=['POST'])
@role_required('learner', 'admin')
def update_learner_profile():
    data = request.json or {}
    goals = data.get('goals')
    preferred_style = data.get('preferred_style')
    level = data.get('level')
    
    conn = get_db_connection()
    try:
        conn.execute('''
            INSERT INTO learner_profiles (user_id, goals, preferred_style, level)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                goals = excluded.goals,
                preferred_style = excluded.preferred_style,
                level = excluded.level
        ''', (current_user.id, goals, preferred_style, level))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Learner profile updated successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/trainer/overview', methods=['GET'])
@role_required('trainer', 'admin')
def get_trainer_overview():
    conn = get_db_connection()
    try:
        t_id = current_user.id
        
        # 1. Active students count
        stud_row = conn.execute('''
            SELECT COUNT(DISTINCT e.learner_id) as count 
            FROM enrollments e 
            JOIN batches b ON e.batch_id = b.id 
            JOIN courses c ON b.course_id = c.id 
            WHERE c.trainer_id = ? AND e.status = 'active'
        ''', (t_id,)).fetchone()
        
        # 2. Total courses
        courses_row = conn.execute('SELECT COUNT(*) as count FROM courses WHERE trainer_id = ?', (t_id,)).fetchone()
        
        # 3. Monthly earnings (80% of completed course payments)
        earnings_row = conn.execute('''
            SELECT SUM(p.amount) as total 
            FROM payments p 
            JOIN enrollments e ON p.enrollment_id = e.id 
            JOIN batches b ON e.batch_id = b.id 
            JOIN courses c ON b.course_id = c.id 
            WHERE c.trainer_id = ? AND p.status = 'completed'
        ''', (t_id,)).fetchone()
        earnings = round(earnings_row['total'] * 0.8, 2) if earnings_row and earnings_row['total'] else 0.0
        
        # 4. Average rating
        rating_row = conn.execute('SELECT rating_avg FROM trainer_profiles WHERE user_id = ?', (t_id,)).fetchone()
        rating = rating_row['rating_avg'] if rating_row and rating_row['rating_avg'] else 5.0
        
        # 5. Today's scheduled classes (mock or trial slots matching current date)
        import datetime
        today_str = datetime.date.today().strftime('%a %b %d %Y') # e.g. "Thu Aug 06 2026"
        
        slots_row = conn.execute("SELECT COUNT(*) as count FROM bookings WHERE date LIKE ? AND class_status = 'scheduled'", (f"%{today_str}%",)).fetchone()
        today_classes = slots_row['count'] if slots_row else 0
        
        return jsonify({
            'status': 'success',
            'overview': {
                'active_students': stud_row['count'] if stud_row else 0,
                'total_courses': courses_row['count'] if courses_row else 0,
                'monthly_earnings': earnings,
                'average_rating': rating,
                'today_classes': today_classes
            }
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/trainer/courses', methods=['GET', 'POST'])
@role_required('trainer', 'admin')
def trainer_courses():
    conn = get_db_connection()
    t_id = current_user.id
    
    if request.method == 'GET':
        try:
            courses_rows = conn.execute('SELECT * FROM courses WHERE trainer_id = ?', (t_id,)).fetchall()
            courses_list = []
            for c in courses_rows:
                batches_rows = conn.execute('SELECT * FROM batches WHERE course_id = ?', (c['id'],)).fetchall()
                c_dict = dict(c)
                c_dict['batches'] = [dict(b) for b in batches_rows]
                courses_list.append(c_dict)
            return jsonify({'status': 'success', 'courses': courses_list})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()
            
    elif request.method == 'POST':
        data = request.json or {}
        title = data.get('title')
        description = data.get('description')
        style = data.get('style')
        level = data.get('level')
        duration = data.get('duration_weeks', 8)
        price = data.get('price', 0.0)
        thumbnail_data = data.get('thumbnail_data') # base64
        
        if not title or not price:
            conn.close()
            return jsonify({'error': 'Course Title and Price are required'}), 400
            
        thumbnail_url = 'static/img/course_bh.jpg' # default
        
        if thumbnail_data:
            try:
                if ',' in thumbnail_data:
                    thumbnail_data = thumbnail_data.split(',')[1]
                import base64
                import hashlib
                img_bytes = base64.b64decode(thumbnail_data)
                
                os.makedirs('static/uploads/courses', exist_ok=True)
                img_hash = hashlib.md5(f"{title}_{time.time()}".encode('utf-8')).hexdigest()
                filename = f"{img_hash}.png"
                filepath = os.path.join('static', 'uploads', 'courses', filename)
                
                with open(filepath, 'wb') as f:
                    f.write(img_bytes)
                thumbnail_url = f"static/uploads/courses/{filename}"
            except Exception as e:
                print("Error saving course thumbnail image:", e)
                
        try:
            cursor = conn.execute('''
                INSERT INTO courses (trainer_id, title, description, style, level, duration_weeks, price, thumbnail_url, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
            ''', (t_id, title, description, style, level, duration, price, thumbnail_url))
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Course registered successfully', 'course_id': cursor.lastrowid})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()


@app.route('/api/trainer/batches', methods=['POST'])
@role_required('trainer', 'admin')
def trainer_create_batch():
    data = request.json or {}
    course_id = data.get('course_id')
    schedule = data.get('schedule') # json string or dict
    mode = data.get('mode', 'online')
    max_seats = data.get('max_seats', 15)
    start_date = data.get('start_date')
    
    if not course_id or not schedule or not start_date:
        return jsonify({'error': 'Course ID, schedule layout, and start date are required'}), 400
        
    import json
    if isinstance(schedule, dict):
        schedule = json.dumps(schedule)
        
    conn = get_db_connection()
    try:
        # Verify trainer owns the course
        course = conn.execute('SELECT trainer_id FROM courses WHERE id = ?', (course_id,)).fetchone()
        if not course or course['trainer_id'] != current_user.id:
            conn.close()
            return jsonify({'error': 'Unauthorized course selection'}), 403
            
        conn.execute('''
            INSERT INTO batches (course_id, schedule, mode, max_seats, seats_filled, start_date)
            VALUES (?, ?, ?, ?, 0, ?)
        ''', (course_id, schedule, mode, max_seats, start_date))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Course batch schedule added successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/trainer/students', methods=['GET'])
@approved_trainer_required
def trainer_students_roster():
    conn = get_db_connection()
    t_id = current_user.id
    try:
        rows = conn.execute('''
            SELECT u.id as learner_id, u.name, u.email, u.phone, c.title as course_title, e.id as enrollment_id
            FROM enrollments e
            JOIN users u ON e.learner_id = u.id
            JOIN batches b ON e.batch_id = b.id
            JOIN courses c ON b.course_id = c.id
            WHERE c.trainer_id = ? AND e.status = 'active'
        ''', (t_id,)).fetchall()
        
        roster = []
        for r in rows:
            enroll_id = r['enrollment_id']
            # Calculate attendance stats
            att_row = conn.execute('SELECT COUNT(*) as total, SUM(present) as present FROM attendance WHERE enrollment_id = ?', (enroll_id,)).fetchone()
            total = att_row['total'] if att_row else 0
            present = att_row['present'] if att_row and att_row['present'] else 0
            att_pct = round((present / total) * 100, 1) if total > 0 else 100.0
            
            r_dict = dict(r)
            r_dict['attendance_pct'] = att_pct
            roster.append(r_dict)
            
        return jsonify({'status': 'success', 'students': roster})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/trainer/attendance', methods=['GET', 'POST'])
@approved_trainer_required
def trainer_attendance_controller():
    conn = get_db_connection()
    
    if request.method == 'GET':
        batch_id = request.args.get('batch_id')
        date = request.args.get('date')
        
        if not batch_id or not date:
            conn.close()
            return jsonify({'error': 'Batch ID and Date parameters are required'}), 400
            
        try:
            # Get enrolled students
            students = conn.execute('''
                SELECT e.id as enrollment_id, u.name, u.email
                FROM enrollments e
                JOIN users u ON e.learner_id = u.id
                WHERE e.batch_id = ? AND e.status = 'active'
            ''', (batch_id,)).fetchall()
            
            checklist = []
            for s in students:
                att_record = conn.execute('SELECT present FROM attendance WHERE enrollment_id = ? AND session_date = ?', (s['enrollment_id'], date)).fetchone()
                
                checklist.append({
                    'enrollment_id': s['enrollment_id'],
                    'name': s['name'],
                    'email': s['email'],
                    'marked': att_record is not None,
                    'present': att_record['present'] == 1 if att_record else False
                })
                
            return jsonify({'status': 'success', 'checklist': checklist})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()
            
    elif request.method == 'POST':
        data = request.json or {}
        batch_id = data.get('batch_id')
        date = data.get('date')
        records = data.get('records', []) # list of { enrollment_id, present }
        
        if not batch_id or not date:
            conn.close()
            return jsonify({'error': 'Batch ID and Date are required'}), 400
            
        try:
            for r in records:
                e_id = r['enrollment_id']
                present = 1 if r['present'] else 0
                
                # Check if already marked
                existing = conn.execute('SELECT id FROM attendance WHERE enrollment_id = ? AND session_date = ?', (e_id, date)).fetchone()
                if existing:
                    conn.execute('UPDATE attendance SET present = ? WHERE id = ?', (present, existing['id']))
                else:
                    conn.execute('INSERT INTO attendance (enrollment_id, session_date, present, marked_by) VALUES (?, ?, ?, ?)', (e_id, date, present, current_user.id))
            
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Attendance registered successfully'})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()


@app.route('/api/trainer/messages', methods=['GET', 'POST'])
@approved_trainer_required
def trainer_messages():
    conn = get_db_connection()
    t_id = current_user.id
    
    if request.method == 'GET':
        try:
            # Retrieve all chat history logs involving this trainer
            rows = conn.execute('''
                SELECT m.id, m.sender_id, m.receiver_id, m.content, m.sent_at, m.read_at,
                       u.name as sender_name, u2.name as receiver_name
                FROM messages m
                JOIN users u ON m.sender_id = u.id
                JOIN users u2 ON m.receiver_id = u2.id
                WHERE m.sender_id = ? OR m.receiver_id = ?
                ORDER BY m.sent_at ASC
            ''', (t_id, t_id)).fetchall()
            
            # Organize messages into conversations
            conversations = {}
            for r in rows:
                partner_id = r['receiver_id'] if r['sender_id'] == t_id else r['sender_id']
                partner_name = r['receiver_name'] if r['sender_id'] == t_id else r['sender_name']
                
                if partner_id not in conversations:
                    conversations[partner_id] = {
                        'partner_id': partner_id,
                        'partner_name': partner_name,
                        'messages': []
                    }
                conversations[partner_id]['messages'].append(dict(r))
                
            return jsonify({'status': 'success', 'conversations': list(conversations.values())})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()
            
    elif request.method == 'POST':
        data = request.json or {}
        receiver_id = data.get('receiver_id')
        content = data.get('content')
        
        if not receiver_id or not content:
            conn.close()
            return jsonify({'error': 'Receiver ID and content are required'}), 400
            
        try:
            conn.execute('INSERT INTO messages (sender_id, receiver_id, content) VALUES (?, ?, ?)', (t_id, receiver_id, content))
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Message sent successfully'})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()


@app.route('/api/trainer/earnings', methods=['GET'])
@approved_trainer_required
def get_trainer_earnings():
    conn = get_db_connection()
    t_id = current_user.id
    try:
        rows = conn.execute('''
            SELECT p.id as payment_id, p.amount, p.created_at, p.status, c.title as course_title, u.name as learner_name
            FROM payments p
            JOIN enrollments e ON p.enrollment_id = e.id
            JOIN batches b ON e.batch_id = b.id
            JOIN courses c ON b.course_id = c.id
            JOIN users u ON e.learner_id = u.id
            WHERE c.trainer_id = ?
            ORDER BY p.created_at DESC
        ''', (t_id,)).fetchall()
        
        earnings_list = []
        for r in rows:
            r_dict = dict(r)
            # trainer payout represents 80% of course revenue
            r_dict['payout'] = round(r['amount'] * 0.8, 2)
            earnings_list.append(r_dict)
            
        return jsonify({'status': 'success', 'earnings': earnings_list})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/trainer/profile', methods=['GET', 'POST'])
@role_required('trainer', 'admin')
def trainer_profile_controller():
    conn = get_db_connection()
    t_id = current_user.id
    
    if request.method == 'GET':
        try:
            profile = conn.execute('''
                SELECT u.name, u.email, u.phone, u.avatar_url,
                       tp.bio, tp.specializations, tp.experience_years, tp.hourly_rate, tp.city, tp.availability, tp.verification_status, tp.intro_video_url
                FROM users u
                JOIN trainer_profiles tp ON u.id = tp.user_id
                WHERE u.id = ?
            ''', (t_id,)).fetchone()
            return jsonify({'status': 'success', 'profile': dict(profile) if profile else {}})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()
            
    elif request.method == 'POST':
        data = request.json or {}
        bio = data.get('bio')
        specs = data.get('specializations')
        exp = data.get('experience_years', 0)
        rate = data.get('hourly_rate', 0.0)
        city = data.get('city')
        avail = data.get('availability') # JSON text
        video_url = data.get('intro_video_url')
        
        import json
        if isinstance(avail, (dict, list)):
            avail = json.dumps(avail)
            
        try:
            conn.execute('''
                INSERT INTO trainer_profiles (user_id, bio, specializations, experience_years, hourly_rate, city, availability, intro_video_url, verification_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    bio = excluded.bio,
                    specializations = excluded.specializations,
                    experience_years = excluded.experience_years,
                    hourly_rate = excluded.hourly_rate,
                    city = excluded.city,
                    availability = excluded.availability,
                    intro_video_url = excluded.intro_video_url
            ''', (t_id, bio, specs, exp, rate, city, avail, video_url,
                  'approved' if current_user.role == 'admin' else 'pending'))
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Trainer profile updated successfully'})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()


        try:
            conn.execute('''
                INSERT INTO trainer_profiles (user_id, bio, specializations, experience_years, hourly_rate, city, availability, intro_video_url, verification_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    bio = excluded.bio,
                    specializations = excluded.specializations,
                    experience_years = excluded.experience_years,
                    hourly_rate = excluded.hourly_rate,
                    city = excluded.city,
                    availability = excluded.availability,
                    intro_video_url = excluded.intro_video_url
            ''', (t_id, bio, specs, exp, rate, city, avail, video_url,
                  'approved' if current_user.role == 'admin' else 'pending'))
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Trainer profile updated successfully'})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()


def check_db_schema_upgrades():
    conn = get_db_connection()
    try:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                phone TEXT DEFAULT NULL,
                password_hash TEXT DEFAULT NULL,
                role TEXT NOT NULL DEFAULT 'learner',
                avatar_url TEXT DEFAULT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                is_super_admin INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active'
            );
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_email TEXT,
                date TEXT NOT NULL,
                time TEXT NOT NULL,
                timezone TEXT NOT NULL,
                ist_time TEXT NOT NULL,
                plan_name TEXT NOT NULL,
                amount INTEGER NOT NULL,
                payment_status TEXT NOT NULL DEFAULT 'pending',
                class_status TEXT NOT NULL DEFAULT 'scheduled',
                razorpay_order_id TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(date, ist_time),
                FOREIGN KEY(user_email) REFERENCES users(email)
            );
            CREATE TABLE IF NOT EXISTS queries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                status TEXT NOT NULL DEFAULT 'new'
            );
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                endpoint TEXT NOT NULL UNIQUE,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS demo_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                student_age TEXT NOT NULL,
                country TEXT NOT NULL,
                whatsapp TEXT NOT NULL,
                preferred_time TEXT,
                timezone TEXT,
                source TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS trainer_profiles (
                user_id INTEGER PRIMARY KEY,
                bio TEXT DEFAULT NULL,
                specializations TEXT DEFAULT NULL,
                experience_years INTEGER DEFAULT 0,
                hourly_rate REAL DEFAULT 0.0,
                city TEXT DEFAULT NULL,
                availability TEXT DEFAULT NULL,
                verification_status TEXT NOT NULL DEFAULT 'pending',
                rating_avg REAL DEFAULT 0.0,
                intro_video_url TEXT DEFAULT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS learner_profiles (
                user_id INTEGER PRIMARY KEY,
                goals TEXT DEFAULT NULL,
                preferred_style TEXT DEFAULT NULL,
                level TEXT DEFAULT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trainer_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT DEFAULT NULL,
                style TEXT DEFAULT NULL,
                level TEXT DEFAULT NULL,
                duration_weeks INTEGER DEFAULT 0,
                price_type TEXT NOT NULL DEFAULT 'paid',
                price REAL DEFAULT 0.0,
                thumbnail_url TEXT DEFAULT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                is_featured INTEGER DEFAULT 0,
                FOREIGN KEY(trainer_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_id INTEGER NOT NULL,
                schedule TEXT DEFAULT NULL,
                mode TEXT NOT NULL DEFAULT 'online',
                max_seats INTEGER DEFAULT 0,
                seats_filled INTEGER DEFAULT 0,
                start_date TEXT DEFAULT NULL,
                FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS enrollments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                learner_id INTEGER NOT NULL,
                batch_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending_payment',
                payment_status TEXT NOT NULL DEFAULT 'pending',
                enrolled_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(learner_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(batch_id) REFERENCES batches(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                enrollment_id INTEGER NOT NULL,
                session_date TEXT NOT NULL,
                present INTEGER NOT NULL DEFAULT 0,
                marked_by INTEGER NOT NULL,
                FOREIGN KEY(enrollment_id) REFERENCES enrollments(id) ON DELETE CASCADE,
                FOREIGN KEY(marked_by) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                enrollment_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                razorpay_order_id TEXT DEFAULT NULL,
                razorpay_payment_id TEXT DEFAULT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                commission_pct REAL DEFAULT 0.0,
                trainer_payout REAL DEFAULT 0.0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(enrollment_id) REFERENCES enrollments(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                learner_id INTEGER NOT NULL,
                trainer_id INTEGER NOT NULL,
                course_id INTEGER NOT NULL,
                rating REAL NOT NULL,
                comment TEXT DEFAULT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(learner_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(trainer_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                read_at DATETIME DEFAULT NULL,
                FOREIGN KEY(sender_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(receiver_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT DEFAULT NULL,
                content TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS admin_audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                target_type TEXT DEFAULT NULL,
                target_id INTEGER DEFAULT NULL,
                details TEXT DEFAULT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(admin_id) REFERENCES users(id) ON DELETE CASCADE
            );
        ''')
        cursor = conn.cursor()
        
        # 1. Add is_super_admin to users if missing
        cursor.execute("PRAGMA table_info(users)")
        columns = [c['name'] for c in cursor.fetchall()]
        if 'is_super_admin' not in columns:
            print("Upgrading database schema: Adding is_super_admin to users...")
            conn.execute("ALTER TABLE users ADD COLUMN is_super_admin INTEGER DEFAULT 0")
            conn.commit()
            
        # 2. Add status to users if missing
        if 'status' not in columns:
            print("Upgrading database schema: Adding status to users...")
            conn.execute("ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
            conn.commit()

        # Add status to contact messages if missing
        cursor.execute("PRAGMA table_info(queries)")
        if 'status' not in [c['name'] for c in cursor.fetchall()]:
            conn.execute("ALTER TABLE queries ADD COLUMN status TEXT NOT NULL DEFAULT 'new'")
            conn.commit()

        # 3. Add is_featured to courses if missing
        cursor.execute("PRAGMA table_info(courses)")
        course_cols = [c['name'] for c in cursor.fetchall()]
        if 'is_featured' not in course_cols:
            print("Upgrading database schema: Adding is_featured to courses...")
            conn.execute("ALTER TABLE courses ADD COLUMN is_featured INTEGER DEFAULT 0")
            conn.commit()
            
        # 4. Create settings table if missing
        conn.execute('''
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        ''')
        conn.commit()
        
        # Seed default settings
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('commission_pct', '20')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('featured_course_slots', '[]')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('announcement_banner', 'Welcome to Dhwani Classical Dance School!')")
        conn.commit()
        
        # Ensure super admin exists
        cursor.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin'")
        admin_count = cursor.fetchone()['count']
        if admin_count == 0:
            import secrets
            random_admin_pass = secrets.token_urlsafe(18)
            hashed_p = generate_password_hash(random_admin_pass)
            conn.execute('''
                INSERT INTO users (name, email, password_hash, role, is_super_admin, status)
                VALUES ('Super Admin', 'admin@dhwanidanceschool.com', ?, 'admin', 1, 'active')
            ''', (hashed_p,))
            conn.commit()
            print("Seeded default super admin with randomly generated password. Credentials saved to admin_password.txt")
            try:
                dest_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'admin_password.txt')
                with open(dest_path, 'w') as f:
                    f.write(f"EMAIL: admin@dhwanidanceschool.com\nPASSWORD: {random_admin_pass}\n")
            except Exception as e:
                print("Failed to save credentials file:", e)
        else:
            # Only recover from having no usable super admin. Changing every admin here
            # would undo a suspension each time the server restarts.
            active = conn.execute("SELECT 1 FROM users WHERE role = 'admin' AND is_super_admin = 1 AND status = 'active' LIMIT 1").fetchone()
            if not active:
                conn.execute("UPDATE users SET is_super_admin = 1, status = 'active' WHERE id = (SELECT MIN(id) FROM users WHERE role = 'admin')")
                conn.commit()
            
        # 5. Create trainer_applications table if missing
        conn.execute('''
            CREATE TABLE IF NOT EXISTS trainer_applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                phone TEXT NOT NULL,
                bio TEXT,
                city TEXT,
                experience_years INTEGER NOT NULL,
                education TEXT NOT NULL,
                cv_url TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.commit()
        
        # 6. Offline Classes & Teacher Daily Planner module tables
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS offline_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_code TEXT NOT NULL UNIQUE,
                sort_order INTEGER NOT NULL DEFAULT 0,
                session_group TEXT NOT NULL DEFAULT 'evening',
                name TEXT NOT NULL,
                audience TEXT NOT NULL,
                dance_forms TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                time_label TEXT NOT NULL,
                days_of_week TEXT NOT NULL DEFAULT 'mon,wed,sat',
                teacher_name TEXT NOT NULL DEFAULT 'Shweta',
                teacher_email TEXT DEFAULT '',
                teacher_phone TEXT DEFAULT '',
                current_track TEXT DEFAULT '',
                current_notes TEXT DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 1,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS offline_lesson_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL,
                class_date TEXT NOT NULL,
                current_topic TEXT DEFAULT '',
                next_plan TEXT NOT NULL DEFAULT '',
                homework_or_notes TEXT DEFAULT '',
                song_or_reference TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'planned',
                teacher_notes TEXT DEFAULT '',
                reminder_sent_at DATETIME DEFAULT NULL,
                whatsapp_sent_at DATETIME DEFAULT NULL,
                updated_by INTEGER DEFAULT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                completed_at DATETIME DEFAULT NULL,
                UNIQUE(batch_id, class_date),
                FOREIGN KEY(batch_id) REFERENCES offline_batches(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS offline_push_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                auto_key TEXT UNIQUE,
                target_date TEXT NOT NULL,
                channel TEXT NOT NULL,
                sent_count INTEGER NOT NULL DEFAULT 0,
                trigger_type TEXT NOT NULL DEFAULT 'auto',
                summary TEXT DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );
        ''')

        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('offline_teacher_name', 'Shweta')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('offline_teacher_email', '')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('offline_teacher_phone', '')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('offline_reminder_hour_ist', '18')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('offline_auto_remind', '1')")

        default_offline_batches = [
            ('morning-ladies-semi', 1, 'morning', 'Morning Ladies Batch', 'Ladies',
             'Semi-Classical & Bollywood', '10:30', '11:30', '10:30 AM – 11:30 AM', 'mon,wed,sat', 'Shweta'),
            ('morning-ladies-bn', 2, 'morning', 'Morning Ladies Batch', 'Ladies',
             'Bharatanatyam', '11:30', '12:30', '11:30 AM – 12:30 PM', 'mon,wed,sat', 'Shweta'),
            ('evening-ladies-semi', 3, 'evening', 'Evening Ladies Batch', 'Ladies',
             'Semi-Classical & Bollywood', '16:00', '17:00', '4:00 PM – 5:00 PM', 'mon,wed,sat', 'Shweta'),
            ('evening-kids', 4, 'evening', 'Kids Batch', 'Kids',
             'Bharatanatyam & Bollywood', '17:00', '18:00', '5:00 PM – 6:00 PM', 'mon,wed,sat', 'Shweta'),
            ('evening-girls-bn', 5, 'evening', 'Girls Batch', 'Girls',
             'Bharatanatyam only', '18:00', '19:00', '6:00 PM – 7:00 PM', 'mon,wed,sat', 'Shweta'),
            ('evening-working-ladies', 6, 'evening', 'Working Ladies Batch', 'Working Ladies',
             'Bharatanatyam, Semi-Classical & Bollywood (Mix)', '19:00', '20:00', '7:00 PM – 8:00 PM', 'mon,wed,sat', 'Shweta'),
        ]
        conn.executemany('''
            INSERT OR IGNORE INTO offline_batches (
                batch_code, sort_order, session_group, name, audience, dance_forms,
                start_time, end_time, time_label, days_of_week, teacher_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', default_offline_batches)
        conn.commit()

        # Ensure CV folder exists
        os.makedirs('static/uploads/cvs', exist_ok=True)

        # Sync optional reviewer account password configured privately via env vars
        reviewer_email = (os.getenv('TEST_REVIEWER_EMAIL') or '').strip().lower()
        reviewer_password = (os.getenv('TEST_REVIEWER_PASSWORD') or '').strip()
        if reviewer_email and reviewer_password:
            hashed_rev = generate_password_hash(reviewer_password)
            rev_row = conn.execute(
                "SELECT id FROM users WHERE LOWER(TRIM(email)) = ?",
                (reviewer_email,)
            ).fetchone()
            if rev_row:
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hashed_rev, rev_row['id']))
            else:
                cur_rev = conn.execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'learner')",
                    ('Pallavi Reviewer', reviewer_email, hashed_rev)
                )
                conn.execute("INSERT OR IGNORE INTO learner_profiles (user_id) VALUES (?)", (cur_rev.lastrowid,))
            conn.commit()
            
    except Exception as e:
        print("Schema upgrade warning:", e)
    finally:
        conn.close()


@app.route('/api/trainer/apply', methods=['POST'])
def trainer_apply():
    name = request.form.get('name')
    email = request.form.get('email')
    phone = request.form.get('phone')
    bio = request.form.get('bio')
    city = request.form.get('city')
    exp_years = request.form.get('experience_years')
    education = request.form.get('education')
    
    cv_file = request.files.get('cv')
    if not (name and email and phone and exp_years and education and cv_file):
        return jsonify({'error': 'Required form parameters or CV file missing'}), 400
        
    try:
        exp_years = int(exp_years)
    except ValueError:
        return jsonify({'error': 'Experience years must be a valid integer'}), 400
        
    # Standard security checks on CV extension
    filename = secure_filename(cv_file.filename)
    if not filename.lower().endswith(('.pdf', '.docx', '.doc')):
        return jsonify({'error': 'Only PDF or Word documents (.docx, .doc) are accepted for CV uploads'}), 400
        
    # Save CV
    cv_filename = f"cv_{int(time.time())}_{filename}"
    cv_path = os.path.join('static', 'uploads', 'cvs', cv_filename)
    os.makedirs(os.path.dirname(cv_path), exist_ok=True)
    cv_file.save(cv_path)
    
    cv_url = f"/static/uploads/cvs/{cv_filename}"
    
    conn = get_db_connection()
    try:
        # Check if already applied
        existing = conn.execute("SELECT id FROM trainer_applications WHERE email = ?", (email,)).fetchone()
        if existing:
            return jsonify({'error': 'An application has already been submitted under this email address'}), 409
            
        conn.execute('''
            INSERT INTO trainer_applications (name, email, phone, bio, city, experience_years, education, cv_url, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
        ''', (name, email, phone, bio, city, exp_years, education, cv_url))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Your application was submitted successfully! Candidates meeting qualifications (Master\'s in Bharatanatyam, 5+ years of experience) will be reviewed by admin.'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/applications', methods=['GET'])
@role_required('admin')
def get_applications():
    conn = get_db_connection()
    apps = conn.execute("SELECT * FROM trainer_applications ORDER BY created_at DESC").fetchall()
    conn.close()
    return jsonify([dict(a) for a in apps])


@app.route('/api/admin/applications/verify', methods=['POST'])
@role_required('admin')
def verify_application():
    data = request.json or {}
    app_id = data.get('application_id')
    action = data.get('action') # 'approve' or 'reject'
    
    if not (app_id and action):
        return jsonify({'error': 'Missing parameters'}), 400
        
    conn = get_db_connection()
    try:
        app_row = conn.execute("SELECT * FROM trainer_applications WHERE id = ?", (app_id,)).fetchone()
        if not app_row:
            return jsonify({'error': 'Application not found'}), 404
            
        if app_row['status'] != 'pending':
            return jsonify({'error': 'Application has already been verified'}), 400
            
        if action == 'approve':
            # Create user account for trainer
            from werkzeug.security import generate_password_hash
            import secrets
            # Generate a secure temporary password
            temp_pass = secrets.token_urlsafe(10)
            hashed_p = generate_password_hash(temp_pass)
            
            # Check if user already exists
            existing_user = conn.execute("SELECT id FROM users WHERE email = ?", (app_row['email'],)).fetchone()
            if existing_user:
                conn.execute("UPDATE users SET role = 'trainer', status = 'active' WHERE id = ?", (existing_user['id'],))
                user_id = existing_user['id']
            else:
                cursor = conn.execute('''
                    INSERT INTO users (name, email, password_hash, role, status)
                    VALUES (?, ?, ?, 'trainer', 'active')
                ''', (app_row['name'], app_row['email'], hashed_p))
                user_id = cursor.lastrowid
                
            # Create trainer profile (trainers do NOT set rate - set standard default platform rate 30.0)
            conn.execute('''
                INSERT INTO trainer_profiles (user_id, bio, specializations, experience_years, hourly_rate, city, availability, verification_status)
                VALUES (?, ?, 'Bharatanatyam', ?, 30.0, ?, '{}', 'approved')
                ON CONFLICT(user_id) DO UPDATE SET
                    bio = excluded.bio,
                    specializations = excluded.specializations,
                    experience_years = excluded.experience_years,
                    hourly_rate = excluded.hourly_rate,
                    city = excluded.city,
                    verification_status = 'approved'
            ''', (user_id, app_row['bio'], app_row['experience_years'], app_row['city']))
            
            # Update application status
            conn.execute("UPDATE trainer_applications SET status = 'approved' WHERE id = ?", (app_id,))
            
            # Write to admin audit log
            conn.execute('''
                INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
                VALUES (?, 'approve_trainer_application', 'trainer_applications', ?, ?)
            ''', (current_user.id, app_id, f"Approved application for {app_row['email']}. Temporary Password: {temp_pass}"))
            
            conn.commit()
            
            # Write it to local credentials log file
            try:
                dest_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'trainer_passwords_log.txt')
                with open(dest_path, 'a') as f:
                    f.write(f"TRAINER: {app_row['email']} | TEMP_PASSWORD: {temp_pass}\n")
            except Exception as e:
                print("Failed to save trainer password log:", e)
                
            return jsonify({'status': 'success', 'message': f"Application approved! Trainer account created with temporary password: {temp_pass}"})
            
        elif action == 'reject':
            conn.execute("UPDATE trainer_applications SET status = 'rejected' WHERE id = ?", (app_id,))
            conn.execute('''
                INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
                VALUES (?, 'reject_trainer_application', 'trainer_applications', ?, 'Application rejected')
            ''', (current_user.id, app_id))
            conn.commit()
            return jsonify({'status': 'success', 'message': 'Application rejected successfully.'})
            
        else:
            return jsonify({'error': 'Invalid action'}), 400
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/overview', methods=['GET'])
@role_required('admin')
def get_admin_overview():
    conn = get_db_connection()
    try:
        # Total users split
        users_rows = conn.execute("SELECT role, COUNT(*) as count FROM users GROUP BY role").fetchall()
        users_split = {r['role']: r['count'] for r in users_rows}
        
        # Active courses
        active_courses = conn.execute("SELECT COUNT(*) as count FROM courses WHERE is_active = 1").fetchone()['count']
        
        # Revenue current vs last month
        rev_cur = conn.execute("SELECT SUM(amount) as total FROM payments WHERE status = 'completed' AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')").fetchone()['total'] or 0.0
        rev_last = conn.execute("SELECT SUM(amount) as total FROM payments WHERE status = 'completed' AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now', '-1 month')").fetchone()['total'] or 0.0
        
        pending_approvals = conn.execute("SELECT COUNT(*) as count FROM trainer_profiles WHERE verification_status = 'pending'").fetchone()['count']
        active_enrollments = conn.execute("SELECT COUNT(*) as count FROM enrollments WHERE status = 'active'").fetchone()['count']
        
        # Revenue chart last 6 months
        chart_rows = conn.execute('''
            SELECT strftime('%Y-%m', created_at) as month, SUM(amount) as revenue 
            FROM payments 
            WHERE status = 'completed' 
            GROUP BY month 
            ORDER BY month DESC 
            LIMIT 6
        ''').fetchall()
        revenue_chart = [{'month': r['month'], 'revenue': r['revenue'] or 0.0} for r in reversed(chart_rows)]
        
        # Needs attention
        pending_trainers = conn.execute('''
            SELECT u.id, u.name, u.email, tp.city, tp.experience_years 
            FROM users u 
            JOIN trainer_profiles tp ON u.id = tp.user_id 
            WHERE tp.verification_status = 'pending'
        ''').fetchall()
        
        flagged_reviews = conn.execute('''
            SELECT r.id, r.rating, r.comment, u.name as learner_name, c.title as course_title
            FROM reviews r
            JOIN users u ON r.learner_id = u.id
            JOIN courses c ON r.course_id = c.id
            WHERE r.rating <= 2.0
        ''').fetchall()
        
        recent_activity = conn.execute('''
            SELECT action, details, created_at 
            FROM admin_audit_log 
            ORDER BY created_at DESC 
            LIMIT 10
        ''').fetchall()
        
        return jsonify({
            'status': 'success',
            'kpis': {
                'users_split': users_split,
                'active_courses': active_courses,
                'revenue_this_month': rev_cur,
                'revenue_last_month': rev_last,
                'pending_approvals': pending_approvals,
                'active_enrollments': active_enrollments
            },
            'revenue_chart': revenue_chart,
            'needs_attention': {
                'pending_trainers': [dict(t) for t in pending_trainers],
                'flagged_reviews': [dict(r) for r in flagged_reviews]
            },
            'recent_activity': [dict(a) for a in recent_activity]
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/trainers', methods=['GET'])
@role_required('admin')
def get_admin_trainers():
    limit = int(request.args.get('limit', 10))
    offset = int(request.args.get('offset', 0))
    status = request.args.get('status', '')
    style = request.args.get('style', '')
    city = request.args.get('city', '')
    query = request.args.get('query', '')
    
    conn = get_db_connection()
    try:
        where_clauses = ["u.role = 'trainer'"]
        params = []
        
        if status:
            where_clauses.append("tp.verification_status = ?")
            params.append(status)
        if style:
            where_clauses.append("tp.specializations LIKE ?")
            params.append(f"%{style}%")
        if city:
            where_clauses.append("tp.city = ?")
            params.append(city)
        if query:
            where_clauses.append("(u.name LIKE ? OR u.email LIKE ?)")
            params.extend([f"%{query}%", f"%{query}%"])
            
        where_str = " AND ".join(where_clauses)
        
        total_row = conn.execute(f'''
            SELECT COUNT(*) as count 
            FROM users u
            JOIN trainer_profiles tp ON u.id = tp.user_id
            WHERE {where_str}
        ''', params).fetchone()
        
        params.extend([limit, offset])
        rows = conn.execute(f'''
            SELECT u.id, u.name, u.email, u.created_at, u.status as user_status,
                   tp.city, tp.experience_years, tp.hourly_rate, tp.specializations, tp.verification_status, tp.rating_avg,
                   (SELECT COUNT(DISTINCT e.learner_id) FROM enrollments e JOIN batches b ON e.batch_id = b.id JOIN courses c ON b.course_id = c.id WHERE c.trainer_id = u.id AND e.status = 'active') as active_students
            FROM users u
            JOIN trainer_profiles tp ON u.id = tp.user_id
            WHERE {where_str}
            ORDER BY u.created_at DESC
            LIMIT ? OFFSET ?
        ''', params).fetchall()
        
        return jsonify({
            'status': 'success',
            'trainers': [dict(r) for r in rows],
            'total': total_row['count'] if total_row else 0
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/trainers/verify', methods=['POST'])
@role_required('admin')
def admin_verify_trainer():
    data = request.json or {}
    trainer_id = data.get('trainer_id')
    status = data.get('status') # approved, rejected, suspended
    reason = data.get('reason', '')
    
    if not trainer_id or not status:
        return jsonify({'error': 'Trainer ID and verification status are required'}), 400
        
    conn = get_db_connection()
    try:
        conn.execute('''
            UPDATE trainer_profiles 
            SET verification_status = ? 
            WHERE user_id = ?
        ''', (status, trainer_id))
        
        # Log to audit log
        conn.execute('''
            INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
            VALUES (?, ?, 'trainer', ?, ?)
        ''', (current_user.id, f"Verify Trainer as {status.upper()}", trainer_id, f"Reason: {reason}"))
        conn.commit()
        return jsonify({'status': 'success', 'message': f"Trainer verification marked as {status}"})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/learners', methods=['GET'])
@role_required('admin')
def get_admin_learners():
    limit = int(request.args.get('limit', 10))
    offset = int(request.args.get('offset', 0))
    query = request.args.get('query', '')
    
    conn = get_db_connection()
    try:
        where_str = "u.role = 'learner'"
        params = []
        if query:
            where_str += " AND (u.name LIKE ? OR u.email LIKE ?)"
            params.extend([f"%{query}%", f"%{query}%"])
            
        total_row = conn.execute(f"SELECT COUNT(*) as count FROM users u WHERE {where_str}", params).fetchone()
        
        params.extend([limit, offset])
        rows = conn.execute(f'''
            SELECT u.id, u.name, u.email, u.created_at, u.status,
                   (SELECT COUNT(*) FROM enrollments WHERE learner_id = u.id AND status = 'active') as active_courses_count,
                   (SELECT SUM(amount) FROM payments WHERE enrollment_id IN (SELECT id FROM enrollments WHERE learner_id = u.id) AND status = 'completed') as total_spent
            FROM users u
            WHERE {where_str}
            ORDER BY u.created_at DESC
            LIMIT ? OFFSET ?
        ''', params).fetchall()
        
        return jsonify({
            'status': 'success',
            'learners': [dict(r) for r in rows],
            'total': total_row['count'] if total_row else 0
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/learners/status', methods=['POST'])
@role_required('admin')
def admin_learner_status():
    data = request.json or {}
    learner_id = data.get('learner_id')
    status = data.get('status') # active, suspended
    
    if not learner_id or not status:
        return jsonify({'error': 'Learner ID and status parameters are required'}), 400
        
    conn = get_db_connection()
    try:
        conn.execute("UPDATE users SET status = ? WHERE id = ?", (status, learner_id))
        conn.execute('''
            INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
            VALUES (?, ?, 'learner', ?, ?)
        ''', (current_user.id, f"Modify User Status to {status.upper()}", learner_id, f"Marked user status as {status}"))
        conn.commit()
        return jsonify({'status': 'success', 'message': f"Learner status marked {status}"})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/courses', methods=['GET'])
@role_required('admin')
def get_admin_courses():
    limit = int(request.args.get('limit', 10))
    offset = int(request.args.get('offset', 0))
    query = request.args.get('query', '')
    
    conn = get_db_connection()
    try:
        where_str = "1=1"
        params = []
        if query:
            where_str += " AND (c.title LIKE ? OR u.name LIKE ?)"
            params.extend([f"%{query}%", f"%{query}%"])
            
        total_row = conn.execute(f"SELECT COUNT(*) as count FROM courses c JOIN users u ON c.trainer_id = u.id WHERE {where_str}", params).fetchone()
        
        params.extend([limit, offset])
        rows = conn.execute(f'''
            SELECT c.id, c.title, c.style, c.level, c.price, c.is_active, c.is_featured,
                   u.name as trainer_name,
                   (SELECT COUNT(*) FROM batches WHERE course_id = c.id) as batches_count
            FROM courses c
            JOIN users u ON c.trainer_id = u.id
            WHERE {where_str}
            ORDER BY c.id DESC
            LIMIT ? OFFSET ?
        ''', params).fetchall()
        
        return jsonify({
            'status': 'success',
            'courses': [dict(r) for r in rows],
            'total': total_row['count'] if total_row else 0
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/courses/toggle-feature', methods=['POST'])
@role_required('admin')
def admin_toggle_feature_course():
    data = request.json or {}
    course_id = data.get('course_id')
    featured = int(data.get('featured', 0)) # 0 or 1
    
    if not course_id:
        return jsonify({'error': 'Course ID is required'}), 400
        
    conn = get_db_connection()
    try:
        conn.execute("UPDATE courses SET is_featured = ? WHERE id = ?", (featured, course_id))
        
        # Sync featured slots list settings array
        slots_row = conn.execute("SELECT id FROM courses WHERE is_featured = 1").fetchall()
        featured_ids = [r['id'] for r in slots_row]
        
        import json
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('featured_course_slots', ?)", (json.dumps(featured_ids),))
        
        conn.execute('''
            INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
            VALUES (?, ?, 'course', ?, ?)
        ''', (current_user.id, "Toggle Course Homepage Featured", course_id, f"Set is_featured to {featured}"))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Homepage featured list synced successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/courses/deactivate', methods=['POST'])
@role_required('admin')
def admin_deactivate_course():
    data = request.json or {}
    course_id = data.get('course_id')
    is_active = int(data.get('is_active', 1)) # 0 or 1
    
    if not course_id:
        return jsonify({'error': 'Course ID is required'}), 400
        
    conn = get_db_connection()
    try:
        conn.execute("UPDATE courses SET is_active = ? WHERE id = ?", (is_active, course_id))
        conn.execute('''
            INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
            VALUES (?, ?, 'course', ?, ?)
        ''', (current_user.id, "Deactivate/Activate Course Profile", course_id, f"Set is_active to {is_active}"))
        conn.commit()
        return jsonify({'status': 'success', 'message': f"Course marked {'active' if is_active else 'inactive'}"})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/bookings', methods=['GET'])
@role_required('admin')
def get_admin_bookings():
    limit = int(request.args.get('limit', 10))
    offset = int(request.args.get('offset', 0))
    query = request.args.get('query', '')
    
    conn = get_db_connection()
    try:
        where_str = "1=1"
        params = []
        if query:
            where_str += " AND (ul.name LIKE ? OR c.title LIKE ?)"
            params.extend([f"%{query}%", f"%{query}%"])
            
        total_row = conn.execute(f'''
            SELECT COUNT(*) as count 
            FROM enrollments e 
            JOIN users ul ON e.learner_id = ul.id 
            JOIN batches b ON e.batch_id = b.id 
            JOIN courses c ON b.course_id = c.id
            WHERE {where_str}
        ''', params).fetchone()
        
        params.extend([limit, offset])
        rows = conn.execute(f'''
            SELECT e.id as enrollment_id, e.status as enrollment_status, e.payment_status, e.enrolled_at,
                   ul.name as learner_name, ul.email as learner_email,
                   c.title as course_title, c.price,
                   ut.name as trainer_name,
                   b.mode, b.schedule
            FROM enrollments e
            JOIN users ul ON e.learner_id = ul.id
            JOIN batches b ON e.batch_id = b.id
            JOIN courses c ON b.course_id = c.id
            JOIN users ut ON c.trainer_id = ut.id
            WHERE {where_str}
            ORDER BY e.enrolled_at DESC
            LIMIT ? OFFSET ?
        ''', params).fetchall()
        
        return jsonify({
            'status': 'success',
            'bookings': [dict(r) for r in rows],
            'total': total_row['count'] if total_row else 0
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/bookings/override-status', methods=['POST'])
@role_required('admin')
def admin_override_booking_status():
    data = request.json or {}
    enrollment_id = data.get('enrollment_id')
    status = data.get('status') # active, completed, cancelled, pending_payment
    
    if not enrollment_id or not status:
        return jsonify({'error': 'Enrollment ID and status override parameters are required'}), 400
        
    conn = get_db_connection()
    try:
        conn.execute("UPDATE enrollments SET status = ? WHERE id = ?", (status, enrollment_id))
        conn.execute('''
            INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
            VALUES (?, ?, 'enrollment', ?, ?)
        ''', (current_user.id, "Override Enrollment Status", enrollment_id, f"Override status state to {status.upper()}"))
        conn.commit()
        return jsonify({'status': 'success', 'message': f"Enrollment status override to {status} registered"})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/payments', methods=['GET'])
@role_required('admin')
def get_admin_payments():
    limit = int(request.args.get('limit', 10))
    offset = int(request.args.get('offset', 0))
    
    conn = get_db_connection()
    try:
        total_row = conn.execute("SELECT COUNT(*) as count FROM payments").fetchone()
        
        rows = conn.execute('''
            SELECT p.id as payment_id, p.amount, p.status as payment_status, p.created_at, p.razorpay_payment_id, p.razorpay_order_id,
                   p.commission_pct, p.trainer_payout,
                   ul.name as learner_name,
                   ut.name as trainer_name,
                   c.title as course_title
            FROM payments p
            JOIN enrollments e ON p.enrollment_id = e.id
            JOIN users ul ON e.learner_id = ul.id
            JOIN batches b ON e.batch_id = b.id
            JOIN courses c ON b.course_id = c.id
            JOIN users ut ON c.trainer_id = ut.id
            ORDER BY p.created_at DESC
            LIMIT ? OFFSET ?
        ''', (limit, offset)).fetchall()
        
        # Export CSV formatting string if requested
        export = request.args.get('export', 'false')
        if export == 'true':
            # Run without limit
            all_rows = conn.execute('''
                SELECT p.id, p.amount, p.status, p.created_at, p.razorpay_payment_id, p.razorpay_order_id,
                       p.commission_pct, p.trainer_payout,
                       ul.name as learner_name, ut.name as trainer_name, c.title as course_title
                FROM payments p
                JOIN enrollments e ON p.enrollment_id = e.id
                JOIN users ul ON e.learner_id = ul.id
                JOIN batches b ON e.batch_id = b.id
                JOIN courses c ON b.course_id = c.id
                JOIN users ut ON c.trainer_id = ut.id
                ORDER BY p.created_at DESC
            ''').fetchall()
            
            import io
            import csv
            dest = io.StringIO()
            writer = csv.writer(dest)
            writer.writerow(['Payment ID', 'Learner', 'Trainer', 'Course Title', 'Amount', 'Commission %', 'Trainer Payout', 'Status', 'Transaction Date', 'Razorpay ID'])
            for r in all_rows:
                writer.writerow([r['id'], r['learner_name'], r['trainer_name'], r['course_title'], r['amount'], r['commission_pct'], r['trainer_payout'], r['status'], r['created_at'], r['razorpay_payment_id']])
            
            from flask import Response
            return Response(
                dest.getvalue(),
                mimetype="text/csv",
                headers={"Content-disposition": "attachment; filename=payout_transactions.csv"}
            )
            
        return jsonify({
            'status': 'success',
            'payments': [dict(r) for r in rows],
            'total': total_row['count'] if total_row else 0
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/reviews', methods=['GET'])
@role_required('admin')
def get_admin_reviews():
    limit = int(request.args.get('limit', 10))
    offset = int(request.args.get('offset', 0))
    
    conn = get_db_connection()
    try:
        total_row = conn.execute("SELECT COUNT(*) as count FROM reviews").fetchone()
        
        rows = conn.execute('''
            SELECT r.id, r.rating, r.comment, r.created_at,
                   ul.name as learner_name,
                   ut.name as trainer_name,
                   c.title as course_title
            FROM reviews r
            JOIN users ul ON r.learner_id = ul.id
            JOIN users ut ON r.trainer_id = ut.id
            JOIN courses c ON r.course_id = c.id
            ORDER BY r.created_at DESC
            LIMIT ? OFFSET ?
        ''', (limit, offset)).fetchall()
        
        return jsonify({
            'status': 'success',
            'reviews': [dict(r) for r in rows],
            'total': total_row['count'] if total_row else 0
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/reviews/<int:review_id>', methods=['DELETE'])
@role_required('admin')
def admin_delete_review(review_id):
    conn = get_db_connection()
    try:
        conn.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
        conn.execute('''
            INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
            VALUES (?, 'Delete/Hide Review Comment', 'review', ?, 'Review deleted by admin request')
        ''', (current_user.id, review_id))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Review comment deleted successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


@app.route('/api/admin/settings', methods=['GET', 'POST'])
@role_required('admin')
def get_admin_settings():
    conn = get_db_connection()
    
    if request.method == 'GET':
        try:
            # 1. Fetch system settings
            settings_rows = conn.execute("SELECT * FROM settings").fetchall()
            settings_dict = {s['key']: s['value'] for s in settings_rows}
            
            # 2. Fetch admins list
            admins = conn.execute("SELECT id, name, email, is_super_admin, status FROM users WHERE role = 'admin'").fetchall()
            
            # 3. Fetch audit logs (limit 50)
            audits = conn.execute('''
                SELECT a.*, u.name as admin_name 
                FROM admin_audit_log a 
                JOIN users u ON a.admin_id = u.id 
                ORDER BY a.created_at DESC 
                LIMIT 50
            ''').fetchall()
            
            return jsonify({
                'status': 'success',
                'settings': settings_dict,
                'admins': [dict(ad) for ad in admins],
                'audit_logs': [dict(au) for au in audits]
            })
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()
            
    elif request.method == 'POST':
        # SUPER_ADMIN ONLY check for settings updates
        if not getattr(current_user, 'is_super_admin', 0):
            conn.close()
            return jsonify({'error': 'Super Admin privileges required to update platform financial commissions settings'}), 403
            
        data = request.json or {}
        commission_pct = data.get('commission_pct')
        announcement_banner = data.get('announcement_banner')
        
        try:
            if commission_pct is not None:
                conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('commission_pct', ?)", (str(commission_pct),))
            if announcement_banner is not None:
                conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('announcement_banner', ?)", (str(announcement_banner),))
                
            conn.execute('''
                INSERT INTO admin_audit_log (admin_id, action, details)
                VALUES (?, 'Update Platform Configurations Settings', ?)
            ''', (current_user.id, f"Commission %: {commission_pct}, Announcement: {announcement_banner}"))
            conn.commit()
            return jsonify({'status': 'success', 'message': 'System settings saved successfully'})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()


@app.route('/api/admin/admins/invite', methods=['POST'])
@super_admin_required
def admin_invite_new_member():
    data = request.json or {}
    name = data.get('name')
    email = data.get('email')
    password = data.get('password')
    is_super = int(data.get('is_super_admin', 0))
    
    if not name or not email or not password:
        return jsonify({'error': 'Name, email, and password parameters are required'}), 400
        
    from werkzeug.security import generate_password_hash
    hashed_p = generate_password_hash(password)
    
    conn = get_db_connection()
    try:
        cursor = conn.execute('''
            INSERT INTO users (name, email, password_hash, role, is_super_admin, status)
            VALUES (?, ?, ?, 'admin', ?, 'active')
        ''', (name, email, hashed_p, is_super))
        
        conn.execute('''
            INSERT INTO admin_audit_log (admin_id, action, target_type, target_id, details)
            VALUES (?, 'Invite New Admin User', 'user', ?, ?)
        ''', (current_user.id, cursor.lastrowid, f"Invited {name} ({email}) as {'SUPER_ADMIN' if is_super else 'SUPPORT_ADMIN'}"))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Administrator created successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Offline Classes & Teacher Daily Planner (Mon / Wed / Sat, IST)
# ---------------------------------------------------------------------------
from urllib.parse import quote as url_quote

IST_TZ = dt_timezone(timedelta(hours=5, minutes=30))
OFFLINE_CLASS_DAYS = (0, 2, 5)  # Monday=0, Wednesday=2, Saturday=5
OFFLINE_DAY_NAMES_HI = {
    0: 'सोमवार (Mon)',
    1: 'मंगलवार (Tue)',
    2: 'बुधवार (Wed)',
    3: 'गुरुवार (Thu)',
    4: 'शुक्रवार (Fri)',
    5: 'शनिवार (Sat)',
    6: 'रविवार (Sun)',
}
OFFLINE_PLAN_STATUSES = ('planned', 'published', 'completed', 'cancelled')
OFFLINE_TEACHER_STATUSES = ('planned', 'published', 'completed')
OFFLINE_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
OFFLINE_SCHEDULER_STARTED = False
OFFLINE_SCHEDULER_LOCK = threading.Lock()


def _offline_ist_now():
    return datetime.now(IST_TZ)


def _offline_parse_date(date_str):
    if not isinstance(date_str, str) or not OFFLINE_DATE_RE.match(date_str.strip()):
        return None
    try:
        return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
    except ValueError:
        return None


def _offline_date_label(date_str):
    d = _offline_parse_date(date_str)
    if not d:
        return str(date_str or '')
    today = _offline_ist_now().date()
    delta = (d - today).days
    rel = ''
    if delta == 0:
        rel = 'आज • '
    elif delta == 1:
        rel = 'कल • '
    return f"{rel}{OFFLINE_DAY_NAMES_HI[d.weekday()]}, {d.strftime('%d %b %Y')}"


def _upcoming_offline_dates(count=6, include_today=True):
    today = _offline_ist_now().date()
    cur = today if include_today else today + timedelta(days=1)
    dates = []
    for _ in range(45):
        if cur.weekday() in OFFLINE_CLASS_DAYS:
            dates.append({
                'date': cur.isoformat(),
                'weekday': cur.weekday(),
                'day_short': cur.strftime('%a'),
                'day_hi': OFFLINE_DAY_NAMES_HI[cur.weekday()].split(' ')[0],
                'short_label': cur.strftime('%d %b'),
                'is_today': cur == today,
                'is_tomorrow': (cur - today).days == 1,
                'label': _offline_date_label(cur.isoformat()),
            })
            if len(dates) >= count:
                break
        cur += timedelta(days=1)
    return dates


def _previous_offline_date(date_str):
    d = _offline_parse_date(date_str)
    if not d:
        return None
    cur = d - timedelta(days=1)
    for _ in range(14):
        if cur.weekday() in OFFLINE_CLASS_DAYS:
            return cur.isoformat()
        cur -= timedelta(days=1)
    return None


def _default_offline_target_date():
    """Prefer tomorrow if tomorrow is a class day (1-day-before rule), else next class day."""
    today = _offline_ist_now().date()
    tomorrow = today + timedelta(days=1)
    if tomorrow.weekday() in OFFLINE_CLASS_DAYS:
        return tomorrow.isoformat()
    upcoming = _upcoming_offline_dates(count=2, include_today=True)
    return upcoming[0]['date'] if upcoming else today.isoformat()


def _normalize_whatsapp_digits(raw_phone):
    digits = re.sub(r'\D+', '', str(raw_phone or ''))
    if len(digits) == 10:
        digits = '91' + digits
    return digits


def _get_offline_settings(conn):
    keys = (
        'offline_teacher_name',
        'offline_teacher_email',
        'offline_teacher_phone',
        'offline_reminder_hour_ist',
        'offline_auto_remind',
    )
    placeholders = ','.join('?' for _ in keys)
    rows = conn.execute(f'SELECT key, value FROM settings WHERE key IN ({placeholders})', keys).fetchall()
    raw = {r['key']: (r['value'] or '') for r in rows}
    try:
        rem_hour = int(raw.get('offline_reminder_hour_ist') or 18)
    except ValueError:
        rem_hour = 18
    rem_hour = max(6, min(22, rem_hour))
    return {
        'teacher_name': (raw.get('offline_teacher_name') or 'Shweta').strip() or 'Shweta',
        'teacher_email': (raw.get('offline_teacher_email') or '').strip().lower(),
        'teacher_phone': (raw.get('offline_teacher_phone') or '').strip(),
        'whatsapp_digits': _normalize_whatsapp_digits(raw.get('offline_teacher_phone') or ''),
        'reminder_hour_ist': rem_hour,
        'auto_remind': str(raw.get('offline_auto_remind', '1')).strip() not in ('0', 'false', 'no'),
    }


def _offline_assigned_emails(conn, cfg=None):
    cfg = cfg or _get_offline_settings(conn)
    emails = set()
    if cfg.get('teacher_email'):
        emails.add(cfg['teacher_email'].strip().lower())
    for row in conn.execute("SELECT teacher_email FROM offline_batches WHERE is_active = 1 AND COALESCE(TRIM(teacher_email), '') != ''").fetchall():
        emails.add(row['teacher_email'].strip().lower())
    return emails


def _offline_teacher_user_ids(conn, cfg=None):
    cfg = cfg or _get_offline_settings(conn)
    assigned_emails = _offline_assigned_emails(conn, cfg)
    user_ids = set()
    if assigned_emails:
        placeholders = ','.join('?' for _ in assigned_emails)
        rows = conn.execute(
            f"SELECT id FROM users WHERE LOWER(TRIM(email)) IN ({placeholders}) AND COALESCE(status, 'active') = 'active'",
            tuple(assigned_emails)
        ).fetchall()
        user_ids.update(r['id'] for r in rows)
    else:
        rows = conn.execute('''
            SELECT u.id FROM users u
            JOIN trainer_profiles tp ON tp.user_id = u.id
            WHERE u.role = 'trainer' AND tp.verification_status = 'approved'
              AND COALESCE(u.status, 'active') = 'active'
        ''').fetchall()
        user_ids.update(r['id'] for r in rows)
    return sorted(user_ids)


def _user_can_access_offline_teacher(user):
    if not user or not user.is_authenticated:
        return False
    if getattr(user, 'status', 'active') == 'suspended':
        return False
    if user.role == 'admin':
        return True
    conn = get_db_connection()
    try:
        assigned = _offline_assigned_emails(conn)
        user_email = (getattr(user, 'email', '') or '').strip().lower()
        if user_email and user_email in assigned:
            return True
        if user.role == 'trainer':
            row = conn.execute(
                'SELECT verification_status FROM trainer_profiles WHERE user_id = ?',
                (user.id,)
            ).fetchone()
            return bool(row and row['verification_status'] == 'approved')
        return False
    finally:
        conn.close()


def offline_teacher_or_admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({'error': 'Please sign in to view offline class updates.'}), 401
        if getattr(current_user, 'status', 'active') == 'suspended':
            return jsonify({'error': 'Your account has been suspended.'}), 403
        if not _user_can_access_offline_teacher(current_user):
            return jsonify({'error': 'Access pending: please ask admin to add your email in Offline Classes or approve your trainer account.'}), 403
        return f(*args, **kwargs)
    return decorated


def _fetch_offline_batches_with_plans(conn, target_date, active_only=False):
    where = 'WHERE is_active = 1' if active_only else ''
    batch_rows = conn.execute(f'''
        SELECT * FROM offline_batches
        {where}
        ORDER BY CASE WHEN session_group = 'morning' THEN 0 ELSE 1 END, sort_order ASC, start_time ASC
    ''').fetchall()
    plan_rows = conn.execute(
        'SELECT * FROM offline_lesson_plans WHERE class_date = ?',
        (target_date,)
    ).fetchall()
    plans_by_batch = {r['batch_id']: dict(r) for r in plan_rows}

    prev_date = _previous_offline_date(target_date)
    prev_plans_by_batch = {}
    if prev_date:
        for pr in conn.execute('SELECT batch_id, class_date, current_topic, next_plan, teacher_notes, status FROM offline_lesson_plans WHERE class_date = ?', (prev_date,)).fetchall():
            prev_plans_by_batch[pr['batch_id']] = dict(pr)

    items = []
    for br in batch_rows:
        b = dict(br)
        plan = plans_by_batch.get(b['id'])
        b['plan'] = plan
        b['previous_plan'] = prev_plans_by_batch.get(b['id'])
        items.append(b)
    return items, prev_date


def _build_offline_reminder_message(target_date, batches, teacher_name='Shweta'):
    date_label = _offline_date_label(target_date)
    lines = [
        f"Namaste {teacher_name} ji 🙏",
        f"Dhwani Dance School — {date_label} की Offline Classes का प्लान:",
        ""
    ]
    planned_count = 0
    for group_key, group_title in (('morning', '🌅 Morning Batches'), ('evening', '🌇 Evening Batches')):
        group_batches = [b for b in batches if b.get('session_group') == group_key and b.get('is_active', 1)]
        if not group_batches:
            continue
        lines.append(group_title)
        for b in group_batches:
            plan = b.get('plan') or {}
            status = (plan.get('status') or 'pending').lower()
            if status == 'cancelled':
                lines.append(f"• {b['time_label']} | {b['name']} ({b['dance_forms']}) — ❌ Class Cancelled")
                continue
            current_txt = (plan.get('current_topic') or b.get('current_track') or '').strip()
            next_txt = (plan.get('next_plan') or '').strip()
            ref_txt = (plan.get('song_or_reference') or '').strip()
            note_txt = (plan.get('homework_or_notes') or b.get('current_notes') or '').strip()
            if next_txt:
                planned_count += 1
            lines.append(f"• {b['time_label']} | {b['name']} — {b['dance_forms']}")
            if current_txt:
                lines.append(f"  अभी चल रहा: {current_txt}")
            lines.append(f"  नेक्स्ट क्लास: {next_txt or 'Regular continuation / revision'}")
            if ref_txt:
                lines.append(f"  Song/Ref: {ref_txt}")
            if note_txt:
                lines.append(f"  Notes: {note_txt}")
        lines.append("")

    lines.append(f"पूरा प्लान ऐप में देखें: https://dhwanidanceschool.com/teacher.html#{target_date}")
    whatsapp_text = "\n".join(lines)
    push_title = f"कल की क्लास का प्लान ({target_date})" if _offline_date_label(target_date).startswith('कल') else f"Offline Class Plan ({target_date})"
    if planned_count:
        push_body = f"{planned_count} batches updated for {_offline_date_label(target_date)}. Tap to view what to teach."
    else:
        active_n = len([b for b in batches if b.get('is_active', 1)])
        push_body = f"{active_n} batches scheduled for {_offline_date_label(target_date)}. Tap to check current topics."
    return push_title, push_body, whatsapp_text, planned_count


def _build_whatsapp_url(phone_digits, text):
    encoded = url_quote(text, safe='')
    if phone_digits:
        return f"https://wa.me/{phone_digits}?text={encoded}"
    return f"https://wa.me/?text={encoded}"


def _send_offline_whatsapp(text, raw_phone):
    account_sid = os.getenv('TWILIO_ACCOUNT_SID', '')
    auth_token = os.getenv('TWILIO_AUTH_TOKEN', '')
    digits = _normalize_whatsapp_digits(raw_phone)
    if not account_sid or not auth_token or 'mock' in account_sid or not digits:
        return False
    try:
        Client(account_sid, auth_token).messages.create(
            body=text[:1550],
            from_=os.getenv('TWILIO_WHATSAPP_NUMBER', 'whatsapp:+14155238886'),
            to=f'whatsapp:+{digits}',
        )
        return True
    except Exception as e:
        print('Offline WhatsApp alert failed:', type(e).__name__)
        return False


def _send_offline_day_before_reminders(target_date=None, trigger_type='auto', channels=('push', 'whatsapp')):
    """Dispatch push and/or Twilio WhatsApp reminders for a target class date.
    Automatic sends use unique auto_key rows so multiple gunicorn workers never duplicate sends.
    """
    target_date = target_date or (_offline_ist_now().date() + timedelta(days=1)).isoformat()
    conn = get_db_connection()
    try:
        cfg = _get_offline_settings(conn)
        batches, _ = _fetch_offline_batches_with_plans(conn, target_date, active_only=True)
        teacher_ids = _offline_teacher_user_ids(conn, cfg)
    finally:
        conn.close()

    push_title, push_body, whatsapp_text, planned_count = _build_offline_reminder_message(
        target_date, batches, cfg['teacher_name']
    )
    results = {
        'target_date': target_date,
        'planned_count': planned_count,
        'push_sent': 0,
        'whatsapp_sent': False,
        'whatsapp_url': _build_whatsapp_url(cfg['whatsapp_digits'], whatsapp_text),
        'whatsapp_text': whatsapp_text,
        'skipped': [],
    }

    for channel in channels:
        if channel not in ('push', 'whatsapp'):
            continue
        auto_key = f"auto:{channel}:{target_date}" if trigger_type == 'auto' else None
        conn = get_db_connection()
        log_id = None
        try:
            if auto_key:
                cur = conn.execute(
                    'INSERT OR IGNORE INTO offline_push_log (auto_key, target_date, channel, sent_count, trigger_type, summary) VALUES (?, ?, ?, 0, ?, ?)',
                    (auto_key, target_date, channel, trigger_type, push_body[:240])
                )
                conn.commit()
                if cur.rowcount == 0:
                    results['skipped'].append(channel)
                    continue
                log_id = cur.lastrowid
            else:
                cur = conn.execute(
                    'INSERT INTO offline_push_log (auto_key, target_date, channel, sent_count, trigger_type, summary) VALUES (NULL, ?, ?, 0, ?, ?)',
                    (target_date, channel, trigger_type, push_body[:240])
                )
                conn.commit()
                log_id = cur.lastrowid
        finally:
            conn.close()

        sent_count = 0
        if channel == 'push':
            sent_count = push_to_users(
                teacher_ids,
                push_title,
                push_body,
                tab=target_date,
                url=f'/teacher.html#{target_date}',
                badge_tag=f'offline-plan-{target_date}',
            )
            results['push_sent'] = sent_count
        elif channel == 'whatsapp':
            ok = _send_offline_whatsapp(whatsapp_text, cfg['teacher_phone'])
            sent_count = 1 if ok else 0
            results['whatsapp_sent'] = ok

        if log_id is not None:
            conn = get_db_connection()
            try:
                conn.execute('UPDATE offline_push_log SET sent_count = ? WHERE id = ?', (sent_count, log_id))
                if channel == 'push' and sent_count > 0:
                    conn.execute(
                        'UPDATE offline_lesson_plans SET reminder_sent_at = CURRENT_TIMESTAMP WHERE class_date = ?',
                        (target_date,)
                    )
                if channel == 'whatsapp' and sent_count > 0:
                    conn.execute(
                        'UPDATE offline_lesson_plans SET whatsapp_sent_at = CURRENT_TIMESTAMP WHERE class_date = ?',
                        (target_date,)
                    )
                conn.commit()
            finally:
                conn.close()

    return results


def _offline_reminder_scheduler_loop():
    """Background check every 10 minutes: sends 1-day-before alerts for Mon/Wed/Sat classes."""
    while True:
        try:
            now_ist = _offline_ist_now()
            tomorrow = now_ist.date() + timedelta(days=1)
            if tomorrow.weekday() in OFFLINE_CLASS_DAYS:
                conn = get_db_connection()
                try:
                    cfg = _get_offline_settings(conn)
                finally:
                    conn.close()
                if cfg['auto_remind'] and now_ist.hour >= cfg['reminder_hour_ist']:
                    _send_offline_day_before_reminders(
                        target_date=tomorrow.isoformat(),
                        trigger_type='auto',
                        channels=('push', 'whatsapp'),
                    )
        except Exception as e:
            print('Offline reminder scheduler error:', type(e).__name__)
        time.sleep(600)


def start_offline_reminder_scheduler():
    global OFFLINE_SCHEDULER_STARTED
    if os.getenv('DISABLE_OFFLINE_SCHEDULER', '').strip() == '1':
        return
    with OFFLINE_SCHEDULER_LOCK:
        if OFFLINE_SCHEDULER_STARTED:
            return
        OFFLINE_SCHEDULER_STARTED = True
        t = threading.Thread(target=_offline_reminder_scheduler_loop, daemon=True, name='offline-class-reminders')
        t.start()


@app.route('/api/admin/offline/overview', methods=['GET'])
@role_required('admin')
def admin_offline_overview():
    req_date = (request.args.get('date') or '').strip()
    target_date = req_date if _offline_parse_date(req_date) else _default_offline_target_date()
    conn = get_db_connection()
    try:
        cfg = _get_offline_settings(conn)
        batches, prev_date = _fetch_offline_batches_with_plans(conn, target_date, active_only=False)
        logs = [dict(r) for r in conn.execute(
            'SELECT id, target_date, channel, sent_count, trigger_type, summary, created_at FROM offline_push_log ORDER BY id DESC LIMIT 12'
        ).fetchall()]
        teacher_status = {'matched_user': False, 'role': None, 'verification_status': None, 'push_devices': 0}
        teacher_ids = _offline_teacher_user_ids(conn, cfg)
        if cfg['teacher_email']:
            urow = conn.execute(
                'SELECT id, name, email, role, status FROM users WHERE LOWER(TRIM(email)) = ?',
                (cfg['teacher_email'],)
            ).fetchone()
            if urow:
                tprof = conn.execute('SELECT verification_status FROM trainer_profiles WHERE user_id = ?', (urow['id'],)).fetchone()
                teacher_status['matched_user'] = True
                teacher_status['name'] = urow['name']
                teacher_status['role'] = urow['role']
                teacher_status['status'] = urow['status']
                teacher_status['verification_status'] = tprof['verification_status'] if tprof else None
        if teacher_ids:
            ph = ','.join('?' for _ in teacher_ids)
            drow = conn.execute(f'SELECT COUNT(*) as cnt FROM push_subscriptions WHERE user_id IN ({ph})', tuple(teacher_ids)).fetchone()
            teacher_status['push_devices'] = drow['cnt'] if drow else 0
    finally:
        conn.close()

    _, _, whatsapp_text, planned_count = _build_offline_reminder_message(target_date, batches, cfg['teacher_name'])
    twilio_configured = bool(
        os.getenv('TWILIO_ACCOUNT_SID', '')
        and os.getenv('TWILIO_AUTH_TOKEN', '')
        and 'mock' not in os.getenv('TWILIO_ACCOUNT_SID', '')
    )
    return jsonify({
        'status': 'success',
        'selected_date': target_date,
        'selected_date_label': _offline_date_label(target_date),
        'previous_date': prev_date,
        'upcoming_dates': _upcoming_offline_dates(count=6, include_today=True),
        'settings': {
            **cfg,
            'twilio_configured': twilio_configured,
        },
        'teacher_status': teacher_status,
        'batches': batches,
        'planned_count': planned_count,
        'whatsapp_url': _build_whatsapp_url(cfg['whatsapp_digits'], whatsapp_text),
        'whatsapp_text': whatsapp_text,
        'logs': logs,
    })


@app.route('/api/admin/offline/settings', methods=['POST'])
@role_required('admin')
def admin_offline_save_settings():
    data = request.get_json(silent=True) or {}
    teacher_name = _clean_text(data.get('teacher_name') or 'Shweta', 80) or 'Shweta'
    teacher_email = _clean_text(data.get('teacher_email') or '', 160).lower()
    teacher_phone = _clean_text(data.get('teacher_phone') or '', 30)
    auto_remind = '1' if data.get('auto_remind', True) else '0'
    try:
        rem_hour = int(data.get('reminder_hour_ist', 18))
    except (TypeError, ValueError):
        rem_hour = 18
    rem_hour = max(6, min(22, rem_hour))

    if teacher_email and not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', teacher_email):
        return jsonify({'error': 'Please enter a valid teacher email address.'}), 400

    conn = get_db_connection()
    try:
        pairs = [
            ('offline_teacher_name', teacher_name),
            ('offline_teacher_email', teacher_email),
            ('offline_teacher_phone', teacher_phone),
            ('offline_reminder_hour_ist', str(rem_hour)),
            ('offline_auto_remind', auto_remind),
        ]
        conn.executemany(
            'INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value',
            pairs
        )
        conn.commit()
    finally:
        conn.close()
    return jsonify({'status': 'success', 'message': 'Offline teacher & reminder settings saved.'})


@app.route('/api/admin/offline/batch/save', methods=['POST'])
@role_required('admin')
def admin_offline_save_batch():
    data = request.get_json(silent=True) or {}
    batch_id = data.get('batch_id')
    if not batch_id:
        return jsonify({'error': 'Batch ID is required.'}), 400
    current_track = _clean_text(data.get('current_track') or '', 500)
    current_notes = _clean_text(data.get('current_notes') or '', 800)
    teacher_name = _clean_text(data.get('teacher_name') or 'Shweta', 80) or 'Shweta'
    teacher_email = _clean_text(data.get('teacher_email') or '', 160).lower()
    is_active = 1 if data.get('is_active', True) else 0

    conn = get_db_connection()
    try:
        cur = conn.execute('''
            UPDATE offline_batches
            SET current_track = ?, current_notes = ?, teacher_name = ?, teacher_email = ?,
                is_active = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (current_track, current_notes, teacher_name, teacher_email, is_active, batch_id))
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({'error': 'Batch not found.'}), 404
    finally:
        conn.close()
    return jsonify({'status': 'success', 'message': 'Batch details updated.'})


@app.route('/api/admin/offline/plan/save', methods=['POST'])
@role_required('admin')
def admin_offline_save_plan():
    data = request.get_json(silent=True) or {}
    batch_id = data.get('batch_id')
    class_date = (data.get('class_date') or '').strip()
    if not batch_id or not _offline_parse_date(class_date):
        return jsonify({'error': 'Valid batch ID and class date (YYYY-MM-DD) are required.'}), 400

    current_topic = _clean_text(data.get('current_topic') or '', 500)
    next_plan = _clean_text(data.get('next_plan') or '', 1200)
    homework_or_notes = _clean_text(data.get('homework_or_notes') or '', 800)
    song_or_reference = _clean_text(data.get('song_or_reference') or '', 300)
    status = (data.get('status') or 'published').strip().lower()
    if status not in OFFLINE_PLAN_STATUSES:
        return jsonify({'error': 'Invalid plan status.'}), 400
    update_batch_current = bool(data.get('update_batch_current', True))
    notify_teacher = bool(data.get('notify_teacher', False))

    conn = get_db_connection()
    try:
        batch = conn.execute('SELECT * FROM offline_batches WHERE id = ?', (batch_id,)).fetchone()
        if not batch:
            return jsonify({'error': 'Batch not found.'}), 404

        conn.execute('''
            INSERT INTO offline_lesson_plans (
                batch_id, class_date, current_topic, next_plan, homework_or_notes,
                song_or_reference, status, updated_by, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(batch_id, class_date) DO UPDATE SET
                current_topic = excluded.current_topic,
                next_plan = excluded.next_plan,
                homework_or_notes = excluded.homework_or_notes,
                song_or_reference = excluded.song_or_reference,
                status = excluded.status,
                updated_by = excluded.updated_by,
                updated_at = CURRENT_TIMESTAMP
        ''', (batch_id, class_date, current_topic, next_plan, homework_or_notes, song_or_reference, status, current_user.id))

        if update_batch_current:
            conn.execute('''
                UPDATE offline_batches
                SET current_track = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (current_topic, batch_id))
        conn.commit()
        teacher_ids = _offline_teacher_user_ids(conn) if notify_teacher else []
    finally:
        conn.close()

    push_sent = 0
    if notify_teacher and teacher_ids:
        short_body = f"{batch['time_label']} ({batch['name']}): {next_plan or current_topic or 'Plan updated'}"
        push_sent = push_to_users(
            teacher_ids,
            f"Updated Plan • {_offline_date_label(class_date)}",
            short_body,
            tab=class_date,
            url=f'/teacher.html#{class_date}',
            badge_tag=f'offline-batch-{batch_id}-{class_date}',
        )

    return jsonify({'status': 'success', 'message': 'Lesson plan saved.', 'push_sent': push_sent})


@app.route('/api/admin/offline/plan/publish-all', methods=['POST'])
@role_required('admin')
def admin_offline_publish_all():
    data = request.get_json(silent=True) or {}
    class_date = (data.get('class_date') or '').strip()
    if not _offline_parse_date(class_date):
        return jsonify({'error': 'Valid class date is required.'}), 400
    conn = get_db_connection()
    try:
        batches = conn.execute('SELECT * FROM offline_batches WHERE is_active = 1').fetchall()
        for b in batches:
            conn.execute('''
                INSERT INTO offline_lesson_plans (batch_id, class_date, current_topic, next_plan, homework_or_notes, status, updated_by, updated_at)
                VALUES (?, ?, ?, '', ?, 'published', ?, CURRENT_TIMESTAMP)
                ON CONFLICT(batch_id, class_date) DO UPDATE SET
                    status = CASE WHEN status = 'completed' OR status = 'cancelled' THEN status ELSE 'published' END,
                    updated_by = excluded.updated_by,
                    updated_at = CURRENT_TIMESTAMP
            ''', (b['id'], class_date, b['current_track'] or '', b['current_notes'] or '', current_user.id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'status': 'success', 'message': f'All batches published for {_offline_date_label(class_date)}.'})


@app.route('/api/admin/offline/plan/copy-previous', methods=['POST'])
@role_required('admin')
def admin_offline_copy_previous():
    data = request.get_json(silent=True) or {}
    class_date = (data.get('class_date') or '').strip()
    if not _offline_parse_date(class_date):
        return jsonify({'error': 'Valid class date is required.'}), 400
    prev_date = _previous_offline_date(class_date)
    if not prev_date:
        return jsonify({'error': 'Could not determine previous class date.'}), 400
    conn = get_db_connection()
    copied = 0
    try:
        batches = conn.execute('SELECT * FROM offline_batches WHERE is_active = 1').fetchall()
        prev_rows = {
            r['batch_id']: dict(r)
            for r in conn.execute('SELECT * FROM offline_lesson_plans WHERE class_date = ?', (prev_date,)).fetchall()
        }
        for b in batches:
            prev = prev_rows.get(b['id']) or {}
            existing = conn.execute(
                'SELECT id FROM offline_lesson_plans WHERE batch_id = ? AND class_date = ?',
                (b['id'], class_date)
            ).fetchone()
            if existing:
                continue
            current_topic = (prev.get('current_topic') or b['current_track'] or '').strip()
            homework = (prev.get('homework_or_notes') or b['current_notes'] or '').strip()
            song_ref = (prev.get('song_or_reference') or '').strip()
            next_plan = (prev.get('next_plan') or '').strip()
            conn.execute('''
                INSERT INTO offline_lesson_plans (
                    batch_id, class_date, current_topic, next_plan, homework_or_notes,
                    song_or_reference, status, updated_by, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'planned', ?, CURRENT_TIMESTAMP)
            ''', (b['id'], class_date, current_topic, next_plan, homework, song_ref, current_user.id))
            copied += 1
        conn.commit()
    finally:
        conn.close()
    return jsonify({'status': 'success', 'copied': copied, 'previous_date': prev_date, 'message': f'Copied {copied} batch plans from {prev_date}.'})


@app.route('/api/admin/offline/remind', methods=['POST'])
@role_required('admin')
def admin_offline_remind():
    data = request.get_json(silent=True) or {}
    class_date = (data.get('class_date') or '').strip() or _default_offline_target_date()
    if not _offline_parse_date(class_date):
        return jsonify({'error': 'Valid class date is required.'}), 400
    raw_channels = data.get('channels')
    if isinstance(raw_channels, list):
        channels = tuple(c for c in raw_channels if c in ('push', 'whatsapp'))
    else:
        channels = ('push', 'whatsapp')
    res = _send_offline_day_before_reminders(target_date=class_date, trigger_type='manual', channels=channels)
    return jsonify({'status': 'success', **res})


@app.route('/api/offline/teacher/schedule', methods=['GET'])
@offline_teacher_or_admin_required
def offline_teacher_schedule():
    req_date = (request.args.get('date') or '').strip()
    target_date = req_date if _offline_parse_date(req_date) else _default_offline_target_date()
    today = _offline_ist_now().date()
    tomorrow = today + timedelta(days=1)
    conn = get_db_connection()
    try:
        cfg = _get_offline_settings(conn)
        batches, prev_date = _fetch_offline_batches_with_plans(conn, target_date, active_only=True)
    finally:
        conn.close()

    return jsonify({
        'status': 'success',
        'teacher': {
            'name': current_user.name or cfg['teacher_name'],
            'email': current_user.email,
            'role': current_user.role,
            'assigned_name': cfg['teacher_name'],
        },
        'ist_now': _offline_ist_now().strftime('%Y-%m-%d %H:%M IST'),
        'tomorrow_date': tomorrow.isoformat(),
        'tomorrow_is_class_day': tomorrow.weekday() in OFFLINE_CLASS_DAYS,
        'selected_date': target_date,
        'selected_date_label': _offline_date_label(target_date),
        'previous_date': prev_date,
        'upcoming_dates': _upcoming_offline_dates(count=6, include_today=True),
        'batches': batches,
    })


@app.route('/api/offline/teacher/class-update', methods=['POST'])
@offline_teacher_or_admin_required
def offline_teacher_class_update():
    data = request.get_json(silent=True) or {}
    batch_id = data.get('batch_id')
    class_date = (data.get('class_date') or '').strip()
    status = (data.get('status') or 'completed').strip().lower()
    teacher_notes = _clean_text(data.get('teacher_notes') or '', 1000)

    if not batch_id or not _offline_parse_date(class_date):
        return jsonify({'error': 'Valid batch ID and class date are required.'}), 400
    if status not in OFFLINE_TEACHER_STATUSES:
        return jsonify({'error': 'Invalid status update.'}), 400

    conn = get_db_connection()
    try:
        batch = conn.execute('SELECT * FROM offline_batches WHERE id = ? AND is_active = 1', (batch_id,)).fetchone()
        if not batch:
            return jsonify({'error': 'Batch not found.'}), 404
        completed_val = _offline_ist_now().isoformat() if status == 'completed' else None
        conn.execute('''
            INSERT INTO offline_lesson_plans (
                batch_id, class_date, current_topic, next_plan, homework_or_notes,
                status, teacher_notes, completed_at, updated_by, updated_at
            ) VALUES (?, ?, ?, '', '', ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(batch_id, class_date) DO UPDATE SET
                status = excluded.status,
                teacher_notes = excluded.teacher_notes,
                completed_at = COALESCE(excluded.completed_at, completed_at),
                updated_by = excluded.updated_by,
                updated_at = CURRENT_TIMESTAMP
        ''', (batch_id, class_date, batch['current_track'] or '', status, teacher_notes, completed_val, current_user.id))
        conn.commit()
    finally:
        conn.close()

    if status == 'completed':
        note_preview = f" — {teacher_notes[:120]}" if teacher_notes else ""
        threading.Thread(
            target=push_to_admins,
            daemon=True,
            args=(
                'Offline Class Completed',
                f"{batch['time_label']} ({batch['name']}) by {current_user.name}{note_preview}",
                'offline',
            )
        ).start()

    return jsonify({'status': 'success', 'message': 'Class update saved.'})


@app.route('/api/offline/teacher/push/key', methods=['GET'])
@offline_teacher_or_admin_required
def offline_teacher_push_key():
    return jsonify({'key': PUSH_PUBLIC_KEY})


@app.route('/api/offline/teacher/push/subscribe', methods=['POST'])
@offline_teacher_or_admin_required
def offline_teacher_push_subscribe():
    return _save_push_subscription(current_user.id, request.get_json(silent=True))


@app.route('/api/offline/teacher/push/unsubscribe', methods=['POST'])
@offline_teacher_or_admin_required
def offline_teacher_push_unsubscribe():
    return _delete_push_subscription(current_user.id, request.get_json(silent=True))


@app.route('/api/offline/teacher/push/test', methods=['POST'])
@offline_teacher_or_admin_required
def offline_teacher_push_test():
    target = _default_offline_target_date()
    sent = push_to_users(
        [current_user.id],
        'Dhwani Teacher Test 🙏',
        f'Notifications are working! Next class: {_offline_date_label(target)}',
        tab=target,
        url=f'/teacher.html#{target}',
        badge_tag='offline-test',
    )
    return jsonify({'status': 'success', 'sent': sent})


restore_db_from_gdrive()
check_db_schema_upgrades()
start_offline_reminder_scheduler()


if __name__ == '__main__':
    app.run(port=5000, debug=True)
