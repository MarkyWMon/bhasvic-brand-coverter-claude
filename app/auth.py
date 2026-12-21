"""Sign-in. The app never handles passwords: it sits behind an identity proxy
(e.g. oauth2-proxy with Microsoft Entra ID, or Azure App Service Easy Auth) that
passes the signed-in email in a header. Only ALLOWED_DOMAIN accounts get in."""
import os

from fastapi import HTTPException, Request

MODE = os.environ.get("AUTH_MODE", "header")          # header | dev
ALLOWED_DOMAIN = os.environ.get("ALLOWED_DOMAIN", "bhasvic.ac.uk").lower()
HEADERS = [h.strip().lower() for h in os.environ.get(
    "AUTH_HEADERS", "x-forwarded-email,x-auth-request-email,x-ms-client-principal-name").split(",")]


def current_user(request: Request) -> str:
    if MODE == "dev":
        return os.environ.get("DEV_USER", f"dev@{ALLOWED_DOMAIN}").lower()
    email = next((request.headers.get(h) for h in HEADERS if request.headers.get(h)), None)
    if not email:
        raise HTTPException(401, "Please sign in with your college Microsoft account.")
    email = email.strip().lower()
    if not email.endswith("@" + ALLOWED_DOMAIN):
        raise HTTPException(403, f"Only {ALLOWED_DOMAIN} accounts can use this app.")
    return email
