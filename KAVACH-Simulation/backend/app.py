"""Versioned KAVACH API, using database-backed OTP challenges and sessions."""

from __future__ import annotations
from contextlib import asynccontextmanager
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import asyncio
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from .maintenance import cleanup_auth, cleanup_loop
import hashlib, hmac, json, logging, re, secrets, time, uuid
from decimal import Decimal
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from urllib.parse import urlsplit
from .config import Settings
from .db import DB
from .delivery import deliver
from .auth_password import hash_password, verify_password
from .schemas import (
    OTPStart,
    OTPVerify,
    PasswordSetup,
    PasswordLogin,
    LanguagePreference,
    OrgCreate,
    StaffGrant,
)
from kavach_simulation import RAW, PUBLISHED_12, simulate

BASE = Path(__file__).resolve().parent
log = logging.getLogger("kavach")


def now():
    return int(time.time())


def business_date():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def uid():
    return str(uuid.uuid4())


def error(status, msg):
    raise HTTPException(status, msg)


def clean_contact(channel, contact):
    c = contact.strip()
    if channel == "sms":
        if not re.fullmatch(r"\+[1-9][0-9]{7,14}", c):
            error(422, "Use an international phone number, e.g. +919876543210.")
    else:
        c = c.lower()
        if (
            not re.fullmatch(
                r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}",
                c,
            )
            or ".." in c
        ):
            error(422, "Enter a valid email address.")
    return c


def audit(t, org, actor, event, resource, details=None):
    t.execute(
        "INSERT INTO audit(id,org_id,actor_id,event,resource_id,details,created_at) VALUES(?,?,?,?,?,?,?)",
        (
            uid(),
            org,
            actor,
            event,
            resource,
            json.dumps(details or {}, separators=(",", ":")),
            now(),
        ),
    )


def create_app(settings: Settings | None = None, delivery_fn=None):
    settings = settings or Settings.from_env()
    settings.validate()
    db = DB(settings.database_url)
    sender = delivery_fn or (
        lambda channel, contact, code: deliver(settings, channel, contact, code)
    )

    @asynccontextmanager
    async def lifespan(app):
        db.migrate()
        await asyncio.to_thread(cleanup_auth, db)
        task = asyncio.create_task(cleanup_loop(db, settings.auth_cleanup_interval))
        try:
            yield
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    app = FastAPI(
        title="KAVACH API",
        version="3.0.0",
        description="KAVACH programme, inventory, allocation and historical scenario API. No live payment processing.",
        lifespan=lifespan,
        docs_url=None if settings.production else "/docs",
        redoc_url=None if settings.production else "/redoc",
        openapi_url=None if settings.production else "/openapi.json",
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Validation responses never echo passwords, OTPs or other submitted values.
        details = [
            {
                "loc": list(e.get("loc", [])),
                "msg": e.get("msg", "Invalid input"),
                "type": e.get("type", "validation_error"),
            }
            for e in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": details})

    app.state.db = db
    if settings.trusted_proxy_ips:
        app.add_middleware(
            ProxyHeadersMiddleware, trusted_hosts=list(settings.trusted_proxy_ips)
        )
    origin = settings.public_origin
    if settings.production:
        app.add_middleware(
            TrustedHostMiddleware, allowed_hosts=[urlsplit(origin).hostname]
        )

    def mac(*values):
        return hmac.new(
            settings.secret, "\x1f".join(map(str, values)).encode(), hashlib.sha256
        ).hexdigest()

    def token_hash(token):
        return mac("session", token)

    def csrf(token):
        return mac("csrf", token)

    def session_cookie(response, token):
        response.set_cookie(
            "kavach_session",
            token,
            httponly=True,
            secure=settings.production,
            samesite="strict",
            max_age=settings.session_hours * 3600,
            path="/",
        )

    def ip(request):
        return request.client.host if request.client else "unknown"

    def blocked(t, scope, limit, window):
        count = t.one(
            "SELECT COUNT(*) AS n FROM rate_events WHERE scope=? AND created_at>=?",
            (scope, now() - window),
        )["n"]
        return count >= limit

    def rate(t, scope):
        t.execute(
            "INSERT INTO rate_events(scope,created_at) VALUES(?,?)", (scope, now())
        )

    def same_origin(request):
        if (
            request.headers.get("origin")
            and request.headers["origin"].rstrip("/") != origin
        ):
            error(403, "Invalid origin")
        if request.headers.get("sec-fetch-site") == "cross-site":
            error(403, "Cross-site request denied")

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=()"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if request.url.path not in (
            "/prototype",
            "/docs",
            "/redoc",
            "/docs/oauth2-redirect",
        ):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
            )
        if settings.production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    def auth(request: Request):
        token = request.cookies.get("kavach_session", "")
        if not token or len(token) > 128:
            error(401, "Sign in required")
        with db.tx() as t:
            actor = t.one(
                "SELECT u.* FROM sessions s JOIN users u ON s.user_id=u.id WHERE s.token_hash=? AND s.expires_at>? AND u.active=1",
                (token_hash(token), now()),
            )
        if not actor:
            error(401, "Sign in required")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            same_origin(request)
            if not hmac.compare_digest(
                request.headers.get("x-csrf-token", ""), csrf(token)
            ):
                error(403, "Invalid CSRF token")
        return actor

    def restrict(*roles):
        def dep(actor=Depends(auth)):
            if actor["role"] not in roles:
                error(403, "Permission denied")
            return actor

        return dep

    admin = restrict("admin")

    @app.get("/health")
    def health():
        with db.tx() as t:
            t.one("SELECT 1 AS ok")
        return {"status": "ok", "database": "reachable"}

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(
            BASE / "static" / "index.html", headers={"Cache-Control": "no-store"}
        )

    @app.get("/assets/app.js", include_in_schema=False)
    def js():
        return FileResponse(
            BASE / "static" / "app.js", media_type="application/javascript"
        )

    @app.get("/assets/languages.js", include_in_schema=False)
    def languages_js():
        return FileResponse(
            BASE / "static" / "languages.js", media_type="application/javascript"
        )

    @app.get("/assets/fonts.css", include_in_schema=False)
    def fonts_css():
        return FileResponse(BASE / "static" / "fonts.css", media_type="text/css")

    @app.get("/assets/fonts/{name}", include_in_schema=False)
    def font_asset(name: str):
        # Only the bundled font files; no arbitrary paths.
        if not re.fullmatch(r"[a-z-]+\.woff", name):
            error(404, "Font not found")
        asset = BASE / "static" / "fonts" / name
        if not asset.is_file():
            error(404, "Font not found")
        return FileResponse(
            asset,
            media_type="font/woff",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/assets/style.css", include_in_schema=False)
    def css():
        return FileResponse(BASE / "static" / "style.css", media_type="text/css")

    @app.get("/prototype", include_in_schema=False)
    def prototype():
        return FileResponse(BASE.parent / "frontend" / "index.html")

    @app.post("/api/v1/auth/otp/start", status_code=202)
    def otp_start(payload: OTPStart, request: Request):
        same_origin(request)
        contact = clean_contact(payload.channel, payload.contact)
        cid = uid()
        code = f"{secrets.randbelow(1_000_000):06d}"
        skey = mac("send-contact", contact)
        ikey = mac("send-ip", ip(request))
        gkey = "otp-global-send"
        with db.tx(True) as t:
            t.lock(
                "auth-send"
            )  # single lock deliberately bounds provider spending across workers
            if (
                blocked(t, gkey, 500, 3600)
                or blocked(t, ikey, 15, 3600)
                or blocked(t, skey, 3, 900)
                or blocked(t, skey, 1, 60)
            ):
                error(429, "Too many verification requests. Try again later.")
            rate(t, skey)
            rate(t, ikey)
            rate(t, gkey)
            # No user existence check: register/sign-in share the same neutral response.
            t.execute(
                "UPDATE challenges SET consumed=1 WHERE contact=? AND consumed=0",
                (contact,),
            )
            t.execute(
                "INSERT INTO challenges(id,contact,channel,digest,expires_at,created_at) VALUES(?,?,?,?,?,?)",
                (
                    cid,
                    contact,
                    payload.channel,
                    mac("otp", cid, contact, code),
                    now() + 300,
                    now(),
                ),
            )
        try:
            sender(payload.channel, contact, code)
        except Exception:
            log.warning(
                "OTP delivery failed"
            )  # no contact, OTP or provider response logged
            with db.tx(True) as t:
                t.lock("auth-send")
                t.execute("UPDATE challenges SET consumed=1 WHERE id=?", (cid,))
            error(503, "Verification delivery is temporarily unavailable.")
        return {
            "challenge_id": cid,
            "expires_in": 300,
            "message": "If delivery is available, a verification code has been sent.",
        }

    @app.post("/api/v1/auth/otp/verify")
    def otp_verify(payload: OTPVerify, request: Request, response: Response):
        same_origin(request)
        token = secrets.token_urlsafe(32)
        actor = None
        with db.tx(True) as t:
            t.lock("auth-send")
            ikey = mac("verify-ip", ip(request))
            gkey = "otp-global-verify"
            if blocked(t, ikey, 50, 900) or blocked(t, gkey, 3000, 3600):
                error(429, "Too many verification attempts. Try later.")
            rate(t, ikey)
            rate(t, gkey)
            c = t.one("SELECT * FROM challenges WHERE id=?", (payload.challenge_id,))
            if (
                c
                and not c["consumed"]
                and c["expires_at"] > now()
                and c["attempts"] < 5
            ):
                t.execute(
                    "UPDATE challenges SET attempts=attempts+1 WHERE id=?", (c["id"],)
                )
                if hmac.compare_digest(
                    c["digest"], mac("otp", c["id"], c["contact"], payload.code)
                ):
                    t.execute("UPDATE challenges SET consumed=1 WHERE id=?", (c["id"],))
                    actor = t.one(
                        "SELECT * FROM users WHERE contact=?", (c["contact"],)
                    )
                    if not actor and not payload.existing_only:
                        user = uid()
                        t.execute(
                            "INSERT INTO users(id,contact,channel,role,created_at) VALUES(?,?,?,?,?)",
                            (user, c["contact"], c["channel"], "farmer", now()),
                        )
                        actor = t.one("SELECT * FROM users WHERE id=?", (user,))
                    if actor and actor["active"]:
                        # Rotate existing browser session on successful verification.
                        old = request.cookies.get("kavach_session")
                        if old:
                            t.execute(
                                "DELETE FROM sessions WHERE token_hash=?",
                                (token_hash(old),),
                            )
                        t.execute(
                            "INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)",
                            (
                                token_hash(token),
                                actor["id"],
                                now() + settings.session_hours * 3600,
                                now(),
                            ),
                        )
                    else:
                        actor = None
        if not actor:
            error(400, "Invalid or expired verification code.")
        session_cookie(response, token)
        with db.tx() as t:
            return {"user": user_payload(t, actor), "csrf_token": csrf(token)}

    def new_session(t, request, actor, token):
        old = request.cookies.get("kavach_session")
        if old:
            t.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(old),))
        t.execute(
            "INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)",
            (
                token_hash(token),
                actor["id"],
                now() + settings.session_hours * 3600,
                now(),
            ),
        )

    def user_payload(t, actor):
        pref = t.one(
            "SELECT language FROM account_preferences WHERE user_id=?", (actor["id"],)
        )
        return {
            "id": actor["id"],
            "role": actor["role"],
            "org_id": actor["org_id"],
            "contact": actor["contact"],
            "language": pref["language"] if pref else "en",
        }

    @app.post("/api/v1/auth/password/setup")
    def password_setup(payload: PasswordSetup, request: Request, response: Response):
        same_origin(request)
        token = secrets.token_urlsafe(32)
        result = None
        with db.tx(True) as t:
            t.lock("auth-send")
            ikey = mac("verify-ip", ip(request))
            gkey = "otp-global-verify"
            if blocked(t, ikey, 50, 900) or blocked(t, gkey, 3000, 3600):
                error(429, "Too many verification attempts. Try later.")
            rate(t, ikey)
            rate(t, gkey)
            c = t.one("SELECT * FROM challenges WHERE id=?", (payload.challenge_id,))
            if (
                c
                and not c["consumed"]
                and c["expires_at"] > now()
                and c["attempts"] < 5
            ):
                t.execute(
                    "UPDATE challenges SET attempts=attempts+1 WHERE id=?", (c["id"],)
                )
                if hmac.compare_digest(
                    c["digest"], mac("otp", c["id"], c["contact"], payload.code)
                ):
                    t.execute("UPDATE challenges SET consumed=1 WHERE id=?", (c["id"],))
                    actor = t.one(
                        "SELECT * FROM users WHERE contact=?", (c["contact"],)
                    )
                    if not actor and payload.intent == "register":
                        aid = uid()
                        t.execute(
                            "INSERT INTO users(id,contact,channel,role,created_at) VALUES(?,?,?,?,?)",
                            (aid, c["contact"], c["channel"], "farmer", now()),
                        )
                        actor = t.one("SELECT * FROM users WHERE id=?", (aid,))
                    elif payload.intent == "register":
                        actor = None
                    if actor and actor["active"] and actor["role"] == "farmer":
                        t.execute(
                            "INSERT INTO account_credentials(user_id,password_hash,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET password_hash=excluded.password_hash,updated_at=excluded.updated_at",
                            (actor["id"], hash_password(payload.password), now()),
                        )
                        t.execute(
                            "INSERT INTO account_preferences(user_id,language,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET language=excluded.language,updated_at=excluded.updated_at",
                            (actor["id"], payload.language, now()),
                        )
                        t.execute(
                            "DELETE FROM sessions WHERE user_id=?", (actor["id"],)
                        )
                        audit(
                            t,
                            None,
                            actor["id"],
                            "password_" + payload.intent,
                            actor["id"],
                        )
                        new_session(t, request, actor, token)
                        result = user_payload(t, actor)
        if result is None:
            error(
                400,
                "Verification failed. Existing farmers can reset their password; staff use OTP sign-in.",
            )
        session_cookie(response, token)
        return {"user": result, "csrf_token": csrf(token)}

    @app.post("/api/v1/auth/password/login")
    def password_login(payload: PasswordLogin, request: Request, response: Response):
        same_origin(request)
        contact = clean_contact(payload.channel, payload.contact)
        with db.tx(True) as t:
            t.lock("password-rate")
            scopes = [
                (mac("password-contact-ip", contact, ip(request)), 8, 900),
                (mac("password-contact-v2", contact), 64, 900),
                (mac("password-ip", ip(request)), 40, 900),
                ("password-global", 500, 900),
            ]
            if any(blocked(t, *scope) for scope in scopes):
                error(429, "Too many sign-in attempts. Try later.")
            for scope, _, _ in scopes:
                rate(t, scope)
            row = t.one(
                "SELECT u.*,c.password_hash FROM users u LEFT JOIN account_credentials c ON c.user_id=u.id WHERE u.contact=?",
                (contact,),
            )
        stored = (
            row["password_hash"]
            if row and row["role"] == "farmer" and row["active"]
            else None
        )
        valid = verify_password(payload.password, stored)
        if not valid:
            error(401, "Invalid contact or password.")
        token = secrets.token_urlsafe(32)
        with db.tx(True) as t:
            t.lock("auth-send")
            actor = t.one(
                "SELECT u.*,c.password_hash FROM users u JOIN account_credentials c ON c.user_id=u.id WHERE u.id=?",
                (row["id"],),
            )
            if (
                not actor
                or not actor["active"]
                or actor["role"] != "farmer"
                or actor["password_hash"] != stored
            ):
                error(401, "Invalid contact or password.")
            new_session(t, request, actor, token)
            result = user_payload(t, actor)
        session_cookie(response, token)
        return {"user": result, "csrf_token": csrf(token)}

    @app.put("/api/v1/auth/language")
    def save_language(payload: LanguagePreference, actor=Depends(auth)):
        with db.tx(True) as t:
            t.execute(
                "INSERT INTO account_preferences(user_id,language,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET language=excluded.language,updated_at=excluded.updated_at",
                (actor["id"], payload.language, now()),
            )
        return {"language": payload.language}

    @app.get("/api/v1/auth/me")
    def me(request: Request, actor=Depends(auth)):
        with db.tx() as t:
            return {
                "user": user_payload(t, actor),
                "csrf_token": csrf(request.cookies["kavach_session"]),
            }

    @app.post("/api/v1/auth/logout")
    def logout(request: Request, response: Response, actor=Depends(auth)):
        with db.tx(True) as t:
            t.execute(
                "DELETE FROM sessions WHERE token_hash=?",
                (token_hash(request.cookies["kavach_session"]),),
            )
        response.delete_cookie(
            "kavach_session",
            path="/",
            secure=settings.production,
            httponly=True,
            samesite="strict",
        )
        return {"status": "signed_out"}

    @app.post("/api/v1/organizations", status_code=201)
    def org_create(body: OrgCreate, actor=Depends(admin)):
        oid = uid()
        with db.tx(True) as t:
            t.execute(
                "INSERT INTO organizations(id,name,created_at) VALUES(?,?,?)",
                (oid, body.name, now()),
            )
            audit(t, oid, actor["id"], "organization_created", oid)
        return {"id": oid, "name": body.name}

    @app.get("/api/v1/organizations")
    def org_list(actor=Depends(admin)):
        with db.tx() as t:
            return t.all("SELECT id,name FROM organizations ORDER BY name")

    @app.post("/api/v1/staff", status_code=201)
    def staff(body: StaffGrant, actor=Depends(admin)):
        contact = clean_contact(body.channel, body.contact)
        id = uid()
        with db.tx(True) as t:
            t.lock("auth-send")
            if not t.one("SELECT id FROM organizations WHERE id=?", (body.org_id,)):
                error(404, "Organization not found")
            if t.one("SELECT id FROM users WHERE contact=?", (contact,)):
                error(
                    409,
                    "Contact already registered; contact administrator for role review",
                )
            t.execute(
                "INSERT INTO users(id,contact,channel,role,org_id,created_at) VALUES(?,?,?,?,?,?)",
                (id, contact, body.channel, body.role, body.org_id, now()),
            )
            audit(
                t,
                body.org_id,
                actor["id"],
                "staff_provisioned",
                id,
                {"role": body.role},
            )
        return {"id": id, "role": body.role, "org_id": body.org_id}

    @app.get("/api/v1/simulation")
    def simulation(recovery: int = 50, capacity: int = 50):
        if not 0 <= recovery <= 100 or not 0 <= capacity <= 100:
            error(422, "Recovery and capacity must be 0–100")
        rows = []
        for name, first, last in RAW:
            added = simulate(
                last[4], last[7], Decimal(recovery) / 100, Decimal(capacity) / 100
            )
            rows.append(
                {
                    "district": name,
                    "registered": last[2],
                    "paid": last[4],
                    "distributed": last[7],
                    "gap": last[4] - last[7],
                    "added": added,
                    "simulated": last[7] + added,
                    "remaining": last[4] - last[7] - added,
                }
            )
        total = sum(r["added"] for r in rows)
        return {
            "dataset": "January 12, 2021 historical snapshot",
            "hypothetical": True,
            "recovery": recovery,
            "capacity": capacity,
            "registered": PUBLISHED_12[2],
            "paid": PUBLISHED_12[4],
            "distributed": PUBLISHED_12[7],
            "gap": PUBLISHED_12[4] - PUBLISHED_12[7],
            "added": total,
            "simulated": PUBLISHED_12[7] + total,
            "remaining": PUBLISHED_12[4] - PUBLISHED_12[7] - total,
            "districts": rows,
        }

    from .operations import operational_router

    app.include_router(operational_router(db, auth))
    return app


app = create_app()
