"""Entra ID sign-in. The browser only ever holds an HttpOnly session cookie, never a Microsoft token."""
import logging

import msal
from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.models import Group
from django.http import HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect
from django.utils.html import escape

from .permissions import APP_ROLES

log = logging.getLogger(__name__)
BACKEND = "django.contrib.auth.backends.ModelBackend"


def _msal():
    return msal.ConfidentialClientApplication(
        settings.AZURE_CLIENT_ID,
        client_credential=settings.AZURE_CLIENT_SECRET,
        authority=f"https://login.microsoftonline.com/{settings.AZURE_TENANT_ID}",
    )


def _problem(message, status):
    return HttpResponse(f"<!doctype html><title>Sign-in problem</title><p>{escape(message)}</p>"
                        "<p><a href='/'>Back to sign-in</a></p>", status=status)


def login_start(request):
    if not settings.SIGN_IN_READY:
        return _problem("Microsoft sign-in has not been configured on this server.", 503)
    flow = _msal().initiate_auth_code_flow(scopes=[], redirect_uri=f"{settings.PUBLIC_URL}/auth/callback")
    request.session["auth_flow"] = flow  # holds state, nonce and the PKCE verifier
    return HttpResponseRedirect(flow["auth_uri"])


def login_callback(request):
    flow = request.session.pop("auth_flow", None)
    if not flow:
        return _problem("That sign-in link has expired. Please start again.", 400)
    try:
        result = _msal().acquire_token_by_auth_code_flow(flow, request.GET.dict())
    except ValueError:  # state mismatch
        return _problem("Sign-in could not be verified. Please start again.", 400)
    claims = result.get("id_token_claims")
    if not claims:
        log.warning("Sign-in failed: %s", result.get("error"))
        return _problem("Microsoft did not complete the sign-in. Please try again.", 400)
    if claims.get("tid") != settings.AZURE_TENANT_ID:
        return _problem("That account belongs to a different organization.", 403)

    roles = {APP_ROLES[r] for r in claims.get("roles", []) if r in APP_ROLES}
    if not roles:
        return _problem("Your account has no role in this app. Ask an administrator to assign you one.", 403)

    # oid is permanent; names and email addresses get reused.
    user, created = get_user_model().objects.get_or_create(username=f"entra-{claims['oid']}")
    if created:
        user.set_unusable_password()
    if not user.is_active:
        return _problem("This account has been disabled.", 403)
    user.first_name = claims.get("name", "")[:150]
    user.email = claims.get("preferred_username", "")[:254]
    user.save()
    user.groups.set([Group.objects.get_or_create(name=name)[0] for name in roles])
    login(request, user, backend=BACKEND)
    return HttpResponseRedirect("/")


def sign_out(request):
    if request.method != "POST":  # CSRF-checked, so another site can't sign people out
        return HttpResponseNotAllowed(["POST"])
    logout(request)
    return HttpResponse(status=204)
