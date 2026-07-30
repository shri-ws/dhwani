import os
import time
import sqlite3
from flask import Flask, jsonify, request
from dotenv import load_dotenv
import razorpay
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from twilio.rest import Client

load_dotenv(override=True)

app = Flask(__name__)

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
    if not token:
        return jsonify({'error': 'Token missing'}), 400
        
    user_info = verify_google_token(token)
    if not user_info:
        return jsonify({'error': 'Invalid Google token'}), 401
        
    email = user_info.get('email')
    name = user_info.get('name', 'Student')
    
    conn = get_db_connection()
    try:
        conn.execute('INSERT OR REPLACE INTO users (email, name) VALUES (?, ?)', (email, name))
        conn.commit()
    except Exception as e:
        print("Error saving user:", e)
    finally:
        conn.close()
        
    return jsonify({
        'status': 'success',
        'user': {
            'email': email,
            'name': name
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

if __name__ == '__main__':
    app.run(port=5000, debug=True)
