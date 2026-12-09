"""Every change a person makes to an asset goes through here: locked, checked and audited."""
import logging
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from assetcore import lifecycle

from .models import ActionStatus, Asset, Assignment, AuditEvent, DeviceAction, Source, Status
from .permissions import has_role

log = logging.getLogger(__name__)
DESTRUCTIVE = {"retire", "wipe"}


class Conflict(APIException):
    status_code = 409
    default_detail = "Someone else changed this record. Reload and try again."


def audit(asset, actor, action, **changes):
    return AuditEvent.objects.create(asset=asset, actor=actor, action=action, changes=changes)


def _lock(asset_id):
    return Asset.objects.select_for_update().get(pk=asset_id)


def _save(asset):
    asset.version += 1
    asset.save()


def new_asset(actor=None, action="created", **fields):
    """Call inside a transaction."""
    tag = fields.pop("tag", "") or ""
    asset = Asset.objects.create(tag=tag or f"tmp-{uuid4()}", **fields)
    if not tag:
        asset.tag = f"IT-{asset.pk:06d}"
        asset.save(update_fields=["tag"])
    audit(asset, actor, action)
    return asset


@transaction.atomic
def create_asset(actor, **fields):
    return new_asset(actor, source=Source.MANUAL, **fields)


@transaction.atomic
def update_asset(asset_id, actor, version, fields):
    asset = _lock(asset_id)
    if asset.version != version:
        raise Conflict()
    changes = {}
    for name, value in fields.items():
        before = getattr(asset, name)
        if before != value:
            changes[name] = [None if before is None else str(before), None if value is None else str(value)]
            setattr(asset, name, value)
    if changes:
        _save(asset)
        audit(asset, actor, "edited", **changes)
    return asset


@transaction.atomic
def check_out(asset_id, actor, person):
    asset = _lock(asset_id)
    if asset.status != Status.IN_STOCK:
        raise Conflict(f"Only in-stock assets can be checked out. This one is {asset.get_status_display().lower()}.")
    if not person.account_enabled:
        raise ValidationError({"person": f"{person.display_name}'s account is disabled."})
    asset.status, asset.assigned_to = Status.ASSIGNED, person
    _save(asset)
    Assignment.objects.create(asset=asset, person=person)
    audit(asset, actor, "checked out", person=person.display_name)
    return asset


def _end_assignment(asset):
    Assignment.objects.filter(asset=asset, ended_at__isnull=True).update(ended_at=timezone.now())
    previous, asset.assigned_to = asset.assigned_to, None
    return previous.display_name if previous else None


@transaction.atomic
def check_in(asset_id, actor):
    asset = _lock(asset_id)
    if asset.status != Status.ASSIGNED:
        raise Conflict("This asset is not checked out.")
    person = _end_assignment(asset)
    asset.status = Status.IN_STOCK
    _save(asset)
    audit(asset, actor, "checked in", person=person)
    return asset


@transaction.atomic
def move(asset_id, actor, target):
    asset = _lock(asset_id)
    if not lifecycle.can_move(asset.status, target):
        raise Conflict(f"An asset can't go from {asset.status} to {target}.")
    before = asset.status
    changes = {"status": [before, target]}
    if before == Status.ASSIGNED:
        changes["person"] = _end_assignment(asset)
    asset.status = target
    _save(asset)
    audit(asset, actor, "status changed", **changes)
    return asset


def _dispatch(action_id):
    from .tasks import send_device_action

    def send():
        try:
            send_device_action.delay(action_id)
        except Exception:  # queue unreachable: say so, rather than leave it "approved" forever
            log.exception("Could not queue device action %s", action_id)
            DeviceAction.objects.filter(pk=action_id, status=ActionStatus.APPROVED).update(
                status=ActionStatus.FAILED, message="Not sent: the job queue is unavailable.")

    transaction.on_commit(send)


@transaction.atomic
def request_action(actor, asset, action, reason, confirm):
    if not settings.INTUNE_ACTIONS_ENABLED:
        raise PermissionDenied("Device actions are turned off on this server.")
    asset = _lock(asset.pk)
    device = getattr(asset, "intune", None)
    if device is None or not device.present:
        raise ValidationError("This asset is not currently managed by Intune.")
    destructive = action in DESTRUCTIVE
    if destructive:
        if confirm != device.device_name:
            raise ValidationError({"confirm": "Type the device name exactly to confirm."})
        if not reason.strip():
            raise ValidationError({"reason": "A reason is required."})
    busy = [ActionStatus.PENDING, ActionStatus.APPROVED, ActionStatus.SENDING]
    if DeviceAction.objects.filter(asset=asset, action=action, status__in=busy).exists():
        raise Conflict("That action is already in progress for this device.")
    record = DeviceAction.objects.create(
        asset=asset, intune_id=device.intune_id, action=action, reason=reason, requested_by=actor,
        status=ActionStatus.PENDING if destructive else ActionStatus.APPROVED)
    audit(asset, actor, f"{action} requested", reason=reason)
    if not destructive:
        _dispatch(record.pk)
    return record


@transaction.atomic
def decide_action(action_id, actor, approve):
    record = DeviceAction.objects.select_for_update().get(pk=action_id)
    if record.status != ActionStatus.PENDING:
        raise Conflict("This request has already been decided.")
    if approve and not settings.INTUNE_ACTIONS_ENABLED:
        raise PermissionDenied("Device actions are turned off on this server.")
    if not has_role(actor, "admin") or (approve and record.requested_by_id == actor.pk):
        raise PermissionDenied("A different administrator has to approve this.")
    record.status = ActionStatus.APPROVED if approve else ActionStatus.REJECTED
    record.decided_by = actor
    record.save()
    audit(record.asset, actor, f"{record.action} {record.status}")
    if approve:
        _dispatch(record.pk)
    return record
