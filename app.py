from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import json
import os
import datetime
import uuid
import sqlite3

app = Flask(__name__)
app.secret_key = 'shadow_secret_key_2026_ultra_secure'

# Load config
with open('config.json', 'r') as f:
    CONFIG = json.load(f)

# SQLite DB path - works on Vercel tmp
DB_PATH = '/tmp/shadow.db'

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    # Users table - NO email, only username/password
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            created_at TEXT NOT NULL,
            role TEXT DEFAULT 'user'
        )
    """)

    # Links table
    c.execute("""
        CREATE TABLE IF NOT EXISTS links (
            id TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL,
            clicks INTEGER DEFAULT 0
        )
    """)

    # Visitors table
    c.execute("""
        CREATE TABLE IF NOT EXISTS visitors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            link_id TEXT NOT NULL,
            ip TEXT,
            user_agent TEXT,
            time TEXT NOT NULL,
            referrer TEXT
        )
    """)

    # Captures table
    c.execute("""
        CREATE TABLE IF NOT EXISTS captures (
            id TEXT PRIMARY KEY,
            target TEXT NOT NULL,
            type TEXT NOT NULL,
            status TEXT DEFAULT 'Active',
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL
        )
    """)

    # Insert default admin if not exists
    c.execute("SELECT * FROM users WHERE username = 'admin'")
    if not c.fetchone():
        c.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?)",
                  (str(uuid.uuid4())[:8], 'admin', 'shadowadmin749926n', 
                   datetime.datetime.now().isoformat(), 'admin'))

    conn.commit()
    conn.close()

init_db()

# ==================== LOADING SCREEN ====================
@app.route('/')
def loading():
    return render_template('loading.html', config=CONFIG)

# ==================== AUTH PAGES ====================
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username = ? AND password = ?", (username, password))
        user = c.fetchone()
        conn.close()

        if user:
            session['user'] = username
            session['role'] = user['role']
            return redirect(url_for('dashboard'))

        return render_template('login.html', config=CONFIG, error="Invalid username or password!")

    return render_template('login.html', config=CONFIG, error=None)

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if not username or not password:
            return render_template('signup.html', config=CONFIG, error="Username and password required!")

        conn = get_db()
        c = conn.cursor()

        # Check if username exists
        c.execute("SELECT * FROM users WHERE username = ?", (username,))
        if c.fetchone():
            conn.close()
            return render_template('signup.html', config=CONFIG, error="Username already taken!")

        # Create user - NO email field
        user_id = str(uuid.uuid4())[:8]
        c.execute("INSERT INTO users (id, username, password, created_at, role) VALUES (?, ?, ?, ?, ?)",
                  (user_id, username, password, datetime.datetime.now().isoformat(), 'user'))
        conn.commit()
        conn.close()

        session['user'] = username
        session['role'] = 'user'
        return redirect(url_for('dashboard'))

    return render_template('signup.html', config=CONFIG, error=None)

# ==================== MAIN DASHBOARD ====================
@app.route('/dashboard')
def dashboard():
    if not session.get('user'):
        return redirect(url_for('login'))

    conn = get_db()
    c = conn.cursor()
    current_user = session.get('user')
    is_admin = session.get('role') == 'admin'

    # Get user links
    if is_admin:
        c.execute("SELECT * FROM links ORDER BY created_at DESC")
    else:
        c.execute("SELECT * FROM links WHERE created_by = ? ORDER BY created_at DESC", (current_user,))
    links = [dict(row) for row in c.fetchall()]

    # Get visitors for each link
    for link in links:
        c.execute("SELECT * FROM visitors WHERE link_id = ? ORDER BY time DESC", (link['id'],))
        link['visitors'] = [dict(row) for row in c.fetchall()]

    # Get user captures
    if is_admin:
        c.execute("SELECT * FROM captures ORDER BY created_at DESC")
    else:
        c.execute("SELECT * FROM captures WHERE created_by = ? ORDER BY created_at DESC", (current_user,))
    captures = [dict(row) for row in c.fetchall()]

    # Get all users for admin
    users = []
    if is_admin:
        c.execute("SELECT * FROM users ORDER BY created_at DESC")
        users = [dict(row) for row in c.fetchall()]

    conn.close()

    return render_template('dashboard.html', config=CONFIG, 
                          links=links, captures=captures, users=users,
                          is_admin=is_admin, current_user=current_user)

# ==================== LINK TRACKING ====================
@app.route('/api/track', methods=['POST'])
def track_link():
    if not session.get('user'):
        return jsonify({"error": "Unauthorized"}), 401

    url = request.json.get('url', '')
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url

    track_id = str(uuid.uuid4())[:8]
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO links (id, url, created_at, created_by, clicks) VALUES (?, ?, ?, ?, ?)",
              (track_id, url, datetime.datetime.now().isoformat(), session.get('user'), 0))
    conn.commit()
    conn.close()

    track_url = request.host_url + 't/' + track_id
    return jsonify({"success": True, "track_id": track_id, "track_url": track_url})

@app.route('/t/<track_id>')
def redirect_track(track_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM links WHERE id = ?", (track_id,))
    link = c.fetchone()

    if link:
        # Update clicks
        c.execute("UPDATE links SET clicks = clicks + 1 WHERE id = ?", (track_id,))
        # Add visitor
        c.execute("""
            INSERT INTO visitors (link_id, ip, user_agent, time, referrer)
            VALUES (?, ?, ?, ?, ?)
        """, (track_id, request.remote_addr, 
              request.headers.get('User-Agent', ''),
              datetime.datetime.now().isoformat(),
              request.headers.get('Referer', 'Direct')))
        conn.commit()
        conn.close()
        return redirect(link['url'])

    conn.close()
    return "Link not found", 404

# ==================== CAPTURE SYSTEM ====================
@app.route('/api/capture', methods=['POST'])
def capture_data():
    if not session.get('user'):
        return jsonify({"error": "Unauthorized"}), 401

    target = request.json.get('target', '')
    capture_type = request.json.get('type', 'screenshot')
    capture_id = str(uuid.uuid4())[:8]

    conn = get_db()
    c = conn.cursor()
    c.execute("""
        INSERT INTO captures (id, target, type, status, created_at, created_by)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (capture_id, target, capture_type, 'Active', 
          datetime.datetime.now().isoformat(), session.get('user')))
    conn.commit()
    conn.close()

    return jsonify({"success": True, "capture_id": capture_id})

# ==================== DELETE APIs ====================
@app.route('/api/delete_link/<link_id>', methods=['DELETE'])
def delete_link(link_id):
    if not session.get('user'):
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM links WHERE id = ?", (link_id,))
    c.execute("DELETE FROM visitors WHERE link_id = ?", (link_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/delete_capture/<cap_id>', methods=['DELETE'])
def delete_capture(cap_id):
    if not session.get('user'):
        return jsonify({"error": "Unauthorized"}), 401

    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM captures WHERE id = ?", (cap_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

# ==================== TEMPLATES ====================
@app.route('/template/<name>')
def template_page(name):
    templates = [
        "netflix", "instagram", "facebook", "google", "tiktok", "pubg",
        "whatsapp", "snapchat", "twitter", "youtube", "spotify", "discord",
        "steam", "epicgames", "roblox", "minecraft", "fortnite", "callofduty",
        "freefire", "amongus", "paypal", "amazon", "flipkart", "daraz",
        "zoom", "telegram", "signal", "linkedin", "github"
    ]
    if name not in templates:
        return "Template not found", 404
    return render_template(f'templates/{name}.html', config=CONFIG)

# ==================== LOGOUT ====================
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('loading'))

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
