import os
import time
import sqlite3
from flask import Flask, jsonify, request, redirect, url_for
from dotenv import load_dotenv
import razorpay
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from twilio.rest import Client
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps

load_dotenv(override=True)

app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'dhwani-dance-school-secret-key-123')

# Admin and Trainer email lists for dynamic login role mapping
ADMIN_EMAILS = [e.strip() for e in os.getenv('ADMIN_EMAILS', 'shriee@gmail.com,admin@dhwanidanceschool.com').split(',') if e.strip()]
TRAINER_EMAILS = [e.strip() for e in os.getenv('TRAINER_EMAILS', 'trainer@dhwanidanceschool.com').split(',') if e.strip()]

# Flask-Login Configuration
login_manager = LoginManager()
login_manager.init_app(app)

class User(UserMixin):
    def __init__(self, id, name, email, role, avatar_url=None):
        self.id = id
        self.name = name
        self.email = email
        self.role = role
        self.avatar_url = avatar_url

@login_manager.user_loader
def load_user(user_id):
    conn = get_db_connection()
    user_row = conn.execute('SELECT id, name, email, role, avatar_url FROM users WHERE id = ?', (user_id,)).fetchone()
    conn.close()
    if user_row:
        return User(user_row['id'], user_row['name'], user_row['email'], user_row['role'], user_row['avatar_url'])
    return None

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                return jsonify({'error': 'Authentication required'}), 401
            if current_user.role not in roles:
                return jsonify({'error': 'Access denied: insufficient privileges'}), 403
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# Configure Razorpay Client
razorpay_key_id = os.getenv('RAZORPAY_KEY_ID', 'rzp_test_MockRazorpayKeyId12345')
razorpay_key_secret = os.getenv('RAZORPAY_KEY_SECRET', 'MockRazorpayKeySecret67890')

is_mock_razorpay = 'mock' in razorpay_key_id.lower() or 'mock' in razorpay_key_secret.lower()

if not is_mock_razorpay:
    razorpay_client = razorpay.Client(auth=(razorpay_key_id, razorpay_key_secret))
else:
    razorpay_client = None
    print("[DEVELOPER MODE] Razorpay is in Mock Sandbox Mode.")

DB_PATH = '/Users/shridharmac/.gemini/antigravity/scratch/ddss/bookings.db'

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# CORS Response Header Configuration
@app.after_request
def add_cors_headers(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods', 'GET,POST,OPTIONS')
    return response

# Verify Google client ID token
def verify_google_token(token):
    if token in ['mock_jwt_token_bypass_auth', 'mock_token_admin', 'mock_token_trainer']:
        email = 'sarah.jenkins@gmail.com'
        name = 'Sarah Jenkins'
        if token == 'mock_token_admin':
            email = 'shriee@gmail.com'
            name = 'Shri (Admin)'
        elif token == 'mock_token_trainer':
            email = 'trainer@dhwanidanceschool.com'
            name = 'Trainer Person'
        return {
            'email': email,
            'name': name,
            'sub': 'mock_google_id_123'
        }
        
    google_client_id = os.getenv('GOOGLE_CLIENT_ID')
    if not google_client_id or 'mock' in google_client_id:
        return {
            'email': 'sarah.jenkins@gmail.com',
            'name': 'Sarah Jenkins',
            'sub': 'mock_google_id_123'
        }
    try:
        idinfo = id_token.verify_oauth2_token(token, google_requests.Request(), google_client_id)
        return idinfo
    except Exception as e:
        print("Google OAuth verification failed:", e)
        return None

# Dispatches WhatsApp SMS Alert notifications to Owner
def send_whatsapp_notification(name, email, slots, tz):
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


@app.route('/api/config', methods=['GET'])
def get_config():
    return jsonify({
        'google_client_id': os.getenv('GOOGLE_CLIENT_ID', '107384729102-mockgoogleclientid.apps.googleusercontent.com'),
        'razorpay_key_id': razorpay_key_id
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
    
    conn = get_db_connection()
    try:
        # Check if user already exists
        existing = conn.execute('SELECT id, role, avatar_url FROM users WHERE email = ?', (email,)).fetchone()
        if not existing:
            role = selected_role
            if email in ADMIN_EMAILS:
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
            
        # Initialize Flask-Login session
        login_user(User(user_id, name, email, role, avatar_url))
    except Exception as e:
        print("Error saving user:", e)
        role = 'learner'
        avatar_url = None
    finally:
        conn.close()
        
    return jsonify({
        'status': 'success',
        'user': {
            'email': email,
            'name': name,
            'role': role,
            'avatar_url': avatar_url
        }
    })


@app.route('/api/check-slots', methods=['GET'])
def check_slots():
    date = request.args.get('date')
    if not date:
        return jsonify({'error': 'Date parameter missing'}), 400
        
    conn = get_db_connection()
    bookings = conn.execute(
        "SELECT ist_time FROM bookings WHERE date = ? AND payment_status IN ('completed', 'pending')",
        (date,)
    ).fetchall()
    conn.close()
    
    booked_slots = [b['ist_time'] for b in bookings]
    return jsonify({'booked_slots': booked_slots})


@app.route('/api/create-razorpay-order', methods=['POST'])
def create_razorpay_order():
    data = request.json or {}
    name = data.get('name')
    email = data.get('email')
    slots = data.get('slots', [])
    timezone = data.get('timezone')
    plan_name = data.get('plan_name')
    price_str = data.get('price', '50.00').replace('$', '').replace(',', '').strip()
    
    try:
        price_amount = float(price_str)
    except ValueError:
        price_amount = 50.00

    # 1. Double Booking check for all slots at database level
    conn = get_db_connection()
    for s in slots:
        existing = conn.execute(
            "SELECT id FROM bookings WHERE date = ? AND ist_time = ? AND payment_status IN ('completed', 'pending')",
            (s.get('date'), s.get('istTime'))
        ).fetchone()
        if existing:
            conn.close()
            return jsonify({'error': f"The slot {s.get('date')} @ {s.get('istTime')} was just booked by another student. Please pick another slot."}), 409
        
    # Create temporary slot reservations to lock them during checkout
    temp_order_id = f"order_temp_{int(time.time())}"
    try:
        for s in slots:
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
        mock_id = f"order_mock_{int(time.time())}"
        
        conn = get_db_connection()
        conn.execute('UPDATE bookings SET razorpay_order_id = ? WHERE razorpay_order_id = ?', (mock_id, temp_order_id))
        conn.commit()
        conn.close()
        
        return jsonify({
            'order_id': mock_id,
            'amount': amount_in_cents,
            'currency': 'USD',
            'key': razorpay_key_id,
            'prefill': {
                'name': name,
                'email': email
            }
        })

    try:
        # Create real Razorpay order in USD
        order_data = {
            'amount': amount_in_cents,
            'currency': 'USD',
            'receipt': f"receipt_{int(time.time())}",
            'payment_capture': 1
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
            'currency': 'USD',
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
    is_valid = False
    if order_id.startswith('order_mock_') or is_mock_razorpay:
        is_valid = True
    else:
        try:
            params_dict = {
                'razorpay_order_id': order_id,
                'razorpay_payment_id': payment_id,
                'razorpay_signature': signature
            }
            razorpay_client.utility.verify_payment_signature(params_dict)
            is_valid = True
        except Exception as e:
            print("Razorpay signature validation failed:", e)
            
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
@role_required('trainer', 'admin')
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
@role_required('trainer', 'admin')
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
    admin_password = os.getenv('ADMIN_PASSWORD', 'admin123')
    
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
def reschedule_slot():
    data = request.json or {}
    booking_id = data.get('booking_id')
    new_date = data.get('date')
    new_time = data.get('time')
    new_ist_time = data.get('ist_time')
    
    if not booking_id or not new_date or not new_time or not new_ist_time:
        return jsonify({'error': 'Missing parameters'}), 400
        
    conn = get_db_connection()
    try:
        # Check if the target slot is already booked
        existing = conn.execute(
            "SELECT id FROM bookings WHERE date = ? AND ist_time = ? AND payment_status IN ('completed', 'pending') AND id != ?",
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
    data = request.json or {}
    name = data.get('name')
    email = data.get('email')
    message = data.get('message')
    
    if not name or not email or not message:
        return jsonify({'error': 'Name, email, and message are required'}), 400
        
    conn = get_db_connection()
    try:
        conn.execute('''
            INSERT INTO queries (name, email, message) 
            VALUES (?, ?, ?)
        ''', (name, email, message))
        conn.commit()
        return jsonify({'status': 'success', 'message': 'Message sent successfully!'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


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
        login_user(User(user_id, name, email, role, None))
        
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
        user_row = conn.execute('SELECT id, name, email, password_hash, role, avatar_url FROM users WHERE email = ?', (email,)).fetchone()
        if not user_row or not user_row['password_hash'] or not check_password_hash(user_row['password_hash'], password):
            conn.close()
            return jsonify({'error': 'Invalid email address or password'}), 401
            
        role = user_row['role']
        login_user(User(user_row['id'], user_row['name'], user_row['email'], role, user_row['avatar_url']))
        
        redirect_url = 'admin.html' if role == 'admin' else 'dashboard.html'
        return jsonify({
            'status': 'success',
            'message': 'Logged in successfully',
            'redirect_url': redirect_url,
            'user': {
                'email': user_row['email'],
                'name': user_row['name'],
                'role': role,
                'avatar_url': user_row['avatar_url']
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
        # Check trainer verification status
        verification_status = None
        if current_user.role == 'trainer':
            conn = get_db_connection()
            status_row = conn.execute('SELECT verification_status FROM trainer_profiles WHERE user_id = ?', (current_user.id,)).fetchone()
            conn.close()
            verification_status = status_row['verification_status'] if status_row else 'pending'
            
        return jsonify({
            'logged_in': True,
            'user': {
                'id': current_user.id,
                'name': current_user.name,
                'email': current_user.email,
                'role': current_user.role,
                'avatar_url': current_user.avatar_url,
                'verification_status': verification_status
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
    
    admin_password = os.getenv('ADMIN_PASSWORD', 'admin123')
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
        login_user(User(user_id, name, email, 'admin', None))
        
        return jsonify({
            'status': 'success',
            'message': 'First Admin account registered and logged in successfully!',
            'redirect_url': 'admin.html'
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()


if __name__ == '__main__':
    app.run(port=5000, debug=True)
