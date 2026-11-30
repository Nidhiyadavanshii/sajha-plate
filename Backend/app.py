import os
import random
import re
import sqlite3
import string
from datetime import datetime
from dotenv import load_dotenv
from flask import Flask, jsonify, request, session
from flask_cors import CORS
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "local-demo-secret")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
token_serializer = URLSafeTimedSerializer(app.secret_key)

CORS(
    app,
    resources={r"/api/*": {"origins": re.compile(r".*")}},
    supports_credentials=True,
    allow_headers=["Content-Type", "Authorization"],
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
)


IntegrityError = sqlite3.IntegrityError


class SQLiteCursor:
    def __init__(self, cursor, dictionary=False):
        self._cursor = cursor
        self.dictionary = dictionary

    def execute(self, query, params=None):
        query = query.replace("%s", "?")
        if params is None:
            return self._cursor.execute(query)
        sqlite_params = tuple(
            value.isoformat(sep=" ") if isinstance(value, datetime) else value
            for value in params
        )
        return self._cursor.execute(query, sqlite_params)

    def fetchone(self):
        row = self._cursor.fetchone()
        if row is None:
            return None
        if self.dictionary:
            return dict(zip([column[0] for column in self._cursor.description], row))
        return row

    def fetchall(self):
        rows = self._cursor.fetchall()
        if self.dictionary:
            columns = [column[0] for column in self._cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        return rows

    @property
    def lastrowid(self):
        return self._cursor.lastrowid

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def close(self):
        self._cursor.close()


class SQLiteConnection:
    def __init__(self, path):
        self._connection = sqlite3.connect(path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row

    def cursor(self, dictionary=False):
        return SQLiteCursor(self._connection.cursor(), dictionary=dictionary)

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()

    def is_connected(self):
        return True


def get_db_connection():
    db_path = os.getenv(
        "DATABASE_PATH",
        os.path.join(os.path.dirname(__file__), "sajha_plate.db"),
    )
    db_directory = os.path.dirname(db_path)
    if db_directory:
        os.makedirs(db_directory, exist_ok=True)
    return SQLiteConnection(db_path)


def get_table_columns(cursor, table):
    cursor.execute(f"PRAGMA table_info({table})")
    return {
        row["name"] if isinstance(row, dict) else row[1]
        for row in cursor.fetchall()
    }


def ensure_sqlite_schema():
    connection = get_db_connection()
    cursor = connection.cursor()

    def ensure_column(table, column, type_definition):
        if column not in get_table_columns(cursor, table):
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {type_definition}")

    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL DEFAULT 'donor',
                name TEXT NOT NULL DEFAULT '',
                organization TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                phone TEXT NOT NULL DEFAULT '',
                area TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                status_note TEXT,
                lat REAL,
                lng REAL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS food_offers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                donor_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                quantity REAL NOT NULL,
                unit TEXT NOT NULL,
                servings INTEGER DEFAULT 10,
                ready_at TEXT,
                pickup_deadline TEXT,
                area TEXT NOT NULL,
                address TEXT NOT NULL DEFAULT '',
                storage_notes TEXT,
                allergens TEXT,
                photo_data TEXT,
                lat REAL,
                lng REAL,
                status TEXT NOT NULL DEFAULT 'available',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS food_needs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ngo_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                min_quantity REAL NOT NULL,
                max_quantity REAL NOT NULL,
                unit TEXT NOT NULL,
                needed_by TEXT,
                area TEXT NOT NULL,
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pickup_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                offer_id INTEGER NOT NULL,
                ngo_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                message TEXT,
                pickup_code TEXT,
                actual_qty REAL,
                actual_unit TEXT,
                handover_notes TEXT,
                ngo_greeting TEXT,
                proof_photo_data TEXT,
                record_code TEXT,
                completed_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS donation_records (
                id TEXT PRIMARY KEY,
                request_id INTEGER NOT NULL UNIQUE,
                offer_id INTEGER NOT NULL,
                donor_id INTEGER NOT NULL,
                ngo_id INTEGER NOT NULL,
                quantity REAL NOT NULL,
                unit TEXT NOT NULL,
                servings INTEGER DEFAULT 0,
                ngo_greeting TEXT,
                proof_photo_data TEXT,
                completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        column_definitions = {
            "users": {
                "role": "TEXT NOT NULL DEFAULT 'donor'",
                "name": "TEXT NOT NULL DEFAULT ''",
                "organization": "TEXT NOT NULL DEFAULT ''",
                "email": "TEXT NOT NULL DEFAULT ''",
                "phone": "TEXT NOT NULL DEFAULT ''",
                "area": "TEXT NOT NULL DEFAULT ''",
                "password_hash": "TEXT NOT NULL DEFAULT ''",
                "status": "TEXT NOT NULL DEFAULT 'pending'",
                "status_note": "TEXT",
                "lat": "REAL",
                "lng": "REAL",
                "created_at": "TEXT NOT NULL DEFAULT '1970-01-01 00:00:00'",
            },
            "food_offers": {
                "donor_id": "INTEGER NOT NULL DEFAULT 0",
                "title": "TEXT NOT NULL DEFAULT ''",
                "category": "TEXT NOT NULL DEFAULT ''",
                "quantity": "REAL NOT NULL DEFAULT 0",
                "unit": "TEXT NOT NULL DEFAULT ''",
                "servings": "INTEGER DEFAULT 10",
                "ready_at": "TEXT",
                "pickup_deadline": "TEXT",
                "area": "TEXT NOT NULL DEFAULT ''",
                "address": "TEXT NOT NULL DEFAULT ''",
                "storage_notes": "TEXT",
                "allergens": "TEXT",
                "photo_data": "TEXT",
                "lat": "REAL",
                "lng": "REAL",
                "status": "TEXT NOT NULL DEFAULT 'available'",
                "created_at": "TEXT NOT NULL DEFAULT '1970-01-01 00:00:00'",
            },
            "food_needs": {
                "ngo_id": "INTEGER NOT NULL DEFAULT 0",
                "category": "TEXT NOT NULL DEFAULT ''",
                "min_quantity": "REAL NOT NULL DEFAULT 0",
                "max_quantity": "REAL NOT NULL DEFAULT 0",
                "unit": "TEXT NOT NULL DEFAULT ''",
                "needed_by": "TEXT",
                "area": "TEXT NOT NULL DEFAULT ''",
                "notes": "TEXT",
                "status": "TEXT NOT NULL DEFAULT 'open'",
                "created_at": "TEXT NOT NULL DEFAULT '1970-01-01 00:00:00'",
            },
            "pickup_requests": {
                "offer_id": "INTEGER NOT NULL DEFAULT 0",
                "ngo_id": "INTEGER NOT NULL DEFAULT 0",
                "status": "TEXT NOT NULL DEFAULT 'pending'",
                "message": "TEXT",
                "pickup_code": "TEXT",
                "actual_qty": "REAL",
                "actual_unit": "TEXT",
                "handover_notes": "TEXT",
                "ngo_greeting": "TEXT",
                "proof_photo_data": "TEXT",
                "record_code": "TEXT",
                "completed_at": "TEXT",
                "created_at": "TEXT NOT NULL DEFAULT '1970-01-01 00:00:00'",
            },
            "donation_records": {
                "request_id": "INTEGER NOT NULL DEFAULT 0",
                "offer_id": "INTEGER NOT NULL DEFAULT 0",
                "donor_id": "INTEGER NOT NULL DEFAULT 0",
                "ngo_id": "INTEGER NOT NULL DEFAULT 0",
                "quantity": "REAL NOT NULL DEFAULT 0",
                "unit": "TEXT NOT NULL DEFAULT ''",
                "servings": "INTEGER DEFAULT 0",
                "ngo_greeting": "TEXT",
                "proof_photo_data": "TEXT",
                "completed_at": "TEXT NOT NULL DEFAULT '1970-01-01 00:00:00'",
            },
        }
        for table, columns in column_definitions.items():
            for column, definition in columns.items():
                ensure_column(table, column, definition)

        user_columns = get_table_columns(cursor, "users")
        if "id" not in user_columns:
            cursor.execute("ALTER TABLE users RENAME TO users_without_id")
            cursor.execute("""
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL DEFAULT 'donor',
                    name TEXT NOT NULL DEFAULT '',
                    organization TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    phone TEXT NOT NULL DEFAULT '',
                    area TEXT NOT NULL DEFAULT '',
                    password_hash TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    status_note TEXT,
                    lat REAL,
                    lng REAL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            legacy_columns = get_table_columns(cursor, "users_without_id")
            fallback_values = {
                "role": "'donor'",
                "name": "''",
                "organization": "''",
                "email": "'legacy-' || rowid || '@invalid.local'",
                "phone": "''",
                "area": "''",
                "password_hash": "''",
                "status": "'pending'",
                "status_note": "NULL",
                "lat": "NULL",
                "lng": "NULL",
                "created_at": "'1970-01-01 00:00:00'",
            }
            expressions = ["rowid"]
            for column, fallback in fallback_values.items():
                if column in legacy_columns:
                    if column == "email":
                        expressions.append(
                            f"COALESCE(NULLIF({column}, ''), {fallback})"
                        )
                    else:
                        expressions.append(f"COALESCE({column}, {fallback})")
                else:
                    expressions.append(fallback)
            cursor.execute(
                "INSERT INTO users "
                "(id, role, name, organization, email, phone, area, password_hash, "
                "status, status_note, lat, lng, created_at) "
                "SELECT " + ", ".join(expressions) + " FROM users_without_id"
            )
            cursor.execute("DROP TABLE users_without_id")

        offer_columns = get_table_columns(cursor, "food_offers")
        if "exact_address" in offer_columns:
            cursor.execute(
                "UPDATE food_offers SET address = exact_address "
                "WHERE address = '' AND exact_address IS NOT NULL"
            )
        if "storage" in offer_columns:
            cursor.execute(
                "UPDATE food_offers SET storage_notes = storage "
                "WHERE storage_notes IS NULL AND storage IS NOT NULL"
            )
        if "photo_path" in offer_columns:
            cursor.execute(
                "UPDATE food_offers SET photo_data = photo_path "
                "WHERE photo_data IS NULL AND photo_path IS NOT NULL"
            )

        request_columns = get_table_columns(cursor, "pickup_requests")
        if "actual_quantity" in request_columns:
            cursor.execute(
                "UPDATE pickup_requests SET actual_qty = actual_quantity "
                "WHERE actual_qty IS NULL AND actual_quantity IS NOT NULL"
            )
        if "proof_photo_path" in request_columns:
            cursor.execute(
                "UPDATE pickup_requests SET proof_photo_data = proof_photo_path "
                "WHERE proof_photo_data IS NULL AND proof_photo_path IS NOT NULL"
            )

        cursor.execute(
            "SELECT id FROM users WHERE email = ? COLLATE NOCASE LIMIT 1",
            ("admin@sajhaplate.org",),
        )
        if not cursor.fetchone():
            admin_password_hash = generate_password_hash(
                os.environ.get("ADMIN_INITIAL_PASSWORD") or "admin12345"
            )
            cursor.execute(
                """INSERT INTO users
                   (role, name, organization, email, phone, area, password_hash, status, status_note)
                   VALUES ('admin', 'Sajha Admin', 'Sajha Plate Admin',
                           ?, '9000000000', 'Gomti Nagar', ?, 'verified',
                           'System administrator')""",
                ("admin@sajhaplate.org", admin_password_hash),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def ensure_schema_and_admin():
    ensure_sqlite_schema()


def to_ms(val):
    if val is None:
        return 0
    if hasattr(val, "timestamp"):
        return int(val.timestamp() * 1000)
    if isinstance(val, str):
        try:
            parsed = datetime.fromisoformat(val.replace("Z", "+00:00"))
            return int(parsed.timestamp() * 1000)
        except Exception:
            return 0
    return 0


def ms_to_dt(ms_val, fallback_hours=0):
    try:
        if ms_val:
            return datetime.fromtimestamp(float(ms_val) / 1000.0)
    except Exception:
        pass
    return datetime.fromtimestamp(datetime.now().timestamp() + fallback_hours * 3600)


def gen_code(length=6):
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=length))


def gen_record_id():
    year = datetime.now().year
    return f"SP-{year}-{gen_code(6)}"


def serialize_user(row):
    return {
        "id": str(row["id"]),
        "role": row["role"],
        "name": row["name"],
        "organization": row["organization"],
        "email": row["email"],
        "phone": row["phone"],
        "area": row["area"],
        "status": row["status"],
        "statusNote": row.get("status_note") or "",
        "lat": float(row["lat"]) if row.get("lat") is not None else None,
        "lng": float(row["lng"]) if row.get("lng") is not None else None,
        "createdAt": to_ms(row.get("created_at")),
        "offersCount": int(row.get("offers_count") or 0),
        "requestsCount": int(row.get("requests_count") or 0),
        "donationsCount": int(row.get("donations_count") or 0),
    }


def serialize_offer(row, include_exact_address=False):
    ready_col = row.get("ready_at") or row.get("ready_time") or row.get("created_at")
    deadline_col = row.get("pickup_deadline") or row.get("expires_at") or row.get("deadline")
    storage_val = row.get("storage_instructions") or row.get("storage") or row.get("storage_notes") or ""
    photo_val = row.get("photo_data") or row.get("photo_url") or row.get("photo") or ""
    return {
        "id": str(row["id"]),
        "donorId": str(row["donor_id"]),
        "donorName": row.get("donor_name") or "",
        "donorOrg": row.get("donor_org") or "",
        "donorPhone": row.get("donor_phone") or "",
        "title": row.get("title") or "Surplus Food",
        "category": row.get("category") or "Cooked meal",
        "quantity": float(row.get("quantity") or 0),
        "unit": row.get("unit") or "kg",
        "servings": int(row.get("servings") or 10),
        "readyAt": to_ms(ready_col) or int(datetime.now().timestamp() * 1000),
        "pickupDeadline": to_ms(deadline_col) or int((datetime.now().timestamp() + 6 * 3600) * 1000),
        "area": row.get("area") or "Gomti Nagar",
        "address": (row.get("address") or row.get("pickup_address") or "") if include_exact_address else "",
        "storage": storage_val,
        "allergens": row.get("allergens") or "None declared",
        "photo": photo_val,
        "status": row.get("status") or "available",
        "createdAt": to_ms(row.get("created_at")) or int(datetime.now().timestamp() * 1000),
        "lat": float(row["lat"]) if row.get("lat") is not None else None,
        "lng": float(row["lng"]) if row.get("lng") is not None else None,
    }


def serialize_request(row):
    photo_val = row.get("proof_photo_data") or row.get("proof_photo") or ""
    rec_id = row.get("record_code") or row.get("dr_id") or ""
    return {
        "id": str(row["id"]),
        "offerId": str(row["offer_id"]),
        "offerTitle": row.get("offer_title") or "Food Offer",
        "ngoId": str(row["ngo_id"]),
        "ngoName": row.get("ngo_name") or "",
        "ngoOrg": row.get("ngo_org") or "",
        "ngoPhone": row.get("ngo_phone") or "",
        "donorId": str(row.get("offer_donor_id") or row.get("donor_id") or ""),
        "donorOrg": row.get("donor_org") or "",
        "donorName": row.get("donor_name") or "",
        "status": row.get("status") or "pending",
        "message": row.get("message") or "",
        "pickupCode": row.get("pickup_code") or "",
        "actualQty": float(row["actual_qty"]) if row.get("actual_qty") is not None else (
            float(row["actual_quantity"]) if row.get("actual_quantity") is not None else 0
        ),
        "actualUnit": row.get("actual_unit") or row.get("offer_unit") or "kg",
        "handoverNotes": row.get("handover_notes") or "",
        "ngoGreeting": row.get("ngo_greeting") or "",
        "proofPhoto": photo_val,
        "createdAt": to_ms(row.get("created_at")) or int(datetime.now().timestamp() * 1000),
        "updatedAt": to_ms(row.get("updated_at") or row.get("created_at")),
        "completedAt": to_ms(row.get("completed_at")),
        "recordId": rec_id,
    }


def get_logged_in_user(cursor):
    user_id = session.get("user_id")
    if not user_id:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            raw_token = auth_header.split(" ", 1)[1].strip()
            try:
                payload = token_serializer.loads(raw_token, max_age=86400 * 7)
                user_id = payload.get("user_id")
            except (BadSignature, SignatureExpired):
                user_id = None

    if not user_id:
        return None

    cursor.execute(
        """
        SELECT id, role, name, organization, email, phone, area, status, status_note, lat, lng, created_at
        FROM users
        WHERE id = %s
        """,
        (user_id,),
    )
    return cursor.fetchone()


@app.get("/api/health")
def health():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        return jsonify({
            "ok": True,
            "message": "Connected to SQLite successfully",
            "database": "SQLite",
        })
    except Exception as error:
        return jsonify({"ok": False, "message": "Database connection failed", "error": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/register")
def register():
    data = request.get_json(silent=True) or {}
    role = str(data.get("role", "")).strip().lower()
    name = str(data.get("name", data.get("full_name", ""))).strip()
    organization = str(data.get("organization", data.get("organization_name", ""))).strip()
    email = str(data.get("email", "")).strip().lower()
    phone = str(data.get("phone", "")).strip()
    area = str(data.get("area", data.get("city", ""))).strip()
    password = str(data.get("password", ""))
    lat = data.get("lat")
    lng = data.get("lng")

    if role not in ("donor", "ngo"):
        return jsonify({"ok": False, "message": "Role must be either donor or ngo."}), 400
    if not all([name, organization, email, phone, area, password]):
        return jsonify({"ok": False, "message": "All fields are required."}), 400
    if len(password) < 8:
        return jsonify({"ok": False, "message": "Password must be at least 8 characters long."}), 400

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        password_hash = generate_password_hash(password)
        cursor.execute(
            """
            INSERT INTO users
                (role, name, organization, email, phone, area, password_hash, status, lat, lng)
            VALUES
                (%s, %s, %s, %s, %s, %s, %s, 'pending', %s, %s)
            """,
            (role, name, organization, email, phone, area, password_hash, lat, lng),
        )
        connection.commit()
        return jsonify({
            "ok": True,
            "message": "Registration submitted successfully. Pending admin verification.",
            "status": "pending",
        }), 201
    except IntegrityError:
        return jsonify({"ok": False, "message": "An account with this email already exists."}), 409
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not email or not password:
        return jsonify({"ok": False, "message": "Email and password are required."}), 400

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT id, role, name, organization, email, phone, area,
                   password_hash, status, status_note, lat, lng, created_at
            FROM users
            WHERE email = %s
            """,
            (email,),
        )
        user = cursor.fetchone()

        if not user or not check_password_hash(user["password_hash"], password):
            return jsonify({"ok": False, "message": "Invalid email or password."}), 401

        if user["status"] == "rejected":
            reason = f" Reason: {user['status_note']}" if user.get("status_note") else ""
            return jsonify({"ok": False, "message": f"Your account verification request was rejected.{reason}"}), 403

        session.clear()
        session["user_id"] = user["id"]
        token = token_serializer.dumps({"user_id": user["id"]})

        return jsonify({
            "ok": True,
            "message": "Login successful.",
            "token": token,
            "user": serialize_user(user),
        })
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.get("/api/me")
def current_user():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        user = get_logged_in_user(cursor)
        if not user:
            session.clear()
            return jsonify({"ok": False, "message": "Not authenticated."}), 401
        return jsonify({"ok": True, "user": serialize_user(user)})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify({"ok": True, "message": "Logged out successfully."})


@app.get("/api/offers")
def list_offers():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)

        approved_offer_ids = set()
        if me and me["role"] == "ngo":
            cursor.execute(
                """
                SELECT offer_id FROM pickup_requests
                WHERE ngo_id = %s AND status IN ('approved', 'handover', 'completed')
                """,
                (me["id"],),
            )
            approved_offer_ids = {row["offer_id"] for row in cursor.fetchall()}

        cursor.execute(
            """
            SELECT fo.*, u.name AS donor_name, u.organization AS donor_org, u.phone AS donor_phone
            FROM food_offers fo
            JOIN users u ON u.id = fo.donor_id
            ORDER BY fo.id DESC
            """
        )
        rows = cursor.fetchall()
        result = []
        for r in rows:
            can_see_addr = bool(
                me and (
                    me["role"] == "admin"
                    or int(r["donor_id"]) == int(me["id"])
                    or r["id"] in approved_offer_ids
                )
            )
            result.append(serialize_offer(r, include_exact_address=can_see_addr))

        return jsonify({"ok": True, "offers": result})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/offers")
def create_offer_api():
    data = request.get_json(silent=True) or {}
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "donor":
            return jsonify({"ok": False, "message": "Only donors can post surplus food offers."}), 403
        if me["status"] != "verified":
            return jsonify({"ok": False, "message": "Your account must be verified by an admin before posting offers."}), 403

        title = str(data.get("title", "")).strip()
        category = str(data.get("category", "Cooked meal")).strip()
        quantity = float(data.get("quantity") or 0)
        unit = str(data.get("unit", "kg")).strip()
        servings = int(data.get("servings") or 10)
        ready_dt = ms_to_dt(data.get("readyAt"), 0)
        deadline_dt = ms_to_dt(data.get("pickupDeadline"), 6)
        area = str(data.get("area") or me["area"] or "Gomti Nagar").strip()
        address = str(data.get("address", "")).strip()
        storage = str(data.get("storage", "")).strip()
        allergens = str(data.get("allergens", "None declared")).strip()
        photo = data.get("photo") or None
        lat = data.get("lat")
        lng = data.get("lng")

        if not title or not address or quantity <= 0:
            return jsonify({"ok": False, "message": "Food title, exact pickup address, and a positive quantity are required."}), 400

        fo_cols = get_table_columns(cursor, "food_offers")
        insert_map = {
            "donor_id": me["id"],
            "title": title,
            "category": category,
            "quantity": quantity,
            "unit": unit,
            "area": area,
            "status": "available",
        }
        if "servings" in fo_cols:
            insert_map["servings"] = servings
        if "ready_at" in fo_cols:
            insert_map["ready_at"] = ready_dt
        elif "ready_time" in fo_cols:
            insert_map["ready_time"] = ready_dt
        if "pickup_deadline" in fo_cols:
            insert_map["pickup_deadline"] = deadline_dt
        elif "expires_at" in fo_cols:
            insert_map["expires_at"] = deadline_dt
        if "address" in fo_cols:
            insert_map["address"] = address
        if "pickup_address" in fo_cols:
            insert_map["pickup_address"] = address
        if "exact_address" in fo_cols:
            insert_map["exact_address"] = address
        if "storage_instructions" in fo_cols:
            insert_map["storage_instructions"] = storage
        elif "storage" in fo_cols:
            insert_map["storage"] = storage
        elif "storage_notes" in fo_cols:
            insert_map["storage_notes"] = storage
        if "allergens" in fo_cols:
            insert_map["allergens"] = allergens
        if "photo_data" in fo_cols:
            insert_map["photo_data"] = photo
        if "lat" in fo_cols:
            insert_map["lat"] = lat
        if "lng" in fo_cols:
            insert_map["lng"] = lng

        col_names = ", ".join(insert_map.keys())
        placeholders = ", ".join(["%s"] * len(insert_map))
        cursor.execute(
            f"INSERT INTO food_offers ({col_names}) VALUES ({placeholders})",
            tuple(insert_map.values()),
        )
        connection.commit()
        return jsonify({"ok": True, "message": "Surplus food offer published successfully."}), 201
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.put("/api/offers/<int:offer_id>")
def update_offer_api(offer_id):
    data = request.get_json(silent=True) or {}
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "donor":
            return jsonify({"ok": False, "message": "Unauthorized."}), 403

        fo_cols = get_table_columns(cursor, "food_offers")
        updates = {
            "title": str(data.get("title", "")).strip(),
            "category": str(data.get("category", "Cooked meal")).strip(),
            "quantity": float(data.get("quantity") or 1),
            "unit": str(data.get("unit", "kg")).strip(),
            "area": str(data.get("area", me["area"])).strip(),
        }
        if "servings" in fo_cols:
            updates["servings"] = int(data.get("servings") or 10)
        if "ready_at" in fo_cols and data.get("readyAt"):
            updates["ready_at"] = ms_to_dt(data.get("readyAt"))
        if "pickup_deadline" in fo_cols and data.get("pickupDeadline"):
            updates["pickup_deadline"] = ms_to_dt(data.get("pickupDeadline"))
        if "address" in fo_cols:
            updates["address"] = str(data.get("address", "")).strip()
        if "pickup_address" in fo_cols:
            updates["pickup_address"] = str(data.get("address", "")).strip()
        if "exact_address" in fo_cols:
            updates["exact_address"] = str(data.get("address", "")).strip()
        if "storage_instructions" in fo_cols:
            updates["storage_instructions"] = str(data.get("storage", "")).strip()
        elif "storage" in fo_cols:
            updates["storage"] = str(data.get("storage", "")).strip()
        elif "storage_notes" in fo_cols:
            updates["storage_notes"] = str(data.get("storage", "")).strip()
        if "allergens" in fo_cols:
            updates["allergens"] = str(data.get("allergens", "None declared")).strip()
        if "photo_data" in fo_cols and data.get("photo") is not None:
            updates["photo_data"] = data.get("photo")
        if "lat" in fo_cols:
            updates["lat"] = data.get("lat")
        if "lng" in fo_cols:
            updates["lng"] = data.get("lng")

        set_clause = ", ".join([f"{k} = %s" for k in updates.keys()])
        cursor.execute(
            f"UPDATE food_offers SET {set_clause} WHERE id = %s AND donor_id = %s",
            (*updates.values(), offer_id, me["id"]),
        )
        connection.commit()
        return jsonify({"ok": True, "message": "Food offer updated successfully."})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.patch("/api/offers/<int:offer_id>/cancel")
def cancel_offer_api(offer_id):
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me:
            return jsonify({"ok": False, "message": "Unauthorized."}), 401

        if me["role"] == "admin":
            cursor.execute("UPDATE food_offers SET status = 'closed' WHERE id = %s", (offer_id,))
        else:
            cursor.execute(
                "UPDATE food_offers SET status = 'cancelled' WHERE id = %s AND donor_id = %s",
                (offer_id, me["id"]),
            )
        connection.commit()
        return jsonify({"ok": True, "message": "Food offer cancelled."})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.get("/api/needs")
def list_needs():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT fn.*, u.name AS ngo_name, u.organization AS ngo_org
            FROM food_needs fn
            JOIN users u ON u.id = fn.ngo_id
            ORDER BY fn.id DESC
            """
        )
        rows = cursor.fetchall()
        needs = []
        for r in rows:
            needs.append({
                "id": str(r["id"]),
                "ngoId": str(r["ngo_id"]),
                "ngoName": r.get("ngo_name") or "",
                "ngoOrg": r.get("ngo_org") or "",
                "category": r.get("category") or "Cooked meal",
                "minQty": float(r.get("min_quantity") or 1),
                "maxQty": float(r.get("max_quantity") or 10),
                "unit": r.get("unit") or "kg",
                "neededBy": to_ms(r.get("needed_by")),
                "area": r.get("area") or "Gomti Nagar",
                "notes": r.get("notes") or "",
                "status": r.get("status") or "open",
                "createdAt": to_ms(r.get("created_at")),
            })
        return jsonify({"ok": True, "needs": needs})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/needs")
def create_need_api():
    data = request.get_json(silent=True) or {}
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "ngo":
            return jsonify({"ok": False, "message": "Only NGOs can post food needs."}), 403
        if me["status"] != "verified":
            return jsonify({"ok": False, "message": "Your NGO account must be verified before posting food needs."}), 403

        cursor.execute(
            """
            INSERT INTO food_needs (ngo_id, category, min_quantity, max_quantity, unit, needed_by, area, notes, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'open')
            """,
            (
                me["id"],
                str(data.get("category", "Cooked meal")).strip(),
                float(data.get("minQty") or 1),
                float(data.get("maxQty") or 10),
                str(data.get("unit", "kg")).strip(),
                ms_to_dt(data.get("neededBy"), 24),
                str(data.get("area") or me["area"] or "Gomti Nagar").strip(),
                str(data.get("notes", "")).strip(),
            ),
        )
        connection.commit()
        return jsonify({"ok": True, "message": "Food need published successfully."}), 201
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.get("/api/requests")
def list_requests_api():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me:
            return jsonify({"ok": False, "message": "Authentication required."}), 401

        where_sql = ""
        params = ()
        if me["role"] == "donor":
            where_sql = "WHERE fo.donor_id = %s"
            params = (me["id"],)
        elif me["role"] == "ngo":
            where_sql = "WHERE pr.ngo_id = %s"
            params = (me["id"],)

        cursor.execute(
            f"""
            SELECT pr.*,
                   ngo.name AS ngo_name, ngo.organization AS ngo_org, ngo.phone AS ngo_phone,
                   fo.title AS offer_title, fo.unit AS offer_unit, fo.donor_id AS offer_donor_id,
                   donor.name AS donor_name, donor.organization AS donor_org,
                   dr.id AS dr_id
            FROM pickup_requests pr
            JOIN users ngo ON ngo.id = pr.ngo_id
            JOIN food_offers fo ON fo.id = pr.offer_id
            JOIN users donor ON donor.id = fo.donor_id
            LEFT JOIN donation_records dr ON dr.request_id = pr.id
            {where_sql}
            ORDER BY pr.id DESC
            """,
            params,
        )
        rows = cursor.fetchall()
        return jsonify({"ok": True, "requests": [serialize_request(r) for r in rows]})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.post("/api/requests")
def create_request_api():
    data = request.get_json(silent=True) or {}
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "ngo":
            return jsonify({"ok": False, "message": "Only NGOs can submit pickup requests."}), 403
        if me["status"] != "verified":
            return jsonify({"ok": False, "message": "Your NGO account must be verified before requesting food."}), 403

        offer_id = int(data.get("offerId") or 0)
        message = str(data.get("message", "")).strip()

        cursor.execute("SELECT id, donor_id, status FROM food_offers WHERE id = %s", (offer_id,))
        offer = cursor.fetchone()
        if not offer or offer["status"] not in ("available", "matched"):
            return jsonify({"ok": False, "message": "This food offer is no longer available."}), 400

        cursor.execute(
            """
            SELECT id FROM pickup_requests
            WHERE offer_id = %s AND ngo_id = %s AND status IN ('pending', 'approved', 'handover')
            """,
            (offer_id, me["id"]),
        )
        if cursor.fetchone():
            return jsonify({"ok": False, "message": "You already have an active pickup request for this offer."}), 409

        pr_cols = get_table_columns(cursor, "pickup_requests")
        insert_map = {
            "offer_id": offer_id,
            "ngo_id": me["id"],
            "status": "pending",
        }
        if "donor_id" in pr_cols:
            insert_map["donor_id"] = offer["donor_id"]
        if "message" in pr_cols:
            insert_map["message"] = message

        col_names = ", ".join(insert_map.keys())
        placeholders = ", ".join(["%s"] * len(insert_map))
        cursor.execute(
            f"INSERT INTO pickup_requests ({col_names}) VALUES ({placeholders})",
            tuple(insert_map.values()),
        )
        connection.commit()
        return jsonify({"ok": True, "message": "Pickup request sent to the donor."}), 201
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.patch("/api/requests/<int:req_id>/approve")
def approve_request_api(req_id):
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "donor":
            return jsonify({"ok": False, "message": "Only the donor can approve pickup requests."}), 403

        cursor.execute(
            """
            SELECT pr.id, pr.offer_id, fo.donor_id
            FROM pickup_requests pr
            JOIN food_offers fo ON fo.id = pr.offer_id
            WHERE pr.id = %s
            """,
            (req_id,),
        )
        row = cursor.fetchone()
        if not row or int(row["donor_id"]) != int(me["id"]):
            return jsonify({"ok": False, "message": "Pickup request not found."}), 404

        code = gen_code(6)
        cursor.execute(
            "UPDATE pickup_requests SET status = 'approved', pickup_code = %s WHERE id = %s",
            (code, req_id),
        )
        cursor.execute("UPDATE food_offers SET status = 'matched' WHERE id = %s", (row["offer_id"],))
        connection.commit()
        return jsonify({"ok": True, "pickupCode": code, "message": "Pickup request approved."})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.patch("/api/requests/<int:req_id>/decline")
def decline_request_api(req_id):
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "donor":
            return jsonify({"ok": False, "message": "Unauthorized."}), 403

        cursor.execute(
            """
            UPDATE pickup_requests
            SET status = 'declined'
            WHERE id = %s
              AND offer_id IN (
                  SELECT id FROM food_offers WHERE donor_id = %s
              )
            """,
            (req_id, me["id"]),
        )
        if cursor.rowcount == 0:
            return jsonify({"ok": False, "message": "Pickup request not found."}), 404
        connection.commit()
        return jsonify({"ok": True, "message": "Pickup request declined."})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.patch("/api/requests/<int:req_id>/cancel")
def cancel_request_api(req_id):
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "ngo":
            return jsonify({"ok": False, "message": "Unauthorized."}), 403

        cursor.execute("SELECT offer_id, status FROM pickup_requests WHERE id = %s AND ngo_id = %s", (req_id, me["id"]))
        row = cursor.fetchone()
        if not row:
            return jsonify({"ok": False, "message": "Pickup request not found."}), 404

        cursor.execute("UPDATE pickup_requests SET status = 'cancelled' WHERE id = %s", (req_id,))
        if row["status"] == "approved":
            cursor.execute("UPDATE food_offers SET status = 'available' WHERE id = %s", (row["offer_id"],))
        connection.commit()
        return jsonify({"ok": True, "message": "Pickup request cancelled."})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.patch("/api/requests/<int:req_id>/handover")
def submit_handover_api(req_id):
    data = request.get_json(silent=True) or {}
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "ngo":
            return jsonify({"ok": False, "message": "Only the receiving NGO can submit handover details."}), 403

        cursor.execute("SELECT * FROM pickup_requests WHERE id = %s AND ngo_id = %s", (req_id, me["id"]))
        req_row = cursor.fetchone()
        if not req_row:
            return jsonify({"ok": False, "message": "Pickup request not found."}), 404

        entered_code = str(data.get("code", "")).strip().upper()
        expected_code = str(req_row.get("pickup_code") or "").strip().upper()
        if expected_code and entered_code != expected_code:
            return jsonify({"ok": False, "message": "Pickup code does not match. Please verify the code shared by the donor."}), 400

        qty = float(data.get("qty") or 0)
        if qty <= 0:
            return jsonify({"ok": False, "message": "Actual collected quantity must be greater than zero."}), 400

        unit = str(data.get("unit", "kg")).strip()
        notes = str(data.get("notes", "")).strip()
        greeting = str(data.get("greeting", "")).strip()
        photo = data.get("photo") or None

        pr_cols = get_table_columns(cursor, "pickup_requests")
        updates = {
            "status": "handover",
            "actual_qty": qty,
            "actual_unit": unit,
            "handover_notes": notes,
            "ngo_greeting": greeting,
            "proof_photo_data": photo,
        }
        if "actual_quantity" in pr_cols:
            updates["actual_quantity"] = qty

        set_sql = ", ".join([f"{k} = %s" for k in updates.keys()])
        cursor.execute(f"UPDATE pickup_requests SET {set_sql} WHERE id = %s", (*updates.values(), req_id))
        connection.commit()
        return jsonify({"ok": True, "message": "Handover details, photo, and appreciation note submitted."})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.patch("/api/requests/<int:req_id>/complete")
def complete_request_api(req_id):
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "donor":
            return jsonify({"ok": False, "message": "Only the donor can confirm handover completion."}), 403

        cursor.execute(
            """
            SELECT pr.*, fo.donor_id, fo.quantity AS offer_qty, fo.unit AS offer_unit, fo.servings AS offer_servings
            FROM pickup_requests pr
            JOIN food_offers fo ON fo.id = pr.offer_id
            WHERE pr.id = %s
            """,
            (req_id,),
        )
        row = cursor.fetchone()
        if not row or int(row["donor_id"]) != int(me["id"]):
            return jsonify({"ok": False, "message": "Pickup request not found."}), 404

        rec_id = gen_record_id()
        now_dt = datetime.now()
        final_qty = float(row.get("actual_qty") or row.get("offer_qty") or 1)
        final_unit = row.get("actual_unit") or row.get("offer_unit") or "kg"
        servings = int(row.get("offer_servings") or 10)

        cursor.execute(
            """
            UPDATE pickup_requests
            SET status = 'completed', record_code = %s, completed_at = %s
            WHERE id = %s
            """,
            (rec_id, now_dt, req_id),
        )
        cursor.execute("UPDATE food_offers SET status = 'closed' WHERE id = %s", (row["offer_id"],))

        cursor.execute(
            """
            INSERT INTO donation_records
                (id, request_id, offer_id, donor_id, ngo_id, quantity, unit, servings, ngo_greeting, proof_photo_data)
            VALUES
                (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                rec_id,
                req_id,
                row["offer_id"],
                me["id"],
                row["ngo_id"],
                final_qty,
                final_unit,
                servings,
                row.get("ngo_greeting") or "",
                row.get("proof_photo_data"),
            ),
        )
        connection.commit()
        return jsonify({
            "ok": True,
            "recordId": rec_id,
            "message": "Donation completed and appreciation certificate generated.",
        })
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.get("/api/records")
def list_records_api():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT dr.*,
                   fo.title, fo.category, fo.servings AS offer_servings,
                   donor.name AS donor_name, donor.organization AS donor_org,
                   ngo.name AS ngo_name, ngo.organization AS ngo_org
            FROM donation_records dr
            JOIN food_offers fo ON fo.id = dr.offer_id
            JOIN users donor ON donor.id = dr.donor_id
            JOIN users ngo ON ngo.id = dr.ngo_id
            ORDER BY dr.completed_at DESC
            """
        )
        rows = cursor.fetchall()
        records = []
        for r in rows:
            records.append({
                "id": str(r["id"]),
                "offerId": str(r["offer_id"]),
                "donorId": str(r["donor_id"]),
                "donorOrg": r.get("donor_org") or "",
                "donorName": r.get("donor_name") or "",
                "ngoId": str(r["ngo_id"]),
                "ngoOrg": r.get("ngo_org") or "",
                "ngoName": r.get("ngo_name") or "",
                "quantity": float(r.get("quantity") or 0),
                "unit": r.get("unit") or "kg",
                "servings": int(r.get("servings") or r.get("offer_servings") or 10),
                "completedAt": to_ms(r.get("completed_at")),
                "title": r.get("title") or "Food Donation",
                "category": r.get("category") or "Cooked meal",
                "ngoGreeting": r.get("ngo_greeting") or "",
                "proofPhoto": r.get("proof_photo_data") or "",
            })
        return jsonify({"ok": True, "records": records})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.get("/api/admin/overview")
def admin_overview():
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "admin":
            return jsonify({"ok": False, "message": "Administrator access required."}), 403

        cursor.execute(
            """
            SELECT u.id, u.role, u.name, u.organization, u.email, u.phone, u.area,
                   u.status, u.status_note, u.lat, u.lng, u.created_at,
                   (SELECT COUNT(*) FROM food_offers fo WHERE fo.donor_id = u.id) AS offers_count,
                   (SELECT COUNT(*) FROM pickup_requests pr
                     WHERE pr.ngo_id = u.id OR pr.offer_id IN (SELECT id FROM food_offers WHERE donor_id = u.id)
                   ) AS requests_count,
                   (SELECT COUNT(*) FROM donation_records dr
                     WHERE dr.donor_id = u.id OR dr.ngo_id = u.id
                   ) AS donations_count
            FROM users u
            WHERE u.role != 'admin'
            ORDER BY u.created_at DESC, u.id DESC
            """
        )
        users_rows = cursor.fetchall()

        cursor.execute(
            """
            SELECT fo.*, u.name AS donor_name, u.organization AS donor_org
            FROM food_offers fo
            JOIN users u ON u.id = fo.donor_id
            ORDER BY fo.id DESC
            LIMIT 50
            """
        )
        offers = [serialize_offer(r, include_exact_address=True) for r in cursor.fetchall()]

        cursor.execute(
            """
            SELECT pr.*,
                   ngo.name AS ngo_name, ngo.organization AS ngo_org,
                   fo.title AS offer_title, fo.unit AS offer_unit, fo.donor_id AS offer_donor_id,
                   donor.organization AS donor_org, donor.name AS donor_name,
                   dr.id AS dr_id
            FROM pickup_requests pr
            JOIN users ngo ON ngo.id = pr.ngo_id
            JOIN food_offers fo ON fo.id = pr.offer_id
            JOIN users donor ON donor.id = fo.donor_id
            LEFT JOIN donation_records dr ON dr.request_id = pr.id
            ORDER BY pr.id DESC
            LIMIT 50
            """
        )
        requests_list = [serialize_request(r) for r in cursor.fetchall()]

        cursor.execute("SELECT COUNT(*) AS total FROM food_needs")
        needs_count = int((cursor.fetchone() or {}).get("total") or 0)

        cursor.execute("SELECT COUNT(*) AS total FROM donation_records")
        records_count = int((cursor.fetchone() or {}).get("total") or 0)

        return jsonify({
            "ok": True,
            "users": [serialize_user(u) for u in users_rows],
            "offers": offers,
            "requests": requests_list,
            "needsCount": needs_count,
            "recordsCount": records_count,
        })
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.get("/api/admin/users")
def admin_list_users():
    return admin_overview()


@app.patch("/api/admin/users/<int:target_id>/status")
def admin_update_user_status(target_id):
    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status", "")).strip().lower()
    note = str(data.get("note", "")).strip()

    if new_status not in ("verified", "rejected", "pending"):
        return jsonify({"ok": False, "message": "Invalid status."}), 400
    if new_status == "rejected" and not note:
        return jsonify({"ok": False, "message": "Please provide a reason for rejecting this account."}), 400

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        me = get_logged_in_user(cursor)
        if not me or me["role"] != "admin":
            return jsonify({"ok": False, "message": "Administrator access required."}), 403

        if new_status == "verified" and not note:
            note = "Verified by Sajha Plate Admin"

        cursor.execute(
            "UPDATE users SET status = %s, status_note = %s WHERE id = %s AND role != 'admin'",
            (new_status, note, target_id),
        )
        connection.commit()
        if cursor.rowcount == 0:
            return jsonify({"ok": False, "message": "Account not found."}), 404

        cursor.execute(
            """
            SELECT id, role, name, organization, email, phone, area, status, status_note, lat, lng, created_at
            FROM users WHERE id = %s
            """,
            (target_id,),
        )
        return jsonify({"ok": True, "user": serialize_user(cursor.fetchone())})
    except Exception as error:
        return jsonify({"ok": False, "message": str(error)}), 500
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


ensure_schema_and_admin()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
