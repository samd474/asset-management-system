from celery import shared_task
from django.conf import settings

from assetcore.microsoft import MicrosoftError, OutcomeUnknown

from . import sync
from .models import ActionStatus, DeviceAction
from .services import audit


@shared_task
def sync_one(source):
    sync.run(source)


@shared_task
def sync_all():
    sync.run("people")  # first, so devices can be tied to their users
    sync.run("intune")
    if settings.AZURE_SUBSCRIPTION_IDS:
        sync.run("azure")


@shared_task
def send_device_action(action_id):
    """Send at most once: the conditional update lets only one worker through, and nothing retries."""
    claimed = DeviceAction.objects.filter(pk=action_id, status=ActionStatus.APPROVED).update(status=ActionStatus.SENDING)
    if not claimed:
        return
    record = DeviceAction.objects.select_related("asset__intune").get(pk=action_id)
    device = getattr(record.asset, "intune", None)
    if not settings.INTUNE_ACTIONS_ENABLED:
        record.status, record.message = ActionStatus.FAILED, "Device actions were turned off before this was sent."
    elif device is None or not device.present or device.intune_id != record.intune_id:
        record.status, record.message = ActionStatus.FAILED, "The device was re-enrolled or removed after this was requested."
    else:
        # If the worker dies mid-call this is what people should see.
        record.status, record.message = ActionStatus.UNKNOWN, "No answer recorded. Check the device in Intune before trying again."
        record.save()
        try:
            sync.graph().device_action(record.intune_id, record.action)
            record.status, record.message = ActionStatus.SENT, ""
        except OutcomeUnknown as exc:
            record.message = f"{exc}. It may have worked: check the device in Intune before trying again."
        except MicrosoftError as exc:
            record.status, record.message = ActionStatus.FAILED, str(exc)
        except Exception as exc:  # e.g. could not get a token, so nothing was sent
            record.status, record.message = ActionStatus.FAILED, f"Not sent: {type(exc).__name__}"
    record.save()
    audit(record.asset, None, f"{record.action} {record.status}", message=record.message)
