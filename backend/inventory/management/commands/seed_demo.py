"""Fill an empty database with sample data by pushing fake Microsoft responses through the real sync."""
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from inventory import sync
from inventory.models import Asset, Location, Status
from inventory.services import create_asset


class FakeMicrosoft:
    def users(self):
        for i, (name, dept) in enumerate([("Priya Raman", "Finance"), ("Marcus Bell", "Sales"), ("Elena Ortiz", "IT"),
                                          ("Tom Whitaker", "Operations"), ("Aisha Khan", "HR")]):
            mail = name.lower().replace(" ", ".") + "@example.com"
            yield {"id": f"demo-user-{i}", "displayName": name, "userPrincipalName": mail, "mail": mail,
                   "department": dept, "accountEnabled": i != 3}

    def managed_devices(self):
        models = [("Dell", "Latitude 7450", "Windows"), ("Lenovo", "ThinkPad T14", "Windows"),
                  ("Apple", "MacBook Pro", "macOS"), ("Apple", "iPhone 16", "iOS"), ("Dell", "OptiPlex 7020", "Windows")]
        for i in range(25):
            maker, model, os_name = models[i % 5]
            seen = timezone.now() - timedelta(days=45 if i % 9 == 0 else 1, hours=i)
            yield {"id": f"demo-device-{i}", "deviceName": f"DEMO-{i:03d}", "serialNumber": f"DEMO{i:05d}X",
                   "manufacturer": maker, "model": model, "operatingSystem": os_name, "osVersion": "demo",
                   "complianceState": "noncompliant" if i % 7 == 0 else "compliant", "isEncrypted": i % 6 != 0,
                   "lastSyncDateTime": seen.strftime("%Y-%m-%dT%H:%M:%SZ"), "userId": f"demo-user-{i % 8}"}

    def resources(self, subscriptions, types):
        for i in range(4):
            yield {"id": f"/subscriptions/demo/resourceGroups/rg/providers/Microsoft.Compute/virtualMachines/vm{i}",
                   "name": f"demo-vm-{i}", "type": "microsoft.compute/virtualmachines", "location": "eastus",
                   "resourceGroup": "rg", "subscriptionId": "demo",
                   "properties": {"hardwareProfile": {"vmSize": "Standard_D2s_v5"}}}


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args, **options):
        if Asset.objects.exists():
            raise CommandError("The database already has assets; refusing to mix demo data in.")
        fake = FakeMicrosoft()
        for source in ("people", "intune", "azure"):
            run = sync.run(source, client=fake)
            self.stdout.write(f"{source}: {run.status} {run.counts} {run.message}")
        with transaction.atomic():
            office, _ = Location.objects.get_or_create(name="Head office")
            create_asset(None, name="Core switch", kind="network", status=Status.ACTIVE, manufacturer="Cisco",
                         model="CBS220-24T", location=office)
