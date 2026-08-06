import sqlite3
import shutil
import os
import json

DB_PATH = '/Users/shridharmac/.gemini/antigravity/scratch/ddss/bookings.db'
BACKUP_PATH = '/Users/shridharmac/.gemini/antigravity/scratch/ddss/bookings_backup.db'

def run_migration():
    print("Starting database migration...")
    
    # 1. Back up database
    if os.path.exists(DB_PATH):
        shutil.copyfile(DB_PATH, BACKUP_PATH)
        print(f"Backup copy of database created successfully at: {BACKUP_PATH}")
    else:
        print("No existing bookings.db found to migrate. Running fresh schema creation...")
        # If database file doesn't exist, init_db.py will handle creation
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    try:
        # 2. Check if users table needs migration (does it lack an 'id' column?)
        cursor.execute("PRAGMA table_info(users)")
        columns = [row['name'] for row in cursor.fetchall()]
        
        if 'id' not in columns:
            print("Migrating 'users' table structure to include auto-incrementing integer 'id'...")
            
            # Rename existing users table to temporary table
            cursor.execute("ALTER TABLE users RENAME TO users_old")
            
            # Create new users table with integer ID primary key
            cursor.execute('''
            CREATE TABLE users (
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
            
            # Copy users from old table into new table
            cursor.execute('''
            INSERT INTO users (name, email, role, avatar_url, created_at)
            SELECT name, email, role, avatar_url, created_at FROM users_old
            ''')
            
            # Drop old temporary table
            cursor.execute("DROP TABLE users_old")
            print("'users' table successfully migrated.")
        else:
            print("'users' table already has correct schema. Skipping users restructuring...")

        # 3. Create all new marketplace tables
        
        # trainer_profiles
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

        # learner_profiles
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS learner_profiles (
            user_id INTEGER PRIMARY KEY,
            goals TEXT DEFAULT NULL,
            preferred_style TEXT DEFAULT NULL,
            level TEXT DEFAULT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        ''')

        # courses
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

        # batches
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

        # enrollments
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

        # attendance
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

        # payments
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

        # reviews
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

        # messages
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

        # notifications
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

        # admin_audit_log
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
        
        print("Marketplace tables created successfully.")

        # 4. Migrate and Seed profile tables for existing users
        cursor.execute("SELECT id, role FROM users")
        user_rows = cursor.fetchall()
        for u in user_rows:
            uid = u['id']
            role = u['role']
            
            if role == 'trainer':
                cursor.execute("INSERT OR IGNORE INTO trainer_profiles (user_id, bio, verification_status) VALUES (?, 'Professional Dhwani instructor.', 'approved')", (uid,))
            elif role == 'learner':
                cursor.execute("INSERT OR IGNORE INTO learner_profiles (user_id, goals) VALUES (?, 'Learn classical Indian dance styles.')", (uid,))

        # 5. Populate Course & Batch values from existing bookings logs
        cursor.execute("SELECT id FROM users WHERE role = 'trainer' LIMIT 1")
        trainer_row = cursor.fetchone()
        
        # Seed a default trainer if none exists to link courses
        if not trainer_row:
            cursor.execute("INSERT INTO users (name, email, role) VALUES ('Trainer Person', 'trainer@dhwanidanceschool.com', 'trainer')")
            conn.commit()
            cursor.execute("SELECT id FROM users WHERE email = 'trainer@dhwanidanceschool.com'")
            trainer_row = cursor.fetchone()
            cursor.execute("INSERT OR IGNORE INTO trainer_profiles (user_id, bio, verification_status) VALUES (?, 'Professional Dhwani instructor.', 'approved')", (trainer_row['id'],))
            
        trainer_id = trainer_row['id']

        # Ensure a default trial course exists
        cursor.execute("SELECT id FROM courses WHERE title = '3-Day Trial Class'")
        course_row = cursor.fetchone()
        if not course_row:
            cursor.execute('''
            INSERT INTO courses (trainer_id, title, description, style, level, duration_weeks, price, is_active)
            VALUES (?, '3-Day Trial Class', 'Experience our professional guidance in this 3-day introductory pass.', 'Trial', 'Beginner', 1, 50.0, 1)
            ''', (trainer_id,))
            conn.commit()
            cursor.execute("SELECT id FROM courses WHERE title = '3-Day Trial Class'")
            course_row = cursor.fetchone()
            
        course_id = course_row['id']

        # Ensure a default trial batch exists
        cursor.execute("SELECT id FROM batches WHERE course_id = ?", (course_id,))
        batch_row = cursor.fetchone()
        if not batch_row:
            cursor.execute('''
            INSERT INTO batches (course_id, schedule, mode, max_seats, seats_filled, start_date)
            VALUES (?, '{"days": ["Mon", "Wed", "Fri"], "time": "05:00 PM"}', 'online', 20, 0, '2026-08-10')
            ''', (course_id,))
            conn.commit()
            cursor.execute("SELECT id FROM batches WHERE course_id = ?", (course_id,))
            batch_row = cursor.fetchone()
            
        batch_id = batch_row['id']

        # 6. Migrate existing bookings into payments, enrollments, and attendance
        cursor.execute("SELECT DISTINCT razorpay_order_id, user_email, payment_status, amount FROM bookings WHERE razorpay_order_id IS NOT NULL")
        distinct_bookings = cursor.fetchall()
        
        for b in distinct_bookings:
            order_id = b['razorpay_order_id']
            email = b['user_email']
            p_status = b['payment_status']
            amount = b['amount']
            
            # Find the user's integer ID
            cursor.execute("SELECT id FROM users WHERE email = ?", (email,))
            u_row = cursor.fetchone()
            if not u_row:
                # If user doesn't exist, create them
                cursor.execute("INSERT INTO users (name, email, role) VALUES ('Student Guest', ?, 'learner')", (email,))
                conn.commit()
                cursor.execute("SELECT id FROM users WHERE email = ?", (email,))
                u_row = cursor.fetchone()
                cursor.execute("INSERT OR IGNORE INTO learner_profiles (user_id) VALUES (?)", (u_row['id'],))
                
            learner_id = u_row['id']
            
            # Check if enrollment already exists for this learner in this trial batch
            cursor.execute("SELECT id FROM enrollments WHERE learner_id = ? AND batch_id = ?", (learner_id, batch_id))
            enroll_row = cursor.fetchone()
            
            if not enroll_row:
                enroll_status = 'active' if p_status == 'completed' else 'pending_payment'
                cursor.execute('''
                INSERT INTO enrollments (learner_id, batch_id, status, payment_status)
                VALUES (?, ?, ?, ?)
                ''', (learner_id, batch_id, enroll_status, p_status))
                conn.commit()
                cursor.execute("SELECT id FROM enrollments WHERE learner_id = ? AND batch_id = ?", (learner_id, batch_id))
                enroll_row = cursor.fetchone()
                
            enroll_id = enroll_row['id']
            
            # Check if payment already exists
            cursor.execute("SELECT id FROM payments WHERE razorpay_order_id = ?", (order_id,))
            pay_row = cursor.fetchone()
            if not pay_row:
                cursor.execute('''
                INSERT INTO payments (enrollment_id, amount, razorpay_order_id, status)
                VALUES (?, ?, ?, ?)
                ''', (enroll_id, amount, order_id, p_status))
                
            # Migrate slots to attendance records
            cursor.execute("SELECT date, class_status FROM bookings WHERE razorpay_order_id = ?", (order_id,))
            slots = cursor.fetchall()
            for s in slots:
                session_date = s['date']
                c_status = s['class_status']
                present = 1 if c_status == 'attended' else 0
                
                # Check if attendance already logged
                cursor.execute("SELECT id FROM attendance WHERE enrollment_id = ? AND session_date = ?", (enroll_id, session_date))
                att_row = cursor.fetchone()
                if not att_row:
                    cursor.execute('''
                    INSERT INTO attendance (enrollment_id, session_date, present, marked_by)
                    VALUES (?, ?, ?, ?)
                    ''', (enroll_id, session_date, present, trainer_id))

        conn.commit()
        print("Data migration completed successfully.")
        
    except Exception as e:
        conn.rollback()
        print(f"Error during migration: {e}")
        raise e
    finally:
        conn.close()

if __name__ == '__main__':
    run_migration()
