from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
import mysql.connector
from mysql.connector import Error
from datetime import date

app = Flask(__name__)
CORS(app)

db_config = {
    'host': 'localhost',
    'user': 'root',
    'password': 'Csecore#1',   # ← CHANGE THIS
    'database': 'truthtrace_db'
}

def get_conn():
    return mysql.connector.connect(**db_config)

# ─────────────────────────────────────────
#  INIT DB  –  run once on startup
# ─────────────────────────────────────────
def init_db():
    try:
        conn = mysql.connector.connect(
            host=db_config['host'],
            user=db_config['user'],
            password=db_config['password']
        )
        cur = conn.cursor()
        cur.execute("CREATE DATABASE IF NOT EXISTS truthtrace_db")
        cur.execute("USE truthtrace_db")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS Source (
                SourceID        INT AUTO_INCREMENT PRIMARY KEY,
                Name            VARCHAR(150) NOT NULL,
                Domain          VARCHAR(150),
                Country         VARCHAR(100),
                EstablishedYear INT
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS Author (
                AuthorID    INT AUTO_INCREMENT PRIMARY KEY,
                Name        VARCHAR(150) NOT NULL,
                Affiliation VARCHAR(200),
                Email       VARCHAR(150)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS Article (
                ArticleID   INT AUTO_INCREMENT PRIMARY KEY,
                Title       TEXT NOT NULL,
                PublishDate DATE,
                SourceID    INT,
                AuthorID    INT,
                FOREIGN KEY (SourceID) REFERENCES Source(SourceID),
                FOREIGN KEY (AuthorID) REFERENCES Author(AuthorID)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS FactCheck (
                CheckID          INT AUTO_INCREMENT PRIMARY KEY,
                ArticleID        INT,
                Status           ENUM('Verified','Fake','Unverified') DEFAULT 'Unverified',
                VerifiedBy       VARCHAR(150),
                VerificationDate DATE,
                FOREIGN KEY (ArticleID) REFERENCES Article(ArticleID)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS CredibilityScore (
                ScoreID     INT AUTO_INCREMENT PRIMARY KEY,
                SourceID    INT,
                ScoreValue  DECIMAL(5,2),
                LastUpdated DATE,
                FOREIGN KEY (SourceID) REFERENCES Source(SourceID)
            )
        """)

        # ── seed sample data only if empty ──
        cur.execute("SELECT COUNT(*) FROM Source")
        if cur.fetchone()[0] == 0:
            sources = [
                ('The Hindu',        'thehindu.com',    'India', 1878),
                ('BBC News',         'bbc.com',         'UK',    1922),
                ('Times of India',   'timesofindia.com','India', 1838),
                ('NDTV',             'ndtv.com',        'India', 1988),
                ('Reuters',          'reuters.com',     'UK',    1851),
                ('Alt News',         'altnews.in',      'India', 2017),
                ('Fake Daily Post',  'fakedailypost.xyz','Unknown', 2020),
            ]
            cur.executemany(
                "INSERT INTO Source (Name,Domain,Country,EstablishedYear) VALUES (%s,%s,%s,%s)",
                sources
            )

            authors = [
                ('Priya Sharma',  'The Hindu',  'priya@thehindu.com'),
                ('Ravi Kumar',    'NDTV',       'ravi@ndtv.com'),
                ('John Smith',    'BBC',        'john@bbc.com'),
                ('Anjali Mehta',  'Alt News',   'anjali@altnews.in'),
                ('Unknown Writer','None',       'unknown@fake.xyz'),
            ]
            cur.executemany(
                "INSERT INTO Author (Name,Affiliation,Email) VALUES (%s,%s,%s)",
                authors
            )

            articles = [
                ('Government Launches New Digital Literacy Program',        '2025-03-10', 1, 1),
                ('Scientists Discover New Treatment for Malaria',           '2025-02-20', 2, 3),
                ('Viral: Did PM Modi say XYZ? Fact Check',                  '2025-04-01', 6, 4),
                ('SHOCKING: 5G Towers Cause Disease – Doctors Confirm',     '2025-01-15', 7, 5),
                ('India GDP Grows 7.2% in Q4 2024',                        '2025-03-28', 1, 1),
                ('Misleading Clip of Election Rally Circulates on WhatsApp','2025-04-03', 6, 4),
            ]
            cur.executemany(
                "INSERT INTO Article (Title,PublishDate,SourceID,AuthorID) VALUES (%s,%s,%s,%s)",
                articles
            )

            fact_checks = [
                (1, 'Verified',   'Editorial Team',  '2025-03-11'),
                (2, 'Verified',   'Science Desk',    '2025-02-21'),
                (3, 'Fake',       'Alt News Team',   '2025-04-02'),
                (4, 'Fake',       'Fact Check India','2025-01-16'),
                (5, 'Verified',   'Economics Desk',  '2025-03-29'),
                (6, 'Fake',       'Alt News Team',   '2025-04-04'),
            ]
            cur.executemany(
                "INSERT INTO FactCheck (ArticleID,Status,VerifiedBy,VerificationDate) VALUES (%s,%s,%s,%s)",
                fact_checks
            )

            scores = [
                (1, 91.50, '2025-04-01'),
                (2, 88.00, '2025-04-01'),
                (3, 75.00, '2025-04-01'),
                (4, 72.00, '2025-04-01'),
                (5, 95.00, '2025-04-01'),
                (6, 62.00, '2025-04-01'),
                (7, 12.00, '2025-04-01'),
            ]
            cur.executemany(
                "INSERT INTO CredibilityScore (SourceID,ScoreValue,LastUpdated) VALUES (%s,%s,%s)",
                scores
            )

        conn.commit()
        print("✅ Database initialized!")
    except Error as e:
        print("DB Init Error:", e)
    finally:
        if conn.is_connected():
            cur.close(); conn.close()


# ─────────────────────────────────────────
#  ROUTES
# ─────────────────────────────────────────
@app.route('/')
def index():
    return render_template('index.html')


# ── Analyze: search articles + source credibility ──
@app.route('/analyze', methods=['POST'])
def analyze():
    data   = request.json
    text   = data.get('text', '').strip()
    if not text:
        return jsonify({"error": "No text provided"}), 400

    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)

        # Search articles whose title contains any keyword
        keywords = [w for w in text.split() if len(w) > 4][:5]
        if not keywords:
            keywords = text.split()[:3]

        like_clauses = " OR ".join(["a.Title LIKE %s"] * len(keywords))
        params       = [f"%{k}%" for k in keywords]

        query = f"""
            SELECT a.ArticleID, a.Title, a.PublishDate,
                   s.Name AS SourceName, s.Domain,
                   s.Country,
                   COALESCE(cs.ScoreValue, 50) AS ScoreValue,
                   fc.Status AS FactStatus,
                   fc.VerifiedBy,
                   au.Name AS AuthorName
            FROM Article a
            JOIN Source s          ON a.SourceID = s.SourceID
            LEFT JOIN CredibilityScore cs ON cs.SourceID = s.SourceID
            LEFT JOIN FactCheck fc ON fc.ArticleID = a.ArticleID
            LEFT JOIN Author au    ON a.AuthorID  = au.AuthorID
            WHERE {like_clauses}
            ORDER BY cs.ScoreValue DESC
            LIMIT 1
        """

        cur.execute(query, params)
        row = cur.fetchone()

        if row:
            score       = float(row['ScoreValue'])
            credibility = "High" if score >= 80 else "Medium" if score >= 55 else "Low"
            fact_status = row['FactStatus'] or "Unverified"
            trace_pct   = min(100, int(score + 5))
            return jsonify({
                "found":       True,
                "score":       round(score),
                "credibility": credibility,
                "source":      row['SourceName'],
                "domain":      row['Domain'],
                "country":     row['Country'],
                "author":      row['AuthorName'],
                "article":     row['Title'][:80] + ("…" if len(row['Title']) > 80 else ""),
                "publish_date":str(row['PublishDate']),
                "traceability":trace_pct,
                "fact_status": fact_status,
                "verified_by": row['VerifiedBy'] or "N/A"
            })
        else:
            # No article found → return generic low score for unknown source
            return jsonify({
                "found":       False,
                "score":       25,
                "credibility": "Low",
                "source":      "Unknown / Not in DB",
                "domain":      "—",
                "country":     "—",
                "author":      "Unknown",
                "article":     text[:80],
                "publish_date":"—",
                "traceability":18,
                "fact_status": "Unverified",
                "verified_by": "N/A"
            })
    except Error as e:
        return jsonify({"error": str(e)}), 500
    finally:
        if conn.is_connected():
            cur.close(); conn.close()


# ── Dashboard: stats for homepage cards ──
@app.route('/api/stats')
def stats():
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)

        cur.execute("SELECT COUNT(*) AS total FROM Article")
        total_articles = cur.fetchone()['total']

        cur.execute("SELECT COUNT(*) AS total FROM Source")
        total_sources = cur.fetchone()['total']

        cur.execute("SELECT COUNT(*) AS total FROM FactCheck WHERE Status='Verified'")
        verified = cur.fetchone()['total']

        cur.execute("SELECT COUNT(*) AS total FROM FactCheck WHERE Status='Fake'")
        fake = cur.fetchone()['total']

        cur.execute("SELECT AVG(ScoreValue) AS avg FROM CredibilityScore")
        avg_score = round(cur.fetchone()['avg'] or 0, 1)

        return jsonify({
            "total_articles": total_articles,
            "total_sources":  total_sources,
            "verified":       verified,
            "fake":           fake,
            "avg_score":      avg_score
        })
    except Error as e:
        return jsonify({"error": str(e)}), 500
    finally:
        if conn.is_connected():
            cur.close(); conn.close()


# ── All Articles ──
@app.route('/api/articles')
def articles():
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT a.ArticleID, a.Title, a.PublishDate,
                   s.Name AS Source,
                   COALESCE(cs.ScoreValue,50) AS Score,
                   COALESCE(fc.Status,'Unverified') AS FactStatus
            FROM Article a
            JOIN Source s ON a.SourceID = s.SourceID
            LEFT JOIN CredibilityScore cs ON cs.SourceID = s.SourceID
            LEFT JOIN FactCheck fc        ON fc.ArticleID = a.ArticleID
            ORDER BY a.PublishDate DESC
        """)
        rows = cur.fetchall()
        for r in rows:
            r['PublishDate'] = str(r['PublishDate'])
        return jsonify(rows)
    except Error as e:
        return jsonify({"error": str(e)}), 500
    finally:
        if conn.is_connected():
            cur.close(); conn.close()


# ── All Sources with credibility scores ──
@app.route('/api/sources')
def sources():
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT s.SourceID, s.Name, s.Domain, s.Country, s.EstablishedYear,
                   COALESCE(cs.ScoreValue,50) AS Score,
                   cs.LastUpdated
            FROM Source s
            LEFT JOIN CredibilityScore cs ON cs.SourceID = s.SourceID
            ORDER BY cs.ScoreValue DESC
        """)
        rows = cur.fetchall()
        for r in rows:
            r['LastUpdated'] = str(r['LastUpdated'])
        return jsonify(rows)
    except Error as e:
        return jsonify({"error": str(e)}), 500
    finally:
        if conn.is_connected():
            cur.close(); conn.close()


# ── Add Article  ── ACID TRANSACTION (Atomicity + Consistency + Isolation + Durability)
# All 4 inserts (Source, Author, Article, FactCheck) succeed together OR rollback entirely.
@app.route('/pi/add_article', methods=['POST'])
def add_article():
    d = request.json
    conn = None
    try:
        conn = get_conn()
        conn.autocommit = False          # ← Disable autocommit: manual transaction control
        cur  = conn.cursor()

        # ── BEGIN TRANSACTION (implicit when autocommit=False) ──
        # ATOMICITY: all steps below are one unit — all succeed or all fail

        # Step 1 — upsert Source with SHARED LOCK (FOR SHARE = shared/read lock)
        # Prevents another transaction from deleting this source mid-transaction
        cur.execute("SELECT SourceID FROM Source WHERE Name=%s FOR SHARE", (d['source'],))
        src = cur.fetchone()
        if src:
            source_id = src[0]
        else:
            cur.execute(
                "INSERT INTO Source (Name,Domain,Country) VALUES (%s,%s,%s)",
                (d['source'], d.get('domain',''), d.get('country',''))
            )
            source_id = cur.lastrowid

        # Step 2 — upsert Author with EXCLUSIVE LOCK (FOR UPDATE)
        # Prevents duplicate author inserts from concurrent requests
        cur.execute("SELECT AuthorID FROM Author WHERE Name=%s FOR UPDATE", (d['author'],))
        aut = cur.fetchone()
        if aut:
            author_id = aut[0]
        else:
            cur.execute(
                "INSERT INTO Author (Name,Affiliation) VALUES (%s,%s)",
                (d['author'], d.get('affiliation',''))
            )
            author_id = cur.lastrowid

        # Step 3 — Insert Article
        cur.execute(
            "INSERT INTO Article (Title,PublishDate,SourceID,AuthorID) VALUES (%s,%s,%s,%s)",
            (d['title'], d.get('publish_date', date.today()), source_id, author_id)
        )
        article_id = cur.lastrowid

        # Step 4 — Insert FactCheck (linked to article above)
        cur.execute(
            "INSERT INTO FactCheck (ArticleID,Status,VerifiedBy,VerificationDate) VALUES (%s,%s,%s,%s)",
            (article_id, d.get('status','Unverified'), d.get('verified_by','System'), date.today())
        )

        # ── COMMIT — DURABILITY: changes are permanently saved ──
        conn.commit()
        print(f"✅ TRANSACTION COMMITTED: Article #{article_id} added")
        return jsonify({"success": True, "article_id": article_id})

    except Error as e:
        # ── ROLLBACK — ATOMICITY: if anything fails, undo all steps ──
        if conn:
            conn.rollback()
            print(f"❌ TRANSACTION ROLLED BACK: {e}")
        return jsonify({"error": str(e), "rolled_back": True}), 500
    finally:
        if conn and conn.is_connected():
            cur.close(); conn.close()


# ── Update FactCheck Status ── TRANSACTION with EXCLUSIVE ROW LOCK
# Demonstrates: row-level locking so two users can't update same article simultaneously
@app.route('/api/update_factcheck', methods=['POST'])
def update_factcheck():
    d = request.json
    article_id = d.get('article_id')
    new_status = d.get('status')
    verified_by = d.get('verified_by', 'Admin')

    if not article_id or new_status not in ('Verified', 'Fake', 'Unverified'):
        return jsonify({"error": "Invalid input"}), 400

    conn = None
    try:
        conn = get_conn()
        conn.autocommit = False
        cur  = conn.cursor(dictionary=True)

        # EXCLUSIVE LOCK on this specific FactCheck row — row-level locking
        # No other transaction can read/write this row until we commit
        cur.execute(
            "SELECT CheckID FROM FactCheck WHERE ArticleID=%s FOR UPDATE",
            (article_id,)
        )
        row = cur.fetchone()
        if not row:
            conn.rollback()
            return jsonify({"error": "No fact-check record found for this article"}), 404

        # Update with lock held
        cur.execute(
            "UPDATE FactCheck SET Status=%s, VerifiedBy=%s, VerificationDate=%s WHERE ArticleID=%s",
            (new_status, verified_by, date.today(), article_id)
        )

        conn.commit()
        print(f"✅ FactCheck updated for Article #{article_id} → {new_status}")
        return jsonify({"success": True, "article_id": article_id, "new_status": new_status})

    except Error as e:
        if conn: conn.rollback()
        return jsonify({"error": str(e), "rolled_back": True}), 500
    finally:
        if conn and conn.is_connected():
            cur.close(); conn.close()


# ── Delete Article ── TRANSACTION demonstrating CASCADE + ROLLBACK
@app.route('/api/delete_article', methods=['POST'])
def delete_article():
    article_id = request.json.get('article_id')
    if not article_id:
        return jsonify({"error": "article_id required"}), 400

    conn = None
    try:
        conn = get_conn()
        conn.autocommit = False
        cur  = conn.cursor()

        # Lock the article row exclusively before deleting
        cur.execute("SELECT ArticleID FROM Article WHERE ArticleID=%s FOR UPDATE", (article_id,))
        if not cur.fetchone():
            conn.rollback()
            return jsonify({"error": "Article not found"}), 404

        # Delete child records first (referential integrity)
        cur.execute("DELETE FROM FactCheck WHERE ArticleID=%s", (article_id,))
        cur.execute("DELETE FROM Article  WHERE ArticleID=%s", (article_id,))

        conn.commit()
        print(f"✅ Article #{article_id} and its FactCheck deleted")
        return jsonify({"success": True})

    except Error as e:
        if conn: conn.rollback()
        return jsonify({"error": str(e), "rolled_back": True}), 500
    finally:
        if conn and conn.is_connected():
            cur.close(); conn.close()


# ── Transaction Log ── shows all recent fact-checks (for viva demo)
@app.route('/api/transaction_log')
def transaction_log():
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT fc.CheckID, a.Title, fc.Status,
                   fc.VerifiedBy, fc.VerificationDate
            FROM FactCheck fc
            JOIN Article a ON fc.ArticleID = a.ArticleID
            ORDER BY fc.VerificationDate DESC, fc.CheckID DESC
            LIMIT 20
        """)
        rows = cur.fetchall()
        for r in rows:
            r['VerificationDate'] = str(r['VerificationDate'])
        return jsonify(rows)
    except Error as e:
        return jsonify({"error": str(e)}), 500
    finally:
        if conn.is_connected():
            cur.close(); conn.close()


if __name__ == '__main__':
    init_db()
    app.run(debug=True)
