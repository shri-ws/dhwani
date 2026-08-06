import sqlite3
import os

DB_PATH = '/Users/shridharmac/.gemini/antigravity/scratch/ddss/bookings.db'

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    os.makedirs('static/uploads/avatars', exist_ok=True)

    # 1. Create Users table (with integer ID PRIMARY KEY)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        phone TEXT DEFAULT NULL,
        password_hash TEXT DEFAULT NULL,
        role TEXT NOT NULL DEFAULT 'learner',
        avatar_url TEXT DEFAULT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # 2. Create Bookings table (legacy slot details mapping)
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

    # 3. Create Queries table (legacy contact inbox log)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS queries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        message TEXT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 4. Create Trainer Profiles table
    cursor.execute('''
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
    )
    ''')

    # 5. Create Learner Profiles table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS learner_profiles (
        user_id INTEGER PRIMARY KEY,
        goals TEXT DEFAULT NULL,
        preferred_style TEXT DEFAULT NULL,
        level TEXT DEFAULT NULL,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    ''')

    # 6. Create Courses table
    cursor.execute('''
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
        FOREIGN KEY(trainer_id) REFERENCES users(id) ON DELETE CASCADE
    )
    ''')

    # 7. Create Batches table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS batches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        course_id INTEGER NOT NULL,
        schedule TEXT DEFAULT NULL,
        mode TEXT NOT NULL DEFAULT 'online',
        max_seats INTEGER DEFAULT 0,
        seats_filled INTEGER DEFAULT 0,
        start_date TEXT DEFAULT NULL,
        FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
    )
    ''')

    # 8. Create Enrollments table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS enrollments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        learner_id INTEGER NOT NULL,
        batch_id INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending_payment',
        payment_status TEXT NOT NULL DEFAULT 'pending',
        enrolled_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(learner_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(batch_id) REFERENCES batches(id) ON DELETE CASCADE
    )
    ''')

    # 9. Create Attendance table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        enrollment_id INTEGER NOT NULL,
        session_date TEXT NOT NULL,
        present INTEGER NOT NULL DEFAULT 0,
        marked_by INTEGER NOT NULL,
        FOREIGN KEY(enrollment_id) REFERENCES enrollments(id) ON DELETE CASCADE,
        FOREIGN KEY(marked_by) REFERENCES users(id) ON DELETE CASCADE
    )
    ''')

    # 10. Create Payments table
    cursor.execute('''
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
    )
    ''')

    # 11. Create Reviews table
    cursor.execute('''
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
    )
    ''')

    # 12. Create Messages table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_id INTEGER NOT NULL,
        receiver_id INTEGER NOT NULL,
        content TEXT NOT NULL,
        sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        read_at DATETIME DEFAULT NULL,
        FOREIGN KEY(sender_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(receiver_id) REFERENCES users(id) ON DELETE CASCADE
    )
    ''')

    # 13. Create Notifications table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        type TEXT DEFAULT NULL,
        content TEXT NOT NULL,
        is_read INTEGER NOT NULL DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    ''')

    # 14. Create Admin Audit Log table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS admin_audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        admin_id INTEGER NOT NULL,
        action TEXT NOT NULL,
        target_type TEXT DEFAULT NULL,
        target_id INTEGER DEFAULT NULL,
        details TEXT DEFAULT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(admin_id) REFERENCES users(id) ON DELETE CASCADE
    )
    ''')
    
    conn.commit()
    conn.close()
    print("SQLite Database initialized successfully at:", DB_PATH)
    
    # Run seed function
    seed_marketplace_data()

def seed_marketplace_data():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    print("Checking if database needs marketplace seeding...")
    # Only seed if no trainers exist
    cursor.execute("SELECT COUNT(*) as count FROM users WHERE role = 'trainer'")
    trainer_count = cursor.fetchone()['count']
    
    if trainer_count == 0:
        print("Seeding marketplace sample data (Trainers, Courses, Batches, Reviews)...")
        
        # 1. Insert Trainers
        trainers = [
            ("Rohan Sharma", "rohan@dhwanidanceschool.com", "9876543210", "Bharatanatyam & Classical Dance expert.", "Bharatanatyam, Kuchipudi", 8, 30.0, "Delhi", "static/uploads/avatars/trainer_rohan.png"),
            ("Anjali Mehta", "anjali@dhwanidanceschool.com", "8765432109", "Expressive Kathak performer and teacher.", "Kathak, Semi-Classical", 5, 25.0, "Mumbai", "static/uploads/avatars/trainer_anjali.png")
        ]
        
        from werkzeug.security import generate_password_hash
        hashed_pass = generate_password_hash("password123")
        
        for name, email, phone, bio, specs, exp, rate, city, avatar in trainers:
            cursor.execute('''
                INSERT INTO users (name, email, phone, password_hash, role, avatar_url)
                VALUES (?, ?, ?, ?, 'trainer', ?)
            ''', (name, email, phone, hashed_pass, avatar))
            user_id = cursor.lastrowid
            
            cursor.execute('''
                INSERT INTO trainer_profiles (user_id, bio, specializations, experience_years, hourly_rate, city, availability, verification_status, rating_avg)
                VALUES (?, ?, ?, ?, ?, ?, '{"days": ["Monday", "Wednesday", "Friday"], "slots": ["08:00 AM", "05:00 PM"]}', 'approved', 4.8)
            ''', (user_id, bio, specs, exp, rate, city))
            
            # 2. Insert Course for each Trainer
            if "Bharatanatyam" in specs:
                cursor.execute('''
                    INSERT INTO courses (trainer_id, title, description, style, level, duration_weeks, price_type, price, thumbnail_url, is_active)
                    VALUES (?, 'Bharatanatyam Foundations', 'Learn fundamental mudras, adavus, and rhythmic footwork in Bharatanatyam.', 'Bharatanatyam', 'Beginner', 8, 'paid', 120.0, 'static/img/course_bh.jpg', 1)
                ''', (user_id,))
                course_id = cursor.lastrowid
                
                # Insert Batch
                cursor.execute('''
                    INSERT INTO batches (course_id, schedule, mode, max_seats, seats_filled, start_date)
                    VALUES (?, '{"days": ["Mon", "Wed", "Fri"], "time": "08:00 AM"}', 'online', 15, 0, '2026-08-15')
                ''', (course_id,))
            else:
                cursor.execute('''
                    INSERT INTO courses (trainer_id, title, description, style, level, duration_weeks, price_type, price, thumbnail_url, is_active)
                    VALUES (?, 'Kathak Storytelling & Expression', 'Master the art of Kathak chakkars, footwork, and abhinaya storytelling.', 'Kathak', 'Intermediate', 10, 'paid', 150.0, 'static/img/course_kh.jpg', 1)
                ''', (user_id,))
                course_id = cursor.lastrowid
                
                # Insert Batch
                cursor.execute('''
                    INSERT INTO batches (course_id, schedule, mode, max_seats, seats_filled, start_date)
                    VALUES (?, '{"days": ["Tue", "Thu"], "time": "05:00 PM"}', 'hybrid', 12, 0, '2026-08-16')
                ''', (course_id,))

        conn.commit()
        print("Marketplace seeding complete.")
    else:
        print("Trainers already exist in the database. Seeding skipped.")
        
    conn.close()

if __name__ == '__main__':
    init_db()
