"""OTP delivery backends. Production mode never prints or returns codes."""

import logging, smtplib, ssl
from email.message import EmailMessage
import urllib.request, urllib.parse, base64

log = logging.getLogger("kavach.otp")


class DeliveryUnavailable(Exception):
    pass


def deliver(settings, channel, contact, code):
    if settings.otp_delivery == "console" and not settings.production:
        log.warning("DEV ONLY OTP for %s: %s", contact, code)
        return
    if settings.otp_delivery != "provider":
        raise DeliveryUnavailable("OTP delivery is disabled")
    if channel == "email":
        if not settings.smtp_host or not settings.smtp_from:
            raise DeliveryUnavailable("Email not configured")
        msg = EmailMessage()
        msg["From"] = settings.smtp_from
        msg["To"] = contact
        msg["Subject"] = "Your KAVACH verification code"
        msg.set_content(
            f"Your KAVACH login code is {code}. It expires in five minutes. Do not share this code."
        )
        context = ssl.create_default_context()
        if settings.smtp_port == 465:
            with smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, context=context, timeout=10
            ) as s:
                if settings.smtp_user:
                    s.login(settings.smtp_user, settings.smtp_password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as s:
                s.ehlo()
                s.starttls(context=context)
                s.ehlo()
                if settings.smtp_user:
                    s.login(settings.smtp_user, settings.smtp_password)
                s.send_message(msg)
        return
    if not (
        settings.twilio_sid and settings.twilio_token and settings.twilio_service_sid
    ):
        raise DeliveryUnavailable("SMS not configured")
    url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_sid}/Messages.json"
    body = urllib.parse.urlencode(
        {
            "To": contact,
            "MessagingServiceSid": settings.twilio_service_sid,
            "Body": f"Your KAVACH verification code is {code}. Expires in 5 minutes. Do not share.",
        }
    ).encode()
    auth = base64.b64encode(
        f"{settings.twilio_sid}:{settings.twilio_token}".encode()
    ).decode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as result:
        if result.status not in (200, 201, 202):
            raise DeliveryUnavailable()
