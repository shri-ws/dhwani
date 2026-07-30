import os
import time
import sqlite3
from flask import Flask, jsonify, request
from dotenv import load_dotenv
import stripe
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from twilio.rest import Client

load_dotenv()

app = Flask(__name__)

# Configure Stripe Publishable/Secret Keys
stripe.api_key = os.getenv('STRIPE_SECRET_KEY')

DB_PATH = '/Users/shridharmac/.gemini/antigravity/scratch/ddss/bookings.db'

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# CORS Response Header Configuration (Allows localhost frontend to call backend port)
@app.after_request
def add_cors_headers(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods', 'GET,POST,OPTIONS')
    return response

# Verify Google Client ID ID token
def verify_google_token(token):
    google_client_id = os.getenv('GOOGLE_CLIENT_ID')
    if not google_client_id or 'mock' in google_client_id:
        # Mock payload fallback for development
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

# Dispatches Template SMS/WhatsApp Booking notifications to Owner
def send_whatsapp_notification(name, email, date, time_val, tz, ist_time):
    account_sid = os.getenv('TWILIO_ACCOUNT_SID')
    auth_token = os.getenv('TWILIO_AUTH_TOKEN')
    from_number = os.getenv('TWILIO_WHATSAPP_NUMBER', 'whatsapp:+14155238886')
    to_number = os.getenv('OWNER_WHATSAPP_NUMBER', 'whatsapp:+918874826336')
    
    if not account_sid or not auth_token or 'mock' in account_sid:
        print("\n=== [MOCK WHATSAPP PIPELINE DISPATCH] ===")
        print(f"To: {to_number}")
        print(f"Body: 🌟 New Booking Notification!\nStudent: {name} ({email})\nDate: {date}\nCustomer Time: {time_val} ({tz})\nIndian Time: {ist_time}")
        print("==========================================\n")
        return True
        
    try:
        client = Client(account_sid, auth_token)
        message_body = (
            f"🌟 *New Trial Booking Confirmation* 🌟\n\n"
            f"👤 *Student Name:* {name}\n"
            f"📧 *Email:* {email}\n"
            f"📅 *Date:* {date}\n"
            f"⏰ *Customer Local Time:* {time_val} ({tz})\n"
            f"🇮🇳 *India Standard Time:* {ist_time}\n\n"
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
        print("Failed to dispatchTwilio WhatsApp notification:", e)
        return False


@app.route('/api/config', methods=['GET'])
def get_config():
    return jsonify({
        'google_client_id': os.getenv('GOOGLE_CLIENT_ID', '107384729102-mockgoogleclientid.apps.googleusercontent.com')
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
    
    # Save user details to database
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
    # Query only completed or pending locked transactions
    bookings = conn.execute(
        "SELECT ist_time FROM bookings WHERE date = ? AND payment_status IN ('completed', 'pending')",
        (date,)
    ).fetchall()
    conn.close()
    
    booked_slots = [b['ist_time'] for b in bookings]
    return jsonify({'booked_slots': booked_slots})


@app.route('/api/create-checkout-session', methods=['POST'])
def create_checkout_session():
    data = request.json or {}
    name = data.get('name')
    email = data.get('email')
    date = data.get('date')
    time_val = data.get('time')
    timezone = data.get('timezone')
    ist_time = data.get('ist_time')
    plan_name = data.get('plan_name')
    price_str = data.get('price', '50.00').replace('$', '').replace(',', '').strip()
    
    try:
        price_amount = float(price_str)
    except ValueError:
        price_amount = 50.00

    # 1. Double Booking check at database level
    conn = get_db_connection()
    existing = conn.execute(
        "SELECT id FROM bookings WHERE date = ? AND ist_time = ? AND payment_status IN ('completed', 'pending')",
        (date, ist_time)
    ).fetchone()
    
    if existing:
        conn.close()
        return jsonify({'error': 'This time slot was just booked by another student. Please pick another slot.'}), 409
        
    # Create temporary slot reservation to lock it during checkout
    stripe_session_id = f"sess_temp_{int(time.time())}"
    try:
        conn.execute('''
            INSERT INTO bookings (user_email, date, time, timezone, ist_time, plan_name, amount, payment_status, stripe_session_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        ''', (email, date, time_val, timezone, ist_time, plan_name, int(price_amount), stripe_session_id))
        conn.commit()
    except Exception as e:
        conn.close()
        return jsonify({'error': 'Slot locking failed. It might have been selected just now.'}), 409
    conn.close()

    # 2. Redirect to Stripe
    if not stripe.api_key or 'mock' in stripe.api_key:
        # Mock payment verification URL for local development
        mock_id = f"mock_sess_{int(time.time())}"
        # Update session ID in db
        conn = get_db_connection()
        conn.execute('UPDATE bookings SET stripe_session_id = ? WHERE stripe_session_id = ?', (mock_id, stripe_session_id))
        conn.commit()
        conn.close()
        
        mock_url = f"http://localhost:8080/register.html?session_id={mock_id}"
        return jsonify({'id': mock_id, 'url': mock_url})

    try:
        checkout_session = stripe.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[
                {
                    'price_data': {
                        'currency': 'usd',
                        'product_data': {
                            'name': f"Dhwani - {plan_name}",
                            'description': f"Trial Lesson on {date} at {time_val} ({timezone}) / {ist_time}",
                        },
                        'unit_amount': int(price_amount * 100),
                    },
                    'quantity': 1,
                },
            ],
            mode='payment',
            success_url=f"http://localhost:8080/register.html?session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url="http://localhost:8080/register.html?cancel=true",
            metadata={
                'temp_session_id': stripe_session_id
            }
        )
        
        # Link real Stripe checkout session id
        conn = get_db_connection()
        conn.execute('UPDATE bookings SET stripe_session_id = ? WHERE stripe_session_id = ?', (checkout_session.id, stripe_session_id))
        conn.commit()
        conn.close()
        
        return jsonify({'id': checkout_session.id, 'url': checkout_session.url})
    except Exception as e:
        # Release the lock if Stripe session creation fails
        conn = get_db_connection()
        conn.execute('DELETE FROM bookings WHERE stripe_session_id = ?', (stripe_session_id,))
        conn.commit()
        conn.close()
        return jsonify({'error': str(e)}), 400


@app.route('/api/confirm-booking', methods=['GET'])
def confirm_booking():
    session_id = request.args.get('session_id')
    if not session_id:
        return jsonify({'error': 'session_id missing'}), 400
        
    conn = get_db_connection()
    booking = conn.execute('SELECT * FROM bookings WHERE stripe_session_id = ?', (session_id,)).fetchone()
    
    if not booking:
        conn.close()
        return jsonify({'error': 'Booking session not found'}), 404
        
    # Check if payment is already confirmed
    if booking['payment_status'] == 'completed':
        # Retrieve user email
        user = conn.execute('SELECT name FROM users WHERE email = ?', (booking['user_email'],)).fetchone()
        conn.close()
        return jsonify({
            'status': 'success',
            'booking': {
                'name': user['name'] if user else 'Student',
                'email': booking['user_email'],
                'date': booking['date'],
                'time': booking['time'],
                'timezone': booking['timezone'],
                'ist_time': booking['ist_time'],
                'plan_name': booking['plan_name'],
                'price': f"${booking['amount']}.00"
            }
        })
        
    # Verify transaction payment status
    is_paid = False
    if session_id.startswith('mock_sess_'):
        is_paid = True
    else:
        try:
            session = stripe.checkout.Session.retrieve(session_id)
            if session.payment_status == 'paid':
                is_paid = True
        except Exception as e:
            print("Stripe retrieval error:", e)
            
    if is_paid:
        conn.execute(
            "UPDATE bookings SET payment_status = 'completed' WHERE stripe_session_id = ?",
            (session_id,)
        )
        conn.commit()
        
        # Send WhatsApp Alert
        user = conn.execute('SELECT name FROM users WHERE email = ?', (booking['user_email'],)).fetchone()
        name = user['name'] if user else 'Student'
        
        send_whatsapp_notification(
            name=name,
            email=booking['user_email'],
            date=booking['date'],
            time_val=booking['time'],
            tz=booking['timezone'],
            ist_time=booking['ist_time']
        )
        
        conn.close()
        return jsonify({
            'status': 'success',
            'booking': {
                'name': name,
                'email': booking['user_email'],
                'date': booking['date'],
                'time': booking['time'],
                'timezone': booking['timezone'],
                'ist_time': booking['ist_time'],
                'plan_name': booking['plan_name'],
                'price': f"${booking['amount']}.00"
            }
        })
    else:
        conn.close()
        return jsonify({'status': 'pending', 'error': 'Payment not completed yet'}), 402

if __name__ == '__main__':
    # Start Flask API server locally on Port 5000
    app.run(port=5000, debug=True)
