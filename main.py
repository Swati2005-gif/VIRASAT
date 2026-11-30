"""VIRASAT — State & Culture Heritage Archive Backend (FastAPI + SQLite / Optional Supabase)."""

import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

import jwt
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from seed_data import SEED_COMMENTS, SEED_POSTS

load_dotenv()

logger = logging.getLogger("virasat")

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "virasat.db")
LEGACY_POSTS_PATH = os.path.join(BASE_DIR, "community_posts.json")
LEGACY_USERS_PATH = os.path.join(BASE_DIR, "users.json")
SECRET_FILE_PATH = os.path.join(BASE_DIR, ".virasat_jwt_secret")

JWT_ALGORITHM = "HS256"
MAX_MEDIA_DATA_URL_LEN = 5_000_000  # ~3.7 MB decoded base64
_IMAGE_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$")
_AUDIO_DATA_URL_RE = re.compile(
    r"^data:audio/(mpeg|mp3|wav|x-wav|ogg|webm|mp4|aac|flac|x-m4a);base64,[A-Za-z0-9+/=\s]+$"
)


def _load_or_create_jwt_secret() -> str:
    env_secret = os.getenv("VIRASAT_JWT_SECRET", "").strip()
    if env_secret and "replace-with" not in env_secret:
        return env_secret
    if os.path.exists(SECRET_FILE_PATH):
        try:
            with open(SECRET_FILE_PATH, "r", encoding="utf-8") as f:
                saved = f.read().strip()
                if len(saved) >= 32:
                    return saved
        except OSError:
            pass
    generated = secrets.token_urlsafe(48)
    try:
        with open(SECRET_FILE_PATH, "w", encoding="utf-8") as f:
            f.write(generated)
    except OSError as exc:
        logger.warning("Could not persist JWT secret file: %s", exc)
    return generated


JWT_SECRET = _load_or_create_jwt_secret()

ACTIVE_STATES = [
    {
        "slug": "jammu-kashmir",
        "name": "Jammu & Kashmir",
        "tagline": "Dogri, Kashmiri, Pahari & Gojri folklore, folk songs, and oral heritage",
        "dialects": ["Dogri", "Kashmiri", "Pahari", "Gojri", "Bhadarwahi", "Kishtwari"],
        "accent": "#B44327",
        "is_active": True,
    },
    {
        "slug": "punjab",
        "name": "Punjab",
        "tagline": "Punjabi Qisse, Boliyan, Sufi kalam, folk tales, and agrarian traditions",
        "dialects": ["Majhi", "Malwai", "Doabi", "Puadhi", "Pothohari"],
        "accent": "#D59B38",
        "is_active": True,
    },
    {
        "slug": "himachal-pradesh",
        "name": "Himachal Pradesh",
        "tagline": "Kangri, Kullvi, Mandyali, Kinnauri & Pahari ballads, devta lore, and mountain myths",
        "dialects": ["Kangri", "Kullvi", "Mandyali", "Mahasui", "Kinnauri", "Chambeali"],
        "accent": "#2D6A4F",
        "is_active": True,
    },
]

CULTURE_CATEGORIES = [
    "Folk Tales & Legends",
    "Folk Songs & Poetry",
    "Festivals & Rituals",
    "Proverbs & Oral Wisdom",
    "Local History & Monuments",
    "Traditional Crafts & Cuisine",
]

# Optional Supabase client
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()
supabase = None
if SUPABASE_URL and SUPABASE_KEY and "your-project" not in SUPABASE_URL:
    try:
        from supabase import create_client

        supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
    except Exception as exc:
        logger.warning("Supabase init fallback to local SQLite store: %s", exc)

# Optional Gemini client
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
gemini_client = None
if GEMINI_API_KEY and "your-google" not in GEMINI_API_KEY:
    try:
        from google import genai

        gemini_client = genai.Client(api_key=GEMINI_API_KEY)
    except Exception as exc:
        logger.warning("Gemini init skipped: %s", exc)


_db_lock = threading.Lock()


@contextmanager
def get_db():
    with _db_lock:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init_db() -> None:
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS posts (
                id TEXT PRIMARY KEY,
                state_slug TEXT NOT NULL,
                culture_category TEXT NOT NULL,
                sub_region_or_dialect TEXT DEFAULT '',
                title TEXT NOT NULL,
                story_text TEXT NOT NULL,
                english_translation TEXT DEFAULT '',
                contributor_name TEXT NOT NULL,
                contributor_email TEXT NOT NULL,
                image_data_url TEXT DEFAULT '',
                audio_data_url TEXT DEFAULT '',
                appreciations INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_posts_state ON posts(state_slug);
            CREATE INDEX IF NOT EXISTS idx_posts_category ON posts(culture_category);
            CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at DESC);

            CREATE TABLE IF NOT EXISTS post_appreciations (
                post_id TEXT NOT NULL,
                viewer_key TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (post_id, viewer_key),
                FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS comments (
                id TEXT PRIMARY KEY,
                post_id TEXT NOT NULL,
                author_name TEXT NOT NULL,
                author_email TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id, created_at);

            CREATE TABLE IF NOT EXISTS bookmarks (
                user_email TEXT NOT NULL,
                post_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_email, post_id),
                FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )

        # One-time migration from legacy JSON files if present
        migrated = conn.execute("SELECT value FROM meta WHERE key = 'migrated_legacy_json'").fetchone()
        if not migrated:
            _migrate_legacy_json(conn)
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('migrated_legacy_json', '1')")

        # Seed curated Phase-1 heritage archive once if DB has never been seeded and is empty
        seeded = conn.execute("SELECT value FROM meta WHERE key = 'seeded_v1'").fetchone()
        if not seeded:
            count_row = conn.execute("SELECT COUNT(*) AS cnt FROM posts").fetchone()
            if count_row["cnt"] == 0:
                for p in SEED_POSTS:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO posts (
                            id, state_slug, culture_category, sub_region_or_dialect, title,
                            story_text, english_translation, contributor_name, contributor_email,
                            image_data_url, audio_data_url, appreciations, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            p["id"],
                            p["state_slug"],
                            p["culture_category"],
                            p["sub_region_or_dialect"],
                            p["title"],
                            p["story_text"],
                            p["english_translation"],
                            p["contributor_name"],
                            p["contributor_email"],
                            p["image_data_url"],
                            p["audio_data_url"],
                            p["appreciations"],
                            p["created_at"],
                            p["updated_at"],
                        ),
                    )
                for c in SEED_COMMENTS:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO comments (id, post_id, author_name, author_email, text, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (c["id"], c["post_id"], c["author_name"], c["author_email"], c["text"], c["created_at"]),
                    )
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('seeded_v1', '1')")


def _migrate_legacy_json(conn: sqlite3.Connection) -> None:
    if os.path.exists(LEGACY_USERS_PATH):
        try:
            with open(LEGACY_USERS_PATH, "r", encoding="utf-8") as f:
                users = json.load(f)
            if isinstance(users, list):
                for u in users:
                    if isinstance(u, dict) and u.get("email"):
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO users (id, name, email, salt, password_hash, created_at)
                            VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (
                                u.get("id") or str(uuid4()),
                                u.get("name") or "Contributor",
                                u["email"].strip().lower(),
                                u.get("salt") or "",
                                u.get("password_hash") or "",
                                u.get("created_at") or datetime.now(timezone.utc).isoformat(),
                            ),
                        )
        except Exception as exc:
            logger.warning("Legacy user JSON migration skipped: %s", exc)

    if os.path.exists(LEGACY_POSTS_PATH):
        try:
            with open(LEGACY_POSTS_PATH, "r", encoding="utf-8") as f:
                posts = json.load(f)
            if isinstance(posts, list):
                for p in posts:
                    if isinstance(p, dict) and p.get("id") and p.get("title"):
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO posts (
                                id, state_slug, culture_category, sub_region_or_dialect, title,
                                story_text, english_translation, contributor_name, contributor_email,
                                image_data_url, audio_data_url, appreciations, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                p["id"],
                                p.get("state_slug", "jammu-kashmir"),
                                p.get("culture_category", CULTURE_CATEGORIES[0]),
                                p.get("sub_region_or_dialect", ""),
                                p["title"],
                                p.get("story_text", ""),
                                p.get("english_translation", ""),
                                p.get("contributor_name", "Contributor"),
                                (p.get("contributor_email") or "").lower(),
                                p.get("image_data_url", ""),
                                p.get("audio_data_url", ""),
                                int(p.get("appreciations") or 0),
                                p.get("created_at") or datetime.now(timezone.utc).isoformat(),
                                p.get("updated_at"),
                            ),
                        )
        except Exception as exc:
            logger.warning("Legacy posts JSON migration skipped: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not supabase:
        init_db()
    yield


app = FastAPI(title="VIRASAT — State & Culture Heritage Archive", version="5.0.0", lifespan=lifespan)

cors_origins_raw = os.getenv("VIRASAT_CORS_ORIGINS", "*").strip()
cors_origins = [o.strip() for o in cors_origins_raw.split(",") if o.strip()] or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=cors_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# Ensure DB is initialized even when TestClient or direct ASGI imports skip lifespan
if not supabase:
    init_db()


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()


def create_access_token(user: dict) -> str:
    payload = {
        "sub": user["email"],
        "name": user["name"],
        "exp": datetime.now(timezone.utc) + timedelta(days=7),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_bearer_token(authorization: Optional[str]) -> Optional[dict]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    return {"email": payload["sub"], "name": payload.get("name", payload["sub"])}


def get_current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in required before performing this action.")
    try:
        user = decode_bearer_token(authorization)
        if not user:
            raise HTTPException(status_code=401, detail="Sign in required before performing this action.")
        return user
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid authentication token. Please sign in.")


def get_optional_user(authorization: Optional[str] = Header(default=None)) -> Optional[dict]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    try:
        return decode_bearer_token(authorization)
    except Exception:
        return None


def resolve_viewer_key(current_user: Optional[dict], client_id: Optional[str]) -> Optional[str]:
    if current_user and current_user.get("email"):
        return f"user:{current_user['email'].strip().lower()}"
    if client_id and client_id.strip():
        cleaned = re.sub(r"[^A-Za-z0-9_.-]", "", client_id.strip())[:64]
        if cleaned:
            return f"client:{cleaned}"
    return None


def validate_media_data_url(value: Optional[str], kind: str, label: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) > MAX_MEDIA_DATA_URL_LEN:
        raise HTTPException(status_code=400, detail=f"{label} exceeds maximum allowed size (3.7 MB).")
    # Strip optional codec parameters in audio/webm;codecs=opus -> normalize header check
    header, sep, b64_body = cleaned.partition(",")
    if not sep:
        raise HTTPException(status_code=400, detail=f"Invalid {label} data URL format.")
    normalized_header = re.sub(r";codecs=[^;]+", "", header, flags=re.IGNORECASE)
    candidate = f"{normalized_header},{b64_body}"
    pattern = _IMAGE_DATA_URL_RE if kind == "image" else _AUDIO_DATA_URL_RE
    if not pattern.match(candidate):
        raise HTTPException(status_code=400, detail=f"Unsupported or invalid {label} format.")
    return cleaned


def resolve_updated_media(
    existing_val: Optional[str],
    incoming_val: Optional[str],
    remove_flag: bool,
    kind: str,
    label: str,
) -> str:
    if remove_flag:
        return ""
    if incoming_val is not None and incoming_val.strip():
        return validate_media_data_url(incoming_val, kind, label)
    return existing_val or ""


def validate_state_and_category(state_slug: str, culture_category: str) -> None:
    valid_slugs = {s["slug"] for s in ACTIVE_STATES}
    if state_slug not in valid_slugs:
        raise HTTPException(
            status_code=400,
            detail="Currently only Jammu & Kashmir, Punjab, and Himachal Pradesh are enabled.",
        )
    if culture_category not in CULTURE_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid cultural category.")


def serialize_post(
    post: dict,
    current_user: Optional[dict] = None,
    appreciated_ids: Optional[set[str]] = None,
    bookmarked_ids: Optional[set[str]] = None,
    comment_counts: Optional[dict[str, int]] = None,
) -> dict:
    owner_email = (post.get("contributor_email") or "").lower()
    viewer_email = (current_user or {}).get("email", "").lower()
    post_id = post.get("id", "")
    out = {k: v for k, v in post.items() if k != "contributor_email"}
    out["appreciations"] = int(post.get("appreciations") or 0)
    out["can_edit"] = bool(viewer_email and owner_email and viewer_email == owner_email)
    out["appreciated"] = post_id in appreciated_ids if appreciated_ids else False
    out["bookmarked"] = post_id in bookmarked_ids if bookmarked_ids else False
    out["comment_count"] = int((comment_counts or {}).get(post_id, post.get("comment_count") or 0))
    out["is_seed"] = owner_email == "seed-archive@virasat.local"
    return out


def serialize_comment(comment: dict, current_user: Optional[dict] = None) -> dict:
    owner_email = (comment.get("author_email") or "").lower()
    viewer_email = (current_user or {}).get("email", "").lower()
    return {
        "id": comment["id"],
        "post_id": comment["post_id"],
        "author_name": comment["author_name"],
        "text": comment["text"],
        "created_at": comment["created_at"],
        "can_delete": bool(viewer_email and owner_email and viewer_email == owner_email),
    }


# ==================== REQUEST SCHEMAS ====================


class AuthSignUpRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=150)
    password: str = Field(..., min_length=4, max_length=128)


class AuthSignInRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=150)
    password: str = Field(..., min_length=4, max_length=128)


class CulturalPostCreate(BaseModel):
    state_slug: str
    culture_category: str
    sub_region_or_dialect: Optional[str] = Field(default="")
    title: str = Field(..., min_length=2, max_length=200)
    story_text: str = Field(..., min_length=5)
    english_translation: Optional[str] = Field(default="")
    image_data_url: Optional[str] = Field(default="")
    audio_data_url: Optional[str] = Field(default="")


class CulturalPostUpdate(BaseModel):
    state_slug: str
    culture_category: str
    sub_region_or_dialect: Optional[str] = Field(default="")
    title: str = Field(..., min_length=2, max_length=200)
    story_text: str = Field(..., min_length=5)
    english_translation: Optional[str] = Field(default="")
    image_data_url: Optional[str] = Field(default=None)
    audio_data_url: Optional[str] = Field(default=None)
    remove_image: bool = False
    remove_audio: bool = False


class CommentCreateRequest(BaseModel):
    text: str = Field(..., min_length=2, max_length=1000)


class AITranslateRequest(BaseModel):
    text: str = Field(..., min_length=1)
    state_slug: str
    dialect: Optional[str] = ""


# ==================== STORAGE HELPERS ====================


def find_user_by_email(email: str) -> Optional[dict]:
    normalized = email.strip().lower()
    if supabase:
        try:
            res = supabase.table("app_users").select("*").eq("email", normalized).execute()
            return res.data[0] if res.data else None
        except Exception as exc:
            logger.warning("Supabase user lookup failed: %s", exc)
            raise HTTPException(status_code=500, detail="Database user lookup error.")
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (normalized,)).fetchone()
        return dict(row) if row else None


def save_new_user(user: dict) -> None:
    if supabase:
        try:
            supabase.table("app_users").insert(
                {
                    "name": user["name"],
                    "email": user["email"],
                    "salt": user["salt"],
                    "password_hash": user["password_hash"],
                }
            ).execute()
            return
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Database user save error: {exc}")
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO users (id, name, email, salt, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user["id"], user["name"], user["email"], user["salt"], user["password_hash"], user["created_at"]),
        )


def fetch_all_posts() -> list[dict]:
    if supabase:
        try:
            res = supabase.table("cultural_posts").select("*").order("created_at", desc=True).execute()
            return res.data or []
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Database read error: {exc}")
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM posts ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]


def fetch_post_by_id(post_id: str) -> Optional[dict]:
    if supabase:
        res = supabase.table("cultural_posts").select("*").eq("id", post_id).execute()
        return res.data[0] if res.data else None
    with get_db() as conn:
        row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        return dict(row) if row else None


def fetch_viewer_context(current_user: Optional[dict], viewer_key: Optional[str]) -> tuple[set[str], set[str], dict[str, int]]:
    if supabase:
        return set(), set(), {}
    with get_db() as conn:
        appreciated_ids: set[str] = set()
        if viewer_key:
            rows = conn.execute(
                "SELECT post_id FROM post_appreciations WHERE viewer_key = ?", (viewer_key,)
            ).fetchall()
            appreciated_ids = {r["post_id"] for r in rows}

        bookmarked_ids: set[str] = set()
        if current_user and current_user.get("email"):
            rows = conn.execute(
                "SELECT post_id FROM bookmarks WHERE user_email = ?",
                (current_user["email"].strip().lower(),),
            ).fetchall()
            bookmarked_ids = {r["post_id"] for r in rows}

        comment_rows = conn.execute(
            "SELECT post_id, COUNT(*) AS cnt FROM comments GROUP BY post_id"
        ).fetchall()
        comment_counts = {r["post_id"]: int(r["cnt"]) for r in comment_rows}
        return appreciated_ids, bookmarked_ids, comment_counts


def assert_post_owner(post: Optional[dict], current_user: dict, action_verb: str) -> dict:
    if not post:
        raise HTTPException(status_code=404, detail="Story entry not found.")
    if (post.get("contributor_email") or "").lower() != current_user["email"].lower():
        raise HTTPException(status_code=403, detail=f"You can only {action_verb} your own stories.")
    return post


# ==================== ROUTES ====================


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "version": "5.0.0",
        "storage": "supabase" if supabase else "sqlite",
        "ai_enabled": gemini_client is not None,
    }


@app.post("/api/auth/signup")
def signup(req: AuthSignUpRequest):
    email = req.email.strip().lower()
    if "@" not in email or "." not in email.split("@", 1)[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if find_user_by_email(email):
        raise HTTPException(
            status_code=400,
            detail=f"'{email}' is already registered. Switch to the 'Sign In' tab above to log in.",
        )
    salt = secrets.token_hex(16)
    user = {
        "id": str(uuid4()),
        "name": req.name.strip(),
        "email": email,
        "salt": salt,
        "password_hash": hash_password(req.password, salt),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    save_new_user(user)
    token = create_access_token(user)
    return {"token": token, "user": {"name": user["name"], "email": user["email"]}}


@app.post("/api/auth/signin")
def signin(req: AuthSignInRequest):
    email = req.email.strip().lower()
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(
            status_code=401,
            detail=f"No account found for '{email}'. Switch to 'Create Account' first.",
        )
    expected_hash = hash_password(req.password, user["salt"])
    if not secrets.compare_digest(expected_hash, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Incorrect password. Please try again.")
    token = create_access_token(user)
    return {"token": token, "user": {"name": user["name"], "email": user["email"]}}


@app.get("/api/auth/me")
def me(current_user: dict = Depends(get_current_user)):
    return {"user": current_user}


@app.get("/api/states")
def get_states():
    return {"states": ACTIVE_STATES, "categories": CULTURE_CATEGORIES}


@app.get("/api/stats")
def get_stats():
    posts = fetch_all_posts()
    by_state = {s["slug"]: 0 for s in ACTIVE_STATES}
    by_category = {c: 0 for c in CULTURE_CATEGORIES}
    dialects_by_norm: dict[str, dict] = {}
    contributors: dict[str, int] = {}
    photo_count = 0
    audio_count = 0
    total_appreciations = 0

    for p in posts:
        slug = p.get("state_slug")
        if slug in by_state:
            by_state[slug] += 1
        cat = p.get("culture_category")
        if cat in by_category:
            by_category[cat] += 1
        dialect = (p.get("sub_region_or_dialect") or "").strip()
        if dialect:
            key = dialect.lower()
            if key not in dialects_by_norm:
                dialects_by_norm[key] = {"label": dialect, "count": 0}
            dialects_by_norm[key]["count"] += 1
        if p.get("image_data_url"):
            photo_count += 1
        if p.get("audio_data_url"):
            audio_count += 1
        total_appreciations += int(p.get("appreciations") or 0)
        contrib = (p.get("contributor_name") or "").strip()
        if contrib:
            contributors[contrib] = contributors.get(contrib, 0) + 1

    dialects = {entry["label"]: entry["count"] for entry in dialects_by_norm.values()}
    top_contributors = [
        {"name": name, "count": count}
        for name, count in sorted(contributors.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    ]

    total_comments = 0
    if not supabase:
        with get_db() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM comments").fetchone()
            total_comments = int(row["cnt"]) if row else 0

    return {
        "total_posts": len(posts),
        "by_state": by_state,
        "by_category": by_category,
        "dialects": dialects,
        "photo_count": photo_count,
        "audio_count": audio_count,
        "total_appreciations": total_appreciations,
        "total_comments": total_comments,
        "top_contributors": top_contributors,
    }


@app.get("/api/posts")
def list_posts(
    state_slug: Optional[str] = Query(default=None),
    culture_category: Optional[str] = Query(default=None),
    dialect: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    media_type: Optional[str] = Query(default=None),
    mine_only: bool = Query(default=False),
    bookmarked_only: bool = Query(default=False),
    sort: str = Query(default="newest"),
    x_client_id: Optional[str] = Header(default=None),
    current_user: Optional[dict] = Depends(get_optional_user),
):
    valid_slugs = {s["slug"] for s in ACTIVE_STATES}
    if state_slug and state_slug not in valid_slugs:
        raise HTTPException(status_code=400, detail="State not active yet.")

    if mine_only and not current_user:
        raise HTTPException(status_code=401, detail="Sign in required to view your contributions.")
    if bookmarked_only and not current_user:
        raise HTTPException(status_code=401, detail="Sign in required to view your saved bookmarks.")

    posts = fetch_all_posts()
    viewer_key = resolve_viewer_key(current_user, x_client_id)
    appreciated_ids, bookmarked_ids, comment_counts = fetch_viewer_context(current_user, viewer_key)

    if state_slug:
        posts = [p for p in posts if p.get("state_slug") == state_slug]
    if culture_category:
        posts = [p for p in posts if p.get("culture_category") == culture_category]
    if dialect:
        d_low = dialect.strip().lower()
        posts = [p for p in posts if d_low in (p.get("sub_region_or_dialect") or "").lower()]
    if mine_only and current_user:
        u_email = current_user["email"].lower()
        posts = [p for p in posts if (p.get("contributor_email") or "").lower() == u_email]
    if bookmarked_only:
        posts = [p for p in posts if p.get("id") in bookmarked_ids]
    if media_type == "image":
        posts = [p for p in posts if p.get("image_data_url")]
    elif media_type == "audio":
        posts = [p for p in posts if p.get("audio_data_url")]
    elif media_type == "any":
        posts = [p for p in posts if p.get("image_data_url") or p.get("audio_data_url")]

    if search and search.strip():
        q = search.strip().lower()
        posts = [
            p
            for p in posts
            if q in (p.get("title") or "").lower()
            or q in (p.get("story_text") or "").lower()
            or q in (p.get("english_translation") or "").lower()
            or q in (p.get("sub_region_or_dialect") or "").lower()
            or q in (p.get("contributor_name") or "").lower()
        ]

    if sort == "oldest":
        posts.sort(key=lambda x: x.get("created_at", ""))
    elif sort == "appreciated":
        posts.sort(
            key=lambda x: (int(x.get("appreciations") or 0), x.get("created_at", "")),
            reverse=True,
        )
    elif sort == "discussed":
        posts.sort(
            key=lambda x: (comment_counts.get(x.get("id", ""), 0), x.get("created_at", "")),
            reverse=True,
        )
    else:
        posts.sort(key=lambda x: x.get("created_at", ""), reverse=True)

    return {
        "posts": [
            serialize_post(p, current_user, appreciated_ids, bookmarked_ids, comment_counts)
            for p in posts
        ]
    }


@app.get("/api/posts/{post_id}")
def get_post_detail(
    post_id: str,
    x_client_id: Optional[str] = Header(default=None),
    current_user: Optional[dict] = Depends(get_optional_user),
):
    post = fetch_post_by_id(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Story entry not found.")
    viewer_key = resolve_viewer_key(current_user, x_client_id)
    appreciated_ids, bookmarked_ids, comment_counts = fetch_viewer_context(current_user, viewer_key)
    comments = []
    if not supabase:
        with get_db() as conn:
            rows = conn.execute(
                "SELECT * FROM comments WHERE post_id = ? ORDER BY created_at ASC", (post_id,)
            ).fetchall()
            comments = [serialize_comment(dict(r), current_user) for r in rows]
    return {
        "post": serialize_post(post, current_user, appreciated_ids, bookmarked_ids, comment_counts),
        "comments": comments,
    }


@app.post("/api/posts")
def create_post(payload: CulturalPostCreate, current_user: dict = Depends(get_current_user)):
    validate_state_and_category(payload.state_slug, payload.culture_category)

    image_url = validate_media_data_url(payload.image_data_url, "image", "image attachment")
    audio_url = validate_media_data_url(payload.audio_data_url, "audio", "audio attachment")

    record = {
        "id": str(uuid4()),
        "state_slug": payload.state_slug,
        "culture_category": payload.culture_category,
        "sub_region_or_dialect": (payload.sub_region_or_dialect or "").strip(),
        "title": payload.title.strip(),
        "story_text": payload.story_text.strip(),
        "english_translation": (payload.english_translation or "").strip(),
        "contributor_name": current_user["name"],
        "contributor_email": current_user["email"],
        "image_data_url": image_url,
        "audio_data_url": audio_url,
        "appreciations": 0,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": None,
    }

    if supabase:
        try:
            insert_data = {k: v for k, v in record.items() if k not in ("id", "created_at", "updated_at")}
            res = supabase.table("cultural_posts").insert(insert_data).execute()
            saved = res.data[0] if res.data else record
            return {"status": "created", "post": serialize_post(saved, current_user)}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Database insert error: {exc}")

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO posts (
                id, state_slug, culture_category, sub_region_or_dialect, title,
                story_text, english_translation, contributor_name, contributor_email,
                image_data_url, audio_data_url, appreciations, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["state_slug"],
                record["culture_category"],
                record["sub_region_or_dialect"],
                record["title"],
                record["story_text"],
                record["english_translation"],
                record["contributor_name"],
                record["contributor_email"],
                record["image_data_url"],
                record["audio_data_url"],
                record["appreciations"],
                record["created_at"],
                record["updated_at"],
            ),
        )
    return {"status": "created", "post": serialize_post(record, current_user)}


@app.put("/api/posts/{post_id}")
def update_post(
    post_id: str,
    payload: CulturalPostUpdate,
    current_user: dict = Depends(get_current_user),
):
    validate_state_and_category(payload.state_slug, payload.culture_category)
    existing = assert_post_owner(fetch_post_by_id(post_id), current_user, "edit")

    new_image = resolve_updated_media(
        existing.get("image_data_url"), payload.image_data_url, payload.remove_image, "image", "image attachment"
    )
    new_audio = resolve_updated_media(
        existing.get("audio_data_url"), payload.audio_data_url, payload.remove_audio, "audio", "audio attachment"
    )
    now_iso = datetime.now(timezone.utc).isoformat()

    updates = {
        "state_slug": payload.state_slug,
        "culture_category": payload.culture_category,
        "sub_region_or_dialect": (payload.sub_region_or_dialect or "").strip(),
        "title": payload.title.strip(),
        "story_text": payload.story_text.strip(),
        "english_translation": (payload.english_translation or "").strip(),
        "image_data_url": new_image,
        "audio_data_url": new_audio,
        "updated_at": now_iso,
    }

    if supabase:
        try:
            res = supabase.table("cultural_posts").update(updates).eq("id", post_id).execute()
            saved = res.data[0] if res.data else {**existing, **updates}
            return {"status": "updated", "post": serialize_post(saved, current_user)}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Database update error: {exc}")

    with get_db() as conn:
        conn.execute(
            """
            UPDATE posts
               SET state_slug = ?, culture_category = ?, sub_region_or_dialect = ?,
                   title = ?, story_text = ?, english_translation = ?,
                   image_data_url = ?, audio_data_url = ?, updated_at = ?
             WHERE id = ?
            """,
            (
                updates["state_slug"],
                updates["culture_category"],
                updates["sub_region_or_dialect"],
                updates["title"],
                updates["story_text"],
                updates["english_translation"],
                updates["image_data_url"],
                updates["audio_data_url"],
                updates["updated_at"],
                post_id,
            ),
        )
    updated = {**existing, **updates}
    appreciated_ids, bookmarked_ids, comment_counts = fetch_viewer_context(
        current_user, resolve_viewer_key(current_user, None)
    )
    return {
        "status": "updated",
        "post": serialize_post(updated, current_user, appreciated_ids, bookmarked_ids, comment_counts),
    }


@app.delete("/api/posts/{post_id}")
def delete_post(post_id: str, current_user: dict = Depends(get_current_user)):
    assert_post_owner(fetch_post_by_id(post_id), current_user, "delete")

    if supabase:
        try:
            supabase.table("cultural_posts").delete().eq("id", post_id).execute()
            return {"status": "deleted", "id": post_id}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Database delete error: {exc}")

    with get_db() as conn:
        conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
    return {"status": "deleted", "id": post_id}


@app.post("/api/posts/{post_id}/appreciate")
def appreciate_post(
    post_id: str,
    x_client_id: Optional[str] = Header(default=None),
    current_user: Optional[dict] = Depends(get_optional_user),
):
    if supabase:
        try:
            existing_res = supabase.table("cultural_posts").select("id,appreciations").eq("id", post_id).execute()
            if not existing_res.data:
                raise HTTPException(status_code=404, detail="Story entry not found.")
            new_count = int(existing_res.data[0].get("appreciations") or 0) + 1
            supabase.table("cultural_posts").update({"appreciations": new_count}).eq("id", post_id).execute()
            return {"id": post_id, "appreciations": new_count, "appreciated": True}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Database update error: {exc}")

    viewer_key = resolve_viewer_key(current_user, x_client_id)
    with get_db() as conn:
        row = conn.execute("SELECT appreciations FROM posts WHERE id = ?", (post_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Story entry not found.")
        current_count = int(row["appreciations"] or 0)

        if not viewer_key:
            new_count = current_count + 1
            conn.execute("UPDATE posts SET appreciations = ? WHERE id = ?", (new_count, post_id))
            return {"id": post_id, "appreciations": new_count, "appreciated": True}

        existing_like = conn.execute(
            "SELECT 1 FROM post_appreciations WHERE post_id = ? AND viewer_key = ?",
            (post_id, viewer_key),
        ).fetchone()

        if existing_like:
            conn.execute(
                "DELETE FROM post_appreciations WHERE post_id = ? AND viewer_key = ?",
                (post_id, viewer_key),
            )
            new_count = max(0, current_count - 1)
            appreciated = False
        else:
            conn.execute(
                "INSERT INTO post_appreciations (post_id, viewer_key, created_at) VALUES (?, ?, ?)",
                (post_id, viewer_key, datetime.now(timezone.utc).isoformat()),
            )
            new_count = current_count + 1
            appreciated = True

        conn.execute("UPDATE posts SET appreciations = ? WHERE id = ?", (new_count, post_id))
        return {"id": post_id, "appreciations": new_count, "appreciated": appreciated}


@app.get("/api/posts/{post_id}/comments")
def list_comments(post_id: str, current_user: Optional[dict] = Depends(get_optional_user)):
    if not fetch_post_by_id(post_id):
        raise HTTPException(status_code=404, detail="Story entry not found.")
    if supabase:
        return {"comments": []}
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM comments WHERE post_id = ? ORDER BY created_at ASC", (post_id,)
        ).fetchall()
    return {"comments": [serialize_comment(dict(r), current_user) for r in rows]}


@app.post("/api/posts/{post_id}/comments")
def add_comment(
    post_id: str,
    payload: CommentCreateRequest,
    current_user: dict = Depends(get_current_user),
):
    if not fetch_post_by_id(post_id):
        raise HTTPException(status_code=404, detail="Story entry not found.")
    if supabase:
        raise HTTPException(status_code=501, detail="Comments require local SQLite storage.")

    comment = {
        "id": str(uuid4()),
        "post_id": post_id,
        "author_name": current_user["name"],
        "author_email": current_user["email"],
        "text": payload.text.strip(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO comments (id, post_id, author_name, author_email, text, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                comment["id"],
                comment["post_id"],
                comment["author_name"],
                comment["author_email"],
                comment["text"],
                comment["created_at"],
            ),
        )
    return {"status": "created", "comment": serialize_comment(comment, current_user)}


@app.delete("/api/posts/{post_id}/comments/{comment_id}")
def delete_comment(
    post_id: str,
    comment_id: str,
    current_user: dict = Depends(get_current_user),
):
    if supabase:
        raise HTTPException(status_code=501, detail="Comments require local SQLite storage.")
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM comments WHERE id = ? AND post_id = ?", (comment_id, post_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Note not found.")
        if (row["author_email"] or "").lower() != current_user["email"].lower():
            raise HTTPException(status_code=403, detail="You can only delete your own notes.")
        conn.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
    return {"status": "deleted", "id": comment_id}


@app.get("/api/bookmarks")
def get_bookmarks(
    x_client_id: Optional[str] = Header(default=None),
    current_user: dict = Depends(get_current_user),
):
    if supabase:
        return {"posts": [], "post_ids": []}
    viewer_key = resolve_viewer_key(current_user, x_client_id)
    appreciated_ids, bookmarked_ids, comment_counts = fetch_viewer_context(current_user, viewer_key)
    posts = [p for p in fetch_all_posts() if p.get("id") in bookmarked_ids]
    return {
        "post_ids": sorted(bookmarked_ids),
        "posts": [
            serialize_post(p, current_user, appreciated_ids, bookmarked_ids, comment_counts)
            for p in posts
        ],
    }


@app.post("/api/bookmarks/{post_id}")
def toggle_bookmark(post_id: str, current_user: dict = Depends(get_current_user)):
    if not fetch_post_by_id(post_id):
        raise HTTPException(status_code=404, detail="Story entry not found.")
    if supabase:
        raise HTTPException(status_code=501, detail="Server bookmarks require local SQLite storage.")

    user_email = current_user["email"].strip().lower()
    with get_db() as conn:
        existing = conn.execute(
            "SELECT 1 FROM bookmarks WHERE user_email = ? AND post_id = ?", (user_email, post_id)
        ).fetchone()
        if existing:
            conn.execute(
                "DELETE FROM bookmarks WHERE user_email = ? AND post_id = ?", (user_email, post_id)
            )
            return {"post_id": post_id, "bookmarked": False}
        conn.execute(
            "INSERT INTO bookmarks (user_email, post_id, created_at) VALUES (?, ?, ?)",
            (user_email, post_id, datetime.now(timezone.utc).isoformat()),
        )
        return {"post_id": post_id, "bookmarked": True}


@app.post("/api/ai/translate-and-preserve")
def translate_and_preserve(req: AITranslateRequest, current_user: dict = Depends(get_current_user)):
    if not gemini_client:
        state_obj = next((s for s in ACTIVE_STATES if s["slug"] == req.state_slug), None)
        state_name = state_obj["name"] if state_obj else req.state_slug
        dialect_label = req.dialect.strip() if req.dialect and req.dialect.strip() else "regional dialect"
        return {
            "english_translation": "",
            "ai_enabled": False,
            "cultural_note": (
                f"AI translation is not configured yet (set GEMINI_API_KEY in .env). "
                f"Tip for {state_name} ({dialect_label}): Keep local idioms, instruments, or festival terms in brackets and summarize the story's setting in 1–2 sentences."
            ),
        }
    prompt = (
        f"You are an oral heritage archivist specializing in {req.state_slug} ({req.dialect or 'regional dialect'}). "
        "Translate the following folk story, song, or cultural entry accurately into English while preserving "
        "regional cultural terms in brackets, and add a 1-sentence cultural context note.\n\n"
        f"Text:\n{req.text}"
    )
    try:
        response = gemini_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        return {"english_translation": response.text.strip(), "ai_enabled": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"AI translation failed: {exc}")


FRONTEND_CANDIDATES = [
    BASE_DIR,
    os.path.join(BASE_DIR, "frontend"),
    os.path.abspath(os.path.join(BASE_DIR, "..", "frontend")),
]
FRONTEND_DIR = next((d for d in FRONTEND_CANDIDATES if os.path.exists(os.path.join(d, "index.html"))), BASE_DIR)


@app.get("/")
def serve_home():
    index_path = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"message": "VIRASAT State & Culture API is running."}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=int(os.getenv("PORT", "8000")), reload=True)
