"""Bring Entra, Intune and Azure data into the database.

Two rules keep this safe:
  * Microsoft owns the IntuneDevice / AzureResource rows. People own the Asset row.
    A sync never changes an asset's status or owner after creating it.
  * A sync never deletes. Records that vanish are flagged, and only after a full,
    plausible download (see safe_to_mark_missing).
"""
import logging
from uuid import uuid4

from azure.identity import ClientSecretCredential
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from assetcore import normalize
from assetcore.microsoft import ArmClient, GraphClient, MicrosoftError
from assetcore.reconcile import dedupe_devices, safe_to_mark_missing

from .models import (Asset, Assignment, AzureResource, IntuneDevice, Person, RunStatus, Source, Status, SyncConflict,
                     SyncRun)
from .services import audit, new_asset

log = logging.getLogger(__name__)
LOCK_SECONDS = 60 * 60
BREAKER_MESSAGE = ("{missing} of {known} known records were absent, which is too many to be believable, so none were "
                   "marked missing. Check the app's Microsoft permissions.")


def _token(scope):
    credential = ClientSecretCredential(
        settings.AZURE_TENANT_ID, settings.AZURE_CLIENT_ID, settings.AZURE_CLIENT_SECRET)
    return lambda: credential.get_token(scope).token  # azure-identity caches and renews


def graph():
    return GraphClient(_token("https://graph.microsoft.com/.default"))


def arm():
    return ArmClient(_token("https://management.azure.com/.default"))


def _assign(obj, values):
    """Set attributes; True if anything changed."""
    changed = False
    for name, value in values.items():
        if getattr(obj, name) != value:
            setattr(obj, name, value)
            changed = True
    return changed


def _conflict(key, asset, message):
    SyncConflict.objects.get_or_create(key=key[:200], defaults={"asset": asset, "message": message})


def _mark_missing(model, id_field, seen, counts, notes):
    present = list(model.objects.filter(present=True).select_related("asset"))
    missing = [row for row in present if getattr(row, id_field) not in seen]
    if not safe_to_mark_missing(len(present), len(missing)):
        notes.append(BREAKER_MESSAGE.format(missing=len(missing), known=len(present)))
        return
    for row in missing:
        with transaction.atomic():
            row.present, row.missing_since = False, timezone.now()
            row.save(update_fields=["present", "missing_since"])
            audit(row.asset, None, "no longer reported by Microsoft")
    counts["missing"] = len(missing)


# ---------------------------------------------------------------- people
def sync_people(counts, notes, client=None):
    users = [normalize.entra_user(u) for u in (client or graph()).users()]
    known = {p.entra_id: p for p in Person.objects.all()}
    for values in users:
        person = known.get(values["entra_id"])
        if person is None:
            Person.objects.create(**values)
            counts["created"] += 1
        elif _assign(person, values):
            person.save()
            counts["updated"] += 1
    seen = {u["entra_id"] for u in users}
    enabled = [p for p in known.values() if p.account_enabled]
    gone = [p for p in enabled if p.entra_id not in seen]
    if not safe_to_mark_missing(len(enabled), len(gone)):
        notes.append(BREAKER_MESSAGE.format(missing=len(gone), known=len(enabled)))
        return
    for person in gone:  # deleted from Entra
        person.account_enabled = False
        person.save(update_fields=["account_enabled"])
    counts["missing"] = len(gone)


# ---------------------------------------------------------------- Intune
TELEMETRY = ("intune_id", "entra_device_id", "device_name", "os_name", "os_version", "compliance", "owner_type",
             "is_encrypted", "storage_total", "storage_free", "enrolled_at", "last_sync_at")


@transaction.atomic
def apply_device(data, link, person):
    """Create or update one device. Returns 'created', 'linked' or 'updated'."""
    outcome, serial = "updated", data["serial"]
    if link is None:
        asset = Asset.objects.select_for_update().filter(serial_number=serial).first() if serial else None
        if asset is None:
            asset = new_asset(
                action="discovered in Intune", name=data["device_name"], kind=data["kind"], source=Source.INTUNE,
                serial_number=serial, manufacturer=data["manufacturer"], model=data["model"],
                status=Status.ASSIGNED if person else Status.IN_STOCK, assigned_to=person)
            if person:
                Assignment.objects.create(asset=asset, person=person)
            link, outcome = IntuneDevice(asset=asset), "created"
        else:
            # Same serial, new Intune ID: first enrollment, or re-enrolled after a rebuild.
            link = getattr(asset, "intune", None) or IntuneDevice(asset=asset)
            outcome = "linked"
            audit(asset, None, "linked to Intune", intune_id=[link.intune_id or None, data["intune_id"]])
    elif serial and serial != link.asset.serial_number:
        taken = Asset.objects.filter(serial_number=serial).exclude(pk=link.asset_id).first()
        if link.asset.serial_number is None and taken is None:
            # Targeted update: don't write back other, possibly stale, columns.
            Asset.objects.filter(pk=link.asset_id).update(serial_number=serial)
            audit(link.asset, None, "serial learned from Intune", serial_number=[None, serial])
        else:
            _conflict(f"serial:{data['intune_id']}:{serial}", link.asset,
                      f"Intune reports serial {serial} for {data['device_name']}, but the asset record says "
                      f"{link.asset.serial_number or 'none'}."
                      + (f" That serial already belongs to {taken.tag}." if taken else ""))
    was_missing = link.pk and not link.present
    changed = _assign(link, {name: data[name] for name in TELEMETRY}
                      | {"primary_user": person, "present": True, "missing_since": None})
    if changed or link.pk is None:
        link.save()
    if was_missing:
        audit(link.asset, None, "reported by Microsoft again")
    return outcome


def sync_intune(counts, notes, client=None):
    devices = [normalize.intune_device(d) for d in (client or graph()).managed_devices()]
    winners, ambiguous = dedupe_devices(devices)
    links = {d.intune_id: d for d in IntuneDevice.objects.select_related("asset", "primary_user")}
    people = {p.entra_id: p for p in Person.objects.all()}
    for data in winners:
        try:
            counts[apply_device(data, links.get(data["intune_id"]), people.get(data["user_id"]))] += 1
        except Exception:  # one bad record must not stop the rest
            log.exception("Could not apply Intune device %s", data["intune_id"])
            counts["errors"] += 1
    for best, other in ambiguous:
        asset = Asset.objects.filter(serial_number=best["serial"]).first()
        pair = ":".join(sorted([best["intune_id"], other["intune_id"]]))
        _conflict(f"duplicate:{pair}", asset,
                  f"Two active Intune devices share serial {best['serial']}: {best['device_name']} and "
                  f"{other['device_name']}. Using {best['device_name']}, which checked in last.")
    _mark_missing(IntuneDevice, "intune_id", {d["intune_id"] for d in devices}, counts, notes)


# ---------------------------------------------------------------- Azure
RESOURCE = ("key", "resource_id", "resource_type", "subscription_id", "resource_group", "region", "sku", "tags")


@transaction.atomic
def apply_resource(data, link):
    outcome = "updated"
    if link is None:
        asset = new_asset(action="discovered in Azure", name=data["name"], kind=data["kind"], source=Source.AZURE,
                          status=Status.ACTIVE, manufacturer="Microsoft Azure", model=data["sku"])
        link, outcome = AzureResource(asset=asset), "created"
    was_missing = link.pk and not link.present
    changed = _assign(link, {name: data[name] for name in RESOURCE} | {"present": True, "missing_since": None})
    if changed or link.pk is None:
        link.save()
    if was_missing:
        audit(link.asset, None, "reported by Microsoft again")
    return outcome


def sync_azure(counts, notes, client=None):
    raw = (client or arm()).resources(settings.AZURE_SUBSCRIPTION_IDS, settings.AZURE_RESOURCE_TYPES)
    resources = {r["key"]: r for r in map(normalize.azure_resource, raw)}
    links = {r.key: r for r in AzureResource.objects.select_related("asset")}
    for key, data in resources.items():
        try:
            counts[apply_resource(data, links.get(key))] += 1
        except Exception:
            log.exception("Could not apply Azure resource %s", data["resource_id"])
            counts["errors"] += 1
    _mark_missing(AzureResource, "key", set(resources), counts, notes)


SYNCS = {"people": sync_people, "intune": sync_intune, "azure": sync_azure}


def run(source, client=None):
    """Run one sync. Returns the SyncRun, or None if that sync is already running."""
    lock, owner = f"sync-lock:{source}", uuid4().hex
    if not cache.add(lock, owner, LOCK_SECONDS):
        return None
    try:
        # Holding the lock means any row still 'running' was left by a crash.
        SyncRun.objects.filter(source=source, status=RunStatus.RUNNING).update(
            status=RunStatus.FAILED, finished_at=timezone.now(), message="Interrupted")
        record = SyncRun.objects.create(source=source)
        counts = {"created": 0, "linked": 0, "updated": 0, "missing": 0, "errors": 0}
        notes = []
        try:
            SYNCS[source](counts, notes, client)
            record.status = RunStatus.PARTIAL if counts["errors"] or notes else RunStatus.SUCCEEDED
        except MicrosoftError as exc:
            record.status, notes = RunStatus.FAILED, [str(exc)]
        except Exception as exc:
            log.exception("%s sync failed", source)
            # Sign-in errors from azure-identity land here and their text is useful; it holds no secrets.
            detail = str(exc)[:500] if type(exc).__module__.startswith("azure.") else "See the worker log."
            record.status, notes = RunStatus.FAILED, [f"{type(exc).__name__}: {detail}"]
        record.counts, record.message, record.finished_at = counts, " ".join(notes), timezone.now()
        record.save()
        return record
    finally:
        if cache.get(lock) == owner:
            cache.delete(lock)
