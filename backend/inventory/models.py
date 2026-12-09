from django.conf import settings
from django.db import models
from django.db.models import Q

# SQL Server notes: nullable unique columns become filtered unique indexes under
# mssql-django, so several NULL serials are allowed.


class Status(models.TextChoices):
    ORDERED = "ordered", "Ordered"
    IN_STOCK = "in_stock", "In stock"
    ASSIGNED = "assigned", "Assigned"
    ACTIVE = "active", "Active"
    IN_REPAIR = "in_repair", "In repair"
    LOST = "lost", "Lost"
    RETIRED = "retired", "Retired"
    DISPOSED = "disposed", "Disposed"


class Kind(models.TextChoices):
    LAPTOP = "laptop", "Laptop"
    DESKTOP = "desktop", "Desktop"
    MOBILE = "mobile", "Phone"
    TABLET = "tablet", "Tablet"
    SERVER = "server", "Server"
    NETWORK = "network", "Network device"
    PERIPHERAL = "peripheral", "Peripheral"
    VIRTUAL_MACHINE = "virtual_machine", "Virtual machine"
    CLOUD_RESOURCE = "cloud_resource", "Cloud resource"
    OTHER = "other", "Other"


class Source(models.TextChoices):
    MANUAL = "manual", "Manual"
    PEOPLE = "people", "Entra users"
    INTUNE = "intune", "Intune"
    AZURE = "azure", "Azure"


class RunStatus(models.TextChoices):
    RUNNING = "running", "Running"
    SUCCEEDED = "succeeded", "Succeeded"
    PARTIAL = "partial", "Partial"
    FAILED = "failed", "Failed"


class ActionName(models.TextChoices):
    SYNC = "sync", "Sync"
    REBOOT = "reboot", "Restart"
    LOCK = "lock", "Lock"
    RETIRE = "retire", "Retire"
    WIPE = "wipe", "Wipe"


class ActionStatus(models.TextChoices):
    PENDING = "pending", "Waiting for approval"
    APPROVED = "approved", "Approved"
    SENDING = "sending", "Sending"
    SENT = "sent", "Sent to Intune"
    FAILED = "failed", "Failed"
    UNKNOWN = "unknown", "Outcome unknown"
    REJECTED = "rejected", "Rejected"


class Location(models.Model):
    name = models.CharField(max_length=128, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Person(models.Model):
    entra_id = models.CharField(max_length=64, unique=True)
    display_name = models.CharField(max_length=255, db_index=True)
    upn = models.CharField(max_length=255, blank=True)
    email = models.CharField(max_length=255, blank=True)
    department = models.CharField(max_length=128, blank=True)
    job_title = models.CharField(max_length=128, blank=True)
    account_enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["display_name", "id"]
        verbose_name_plural = "people"

    def __str__(self):
        return self.display_name


class Asset(models.Model):
    tag = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=32, choices=Kind.choices)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.IN_STOCK, db_index=True)
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.MANUAL)
    serial_number = models.CharField(max_length=128, null=True, blank=True, unique=True)
    manufacturer = models.CharField(max_length=128, blank=True)
    model = models.CharField(max_length=128, blank=True)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, null=True, blank=True)
    assigned_to = models.ForeignKey(Person, on_delete=models.PROTECT, null=True, blank=True, related_name="assets")
    purchase_date = models.DateField(null=True, blank=True)
    cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    po_number = models.CharField(max_length=64, blank=True)
    warranty_end = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.tag} {self.name}"


class IntuneDevice(models.Model):
    asset = models.OneToOneField(Asset, on_delete=models.PROTECT, related_name="intune")
    intune_id = models.CharField(max_length=64, unique=True)
    entra_device_id = models.CharField(max_length=64, blank=True)
    device_name = models.CharField(max_length=255)
    primary_user = models.ForeignKey(Person, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    os_name = models.CharField(max_length=64, blank=True)
    os_version = models.CharField(max_length=64, blank=True)
    compliance = models.CharField(max_length=32, default="unknown")
    owner_type = models.CharField(max_length=32, blank=True)
    is_encrypted = models.BooleanField(null=True)
    storage_total = models.BigIntegerField(null=True)
    storage_free = models.BigIntegerField(null=True)
    enrolled_at = models.DateTimeField(null=True)
    last_sync_at = models.DateTimeField(null=True)
    present = models.BooleanField(default=True)
    missing_since = models.DateTimeField(null=True)


class AzureResource(models.Model):
    asset = models.OneToOneField(Asset, on_delete=models.PROTECT, related_name="azure")
    key = models.CharField(max_length=64, unique=True)
    resource_id = models.TextField()
    resource_type = models.CharField(max_length=255)
    subscription_id = models.CharField(max_length=64)
    resource_group = models.CharField(max_length=128, blank=True)
    region = models.CharField(max_length=64, blank=True)
    sku = models.CharField(max_length=128, blank=True)
    tags = models.JSONField(default=dict)
    present = models.BooleanField(default=True)
    missing_since = models.DateTimeField(null=True)


class Assignment(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name="assignments")
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="assignments")
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["asset"], condition=Q(ended_at__isnull=True), name="one_open_assignment"),
        ]


class AuditEvent(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    action = models.CharField(max_length=64)
    changes = models.JSONField(default=dict)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class SyncRun(models.Model):
    source = models.CharField(max_length=16, choices=Source.choices)
    status = models.CharField(max_length=16, choices=RunStatus.choices, default=RunStatus.RUNNING)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)
    counts = models.JSONField(default=dict)
    message = models.TextField(blank=True)

    class Meta:
        ordering = ["-id"]


class SyncConflict(models.Model):
    key = models.CharField(max_length=200, unique=True)
    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, null=True, related_name="conflicts")
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)

    class Meta:
        ordering = ["-id"]


class DeviceAction(models.Model):
    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name="device_actions")
    intune_id = models.CharField(max_length=64)
    action = models.CharField(max_length=16, choices=ActionName.choices)
    status = models.CharField(max_length=16, choices=ActionStatus.choices, default=ActionStatus.PENDING)
    reason = models.CharField(max_length=500, blank=True)
    message = models.TextField(blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]
