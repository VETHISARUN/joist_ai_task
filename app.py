from flask import Flask, request, jsonify, redirect, abort
from flask_sqlalchemy import SQLAlchemy
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import string, random, os

# Optional Redis import
try:
    import redis
except ImportError:
    redis = None

app = Flask(__name__)
app.config.from_object("config.Config")

# --- Database (SQLite) ---
db = SQLAlchemy(app)

class ShortURL(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False)
    target = db.Column(db.String(2048), nullable=False)
    clicks = db.Column(db.Integer, default=0)


# --- Optional Redis (for caching + rate limiting storage) ---
redis_client = None
if redis:
    try:
        redis_client = redis.Redis(
            host=os.getenv("REDIS_HOST", "redis"),
            port=int(os.getenv("REDIS_PORT", 6379)),
            decode_responses=True
        )
        redis_client.ping()
        print("✅ Redis connected!")
    except Exception as e:
        print("⚠️ Redis not available:", e)
else:
    print("⚠️ Redis library not installed, skipping Redis.")


# --- Rate limiter setup ---
storage = None
if redis_client:
    storage = f"redis://{os.getenv('REDIS_HOST', 'redis')}:6379"

limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    storage_uri=storage or "memory://",   # fallback to in-memory
    default_limits=["200 per minute"]
)


# --- Helpers ---
def generate_code(length=6):
    chars = string.ascii_letters + string.digits
    return ''.join(random.choices(chars, k=length))


# --- Routes ---
@app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200


@app.route("/shorten", methods=["POST"])
@limiter.limit("5 per minute")
def shorten():
    data = request.get_json()
    if not data or "target" not in data:
        return jsonify({"error": "target URL required"}), 400

    target = data["target"]
    code = generate_code()

    # Ensure uniqueness
    while ShortURL.query.filter_by(code=code).first():
        code = generate_code()

    short_url = ShortURL(code=code, target=target)
    db.session.add(short_url)
    db.session.commit()

    return jsonify({"short_code": code, "short_url": f"/r/{code}"}), 201


@app.route("/r/<code>")
@limiter.limit("1000 per minute")
def redirect_code(code):
    # Check Redis cache
    if redis_client:
        target = redis_client.get(f"url:{code}")
        if target:
            redis_client.incr(f"clicks:{code}")
            return redirect(target)

    # DB fallback
    entry = ShortURL.query.filter_by(code=code).first()
    if not entry:
        abort(404, description="Short code not found")

    entry.clicks += 1
    db.session.commit()

    # Cache in Redis if available
    if redis_client:
        redis_client.setex(f"url:{code}", 3600, entry.target)
        redis_client.set(f"clicks:{code}", entry.clicks)

    return redirect(entry.target)


@app.route("/analytics/<code>")
@limiter.limit("10 per minute")
def analytics(code):
    entry = ShortURL.query.filter_by(code=code).first()
    if not entry:
        abort(404)
    clicks = 0
    if redis_client:
        clicks = redis_client.get(f"clicks:{code}") or entry.clicks
    else:
        clicks = entry.clicks
    return jsonify({"code": code, "target": entry.target, "clicks": int(clicks)})


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(host="0.0.0.0", port=5000)
