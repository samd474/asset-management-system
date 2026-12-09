"""The things worth chasing. Each is one filter, used for both the dashboard count and the asset list."""
from datetime import timedelta

from django.db.models import F, Q
from django.utils import timezone

from .models import Status

GONE = [Status.RETIRED, Status.DISPOSED]


def checks():
    now, today = timezone.now(), timezone.localdate()
    live = ~Q(status__in=GONE)
    return {
        "leaver": ("Assigned to someone who has left", Q(assigned_to__account_enabled=False)),
        "noncompliant": ("Not compliant in Intune", Q(intune__present=True, intune__compliance="noncompliant")),
        "unencrypted": ("Computer without disk encryption", Q(intune__present=True, intune__is_encrypted=False)
                        & (Q(intune__os_name__istartswith="windows") | Q(intune__os_name__istartswith="mac"))),
        "stale": ("No check-in for 30 days", Q(intune__present=True, intune__last_sync_at__lt=now - timedelta(days=30))),
        "mismatch": ("Used by someone other than its owner", Q(
            assigned_to__isnull=False, intune__present=True, intune__primary_user__isnull=False)
            & ~Q(assigned_to=F("intune__primary_user"))),
        "retired_managed": ("Retired but still in Intune", Q(status__in=GONE, intune__present=True)),
        "missing": ("Gone from Intune or Azure", live & (Q(intune__present=False) | Q(azure__present=False))),
        "warranty": ("Warranty ends within 60 days", live & Q(
            warranty_end__gte=today, warranty_end__lte=today + timedelta(days=60))),
    }
