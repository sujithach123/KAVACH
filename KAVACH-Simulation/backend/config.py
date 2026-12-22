from dataclasses import dataclass
import os, secrets
from ipaddress import ip_address


@dataclass(frozen=True)
class Settings:
    database_url: str
    secret: bytes
    environment: str = "development"
    public_origin: str = "http://127.0.0.1:8000"
    otp_delivery: str = "disabled"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    twilio_sid: str = ""
    twilio_token: str = ""
    twilio_service_sid: str = ""
    session_hours: int = 12
    trusted_proxy_ips: tuple[str, ...] = ()
    auth_cleanup_interval: int = 3600

    @property
    def production(self):
        return self.environment == "production"

    @classmethod
    def from_env(cls):
        env = os.getenv("KAVACH_ENV", "development")
        secret = os.getenv("KAVACH_SECRET", "")
        if env not in ("development", "production"):
            raise RuntimeError("KAVACH_ENV must be development or production")
        if not secret:
            if env == "production":
                raise RuntimeError("Set KAVACH_SECRET")
            secret = secrets.token_hex(
                32
            )  # ephemeral: restart invalidates sessions and OTPs
        s = cls(
            database_url=os.getenv("DATABASE_URL", "sqlite:///kavach-dev.sqlite3"),
            secret=secret.encode(),
            environment=env,
            public_origin=os.getenv("PUBLIC_ORIGIN", "http://127.0.0.1:8000").rstrip(
                "/"
            ),
            otp_delivery=os.getenv("OTP_DELIVERY", "disabled"),
            smtp_host=os.getenv("SMTP_HOST", ""),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_user=os.getenv("SMTP_USER", ""),
            smtp_password=os.getenv("SMTP_PASSWORD", ""),
            smtp_from=os.getenv("SMTP_FROM", ""),
            twilio_sid=os.getenv("TWILIO_ACCOUNT_SID", ""),
            twilio_token=os.getenv("TWILIO_AUTH_TOKEN", ""),
            twilio_service_sid=os.getenv("TWILIO_MESSAGING_SERVICE_SID", ""),
            trusted_proxy_ips=tuple(
                x.strip()
                for x in os.getenv("KAVACH_TRUSTED_PROXY_IPS", "").split(",")
                if x.strip()
            ),
            auth_cleanup_interval=int(
                os.getenv("AUTH_CLEANUP_INTERVAL_SECONDS", "3600")
            ),
        )
        s.validate()
        return s

    def validate(self):
        for address in self.trusted_proxy_ips:
            try:
                ip_address(address)
            except ValueError as exc:
                raise RuntimeError(
                    "Trusted proxy entries must be exact IP addresses, never *"
                ) from exc
        if self.auth_cleanup_interval < 1:
            raise RuntimeError("AUTH_CLEANUP_INTERVAL_SECONDS must be positive")
        if len(self.secret) < 32:
            raise RuntimeError("KAVACH_SECRET must contain at least 32 bytes")
        if self.otp_delivery not in ("disabled", "console", "provider"):
            raise RuntimeError("Unknown OTP_DELIVERY")
        if self.production:
            if not self.public_origin.startswith("https://"):
                raise RuntimeError("Production requires HTTPS PUBLIC_ORIGIN")
            if not self.database_url.startswith(("postgresql://", "postgres://")):
                raise RuntimeError("Production requires PostgreSQL")
            if self.otp_delivery != "provider":
                raise RuntimeError("Production requires real OTP providers")
            if not (
                self.smtp_host
                and self.smtp_from
                and self.smtp_user
                and self.smtp_password
            ) and not (
                self.twilio_sid and self.twilio_token and self.twilio_service_sid
            ):
                raise RuntimeError("Configure SMTP or Twilio for production OTP")
