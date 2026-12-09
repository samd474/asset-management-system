from django.conf import settings
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    initial = True

    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.CreateModel(
            name="Location",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=128, unique=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="Person",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("entra_id", models.CharField(max_length=64, unique=True)),
                ("display_name", models.CharField(max_length=255, db_index=True)),
                ("upn", models.CharField(max_length=255, blank=True)),
                ("email", models.CharField(max_length=255, blank=True)),
                ("department", models.CharField(max_length=128, blank=True)),
                ("job_title", models.CharField(max_length=128, blank=True)),
                ("account_enabled", models.BooleanField(default=True)),
            ],
            options={"ordering": ["display_name", "id"], "verbose_name_plural": "people"},
        ),
        migrations.CreateModel(
            name="Asset",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tag", models.CharField(max_length=64, unique=True)),
                ("name", models.CharField(max_length=255)),
                (
                    "kind",
                    models.CharField(
                        max_length=32,
                        choices=[
                            ("laptop", "Laptop"),
                            ("desktop", "Desktop"),
                            ("mobile", "Phone"),
                            ("tablet", "Tablet"),
                            ("server", "Server"),
                            ("network", "Network device"),
                            ("peripheral", "Peripheral"),
                            ("virtual_machine", "Virtual machine"),
                            ("cloud_resource", "Cloud resource"),
                            ("other", "Other"),
                        ],
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        max_length=32,
                        choices=[
                            ("ordered", "Ordered"),
                            ("in_stock", "In stock"),
                            ("assigned", "Assigned"),
                            ("active", "Active"),
                            ("in_repair", "In repair"),
                            ("lost", "Lost"),
                            ("retired", "Retired"),
                            ("disposed", "Disposed"),
                        ],
                        default="in_stock",
                        db_index=True,
                    ),
                ),
                (
                    "source",
                    models.CharField(
                        max_length=16,
                        choices=[
                            ("manual", "Manual"),
                            ("people", "Entra users"),
                            ("intune", "Intune"),
                            ("azure", "Azure"),
                        ],
                        default="manual",
                    ),
                ),
                ("serial_number", models.CharField(max_length=128, null=True, blank=True, unique=True)),
                ("manufacturer", models.CharField(max_length=128, blank=True)),
                ("model", models.CharField(max_length=128, blank=True)),
                (
                    "location",
                    models.ForeignKey(on_delete=models.PROTECT, null=True, blank=True, to="inventory.location"),
                ),
                (
                    "assigned_to",
                    models.ForeignKey(
                        on_delete=models.PROTECT, null=True, blank=True, related_name="assets", to="inventory.person"
                    ),
                ),
                ("purchase_date", models.DateField(null=True, blank=True)),
                ("cost", models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)),
                ("po_number", models.CharField(max_length=64, blank=True)),
                ("warranty_end", models.DateField(null=True, blank=True)),
                ("notes", models.TextField(blank=True)),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["-id"]},
        ),
        migrations.CreateModel(
            name="IntuneDevice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("asset", models.OneToOneField(on_delete=models.PROTECT, related_name="intune", to="inventory.asset")),
                ("intune_id", models.CharField(max_length=64, unique=True)),
                ("entra_device_id", models.CharField(max_length=64, blank=True)),
                ("device_name", models.CharField(max_length=255)),
                (
                    "primary_user",
                    models.ForeignKey(
                        on_delete=models.PROTECT, null=True, blank=True, related_name="+", to="inventory.person"
                    ),
                ),
                ("os_name", models.CharField(max_length=64, blank=True)),
                ("os_version", models.CharField(max_length=64, blank=True)),
                ("compliance", models.CharField(max_length=32, default="unknown")),
                ("owner_type", models.CharField(max_length=32, blank=True)),
                ("is_encrypted", models.BooleanField(null=True)),
                ("storage_total", models.BigIntegerField(null=True)),
                ("storage_free", models.BigIntegerField(null=True)),
                ("enrolled_at", models.DateTimeField(null=True)),
                ("last_sync_at", models.DateTimeField(null=True)),
                ("present", models.BooleanField(default=True)),
                ("missing_since", models.DateTimeField(null=True)),
            ],
        ),
        migrations.CreateModel(
            name="AzureResource",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("asset", models.OneToOneField(on_delete=models.PROTECT, related_name="azure", to="inventory.asset")),
                ("key", models.CharField(max_length=64, unique=True)),
                ("resource_id", models.TextField()),
                ("resource_type", models.CharField(max_length=255)),
                ("subscription_id", models.CharField(max_length=64)),
                ("resource_group", models.CharField(max_length=128, blank=True)),
                ("region", models.CharField(max_length=64, blank=True)),
                ("sku", models.CharField(max_length=128, blank=True)),
                ("tags", models.JSONField(default=dict)),
                ("present", models.BooleanField(default=True)),
                ("missing_since", models.DateTimeField(null=True)),
            ],
        ),
        migrations.CreateModel(
            name="Assignment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "asset",
                    models.ForeignKey(on_delete=models.PROTECT, related_name="assignments", to="inventory.asset"),
                ),
                (
                    "person",
                    models.ForeignKey(on_delete=models.PROTECT, related_name="assignments", to="inventory.person"),
                ),
                ("started_at", models.DateTimeField(auto_now_add=True)),
                ("ended_at", models.DateTimeField(null=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=["asset"], condition=Q(ended_at__isnull=True), name="one_open_assignment"
                    )
                ]
            },
        ),
        migrations.CreateModel(
            name="AuditEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("asset", models.ForeignKey(on_delete=models.PROTECT, related_name="events", to="inventory.asset")),
                ("actor", models.ForeignKey(on_delete=models.PROTECT, null=True, to=settings.AUTH_USER_MODEL)),
                ("action", models.CharField(max_length=64)),
                ("changes", models.JSONField(default=dict)),
                ("at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["-id"]},
        ),
        migrations.CreateModel(
            name="SyncRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "source",
                    models.CharField(
                        max_length=16,
                        choices=[
                            ("manual", "Manual"),
                            ("people", "Entra users"),
                            ("intune", "Intune"),
                            ("azure", "Azure"),
                        ],
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        max_length=16,
                        choices=[
                            ("running", "Running"),
                            ("succeeded", "Succeeded"),
                            ("partial", "Partial"),
                            ("failed", "Failed"),
                        ],
                        default="running",
                    ),
                ),
                ("started_at", models.DateTimeField(auto_now_add=True)),
                ("finished_at", models.DateTimeField(null=True)),
                ("counts", models.JSONField(default=dict)),
                ("message", models.TextField(blank=True)),
            ],
            options={"ordering": ["-id"]},
        ),
        migrations.CreateModel(
            name="SyncConflict",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(max_length=200, unique=True)),
                (
                    "asset",
                    models.ForeignKey(
                        on_delete=models.PROTECT, null=True, related_name="conflicts", to="inventory.asset"
                    ),
                ),
                ("message", models.TextField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("resolved_at", models.DateTimeField(null=True)),
                ("resolved_by", models.ForeignKey(on_delete=models.PROTECT, null=True, to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-id"]},
        ),
        migrations.CreateModel(
            name="DeviceAction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "asset",
                    models.ForeignKey(on_delete=models.PROTECT, related_name="device_actions", to="inventory.asset"),
                ),
                ("intune_id", models.CharField(max_length=64)),
                (
                    "action",
                    models.CharField(
                        max_length=16,
                        choices=[
                            ("sync", "Sync"),
                            ("reboot", "Restart"),
                            ("lock", "Lock"),
                            ("retire", "Retire"),
                            ("wipe", "Wipe"),
                        ],
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        max_length=16,
                        choices=[
                            ("pending", "Waiting for approval"),
                            ("approved", "Approved"),
                            ("sending", "Sending"),
                            ("sent", "Sent to Intune"),
                            ("failed", "Failed"),
                            ("unknown", "Outcome unknown"),
                            ("rejected", "Rejected"),
                        ],
                        default="pending",
                    ),
                ),
                ("reason", models.CharField(max_length=500, blank=True)),
                ("message", models.TextField(blank=True)),
                (
                    "requested_by",
                    models.ForeignKey(on_delete=models.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL),
                ),
                (
                    "decided_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT, null=True, related_name="+", to=settings.AUTH_USER_MODEL
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["-id"]},
        ),
    ]
