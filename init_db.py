import sqlite3
import os

DB_PATH = '/Users/shridharmac/.gemini/antigravity/scratch/ddss/bookings.db'

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    import os
    os.makedirs('static/uploads/avatars', exist_ok=True)

    # Create Users table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        email TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'learner',
        avatar_url TEXT DEFAULT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # Create Bookings table
    # UNIQUE(date, ist_time) guarantees no two bookings can lock the same time slot!
    cursor.execute('''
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
    )
    ''')

    # Create Queries table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS queries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        message TEXT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    conn.commit()
    conn.close()
    print("SQLite Database initialized successfully at:", DB_PATH)

if __name__ == '__main__':
    init_db()
