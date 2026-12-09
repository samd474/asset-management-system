"""Run with: python manage.py test tests.test_django"""
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from assetcore.microsoft import MicrosoftError, OutcomeUnknown
from inventory import sync, tasks
from inventory.attention import checks
from inventory.models import Asset, DeviceAction, IntuneDevice, Person, SyncConflict


def user(name, role):
    account = User.objects.create_user(name, password="x")
    if role:
        account.groups.add(Group.objects.get_or_create(name=role)[0])
    return account


def device(i, **extra):
    return {"id": f"d{i}", "deviceName": f"PC-{i}", "serialNumber": f"SERIAL{i}", "operatingSystem": "Windows",
            "model": "Latitude", "lastSyncDateTime": timezone.now().strftime("%Y-%m-%dT%H:%M:%SZ"), **extra}


class Fake:
    def __init__(self, devices=(), users=(), resources=()):
        self.d, self.u, self.r = devices, users, resources

    def managed_devices(self):
        return iter(self.d)

    def users(self):
        return iter(self.u)

    def resources(self, *args):
        return iter(self.r)


class Base(APITestCase):
    def setUp(self):
        cache.clear()
        self.tech, self.admin, self.viewer = user("t", "technician"), user("a", "admin"), user("v", "viewer")
        self.person = Person.objects.create(entra_id="u1", display_name="Pat")
        self.client.force_authenticate(self.tech)

    def make(self, **extra):
        body = {"name": "Laptop", "kind": "laptop", **extra}
        reply = self.client.post("/api/assets/", body, format="json")
        self.assertEqual(reply.status_code, 201, reply.content)
        return reply.json()

    def intune(self, *devices):
        return sync.run("intune", Fake(devices))


class AccessTests(Base):
    def test_roles(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/assets/").status_code, 401)
        self.assertFalse(self.client.get("/api/me/").json()["signed_in"])
        self.client.force_authenticate(user("nobody", None))
        self.assertEqual(self.client.get("/api/assets/").status_code, 403)
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get("/api/assets/").status_code, 200)
        self.assertEqual(self.client.post("/api/assets/", {"name": "x", "kind": "laptop"}, format="json").status_code, 403)

    def test_every_list_works(self):
        self.make()
        for path in ("assets", "people", "locations", "sync-runs", "conflicts", "device-actions", "dashboard"):
            self.assertEqual(self.client.get(f"/api/{path}/").status_code, 200, path)
        for key in checks():
            self.assertEqual(self.client.get(f"/api/assets/?attention={key}").status_code, 200, key)
        self.assertEqual(self.client.get("/api/assets/?attention=bogus").status_code, 400)


class AssetTests(Base):
    def test_lifecycle_and_history(self):
        asset = self.make(serial_number=" ab 12 ")
        self.assertEqual((asset["serial_number"], asset["tag"][:3]), ("AB12", "IT-"))
        url = f"/api/assets/{asset['id']}/"
        out = lambda: self.client.post(url + "check-out/", {"person": self.person.pk}, format="json")
        self.assertEqual(out().json()["status"], "assigned")
        self.assertEqual(out().status_code, 409)
        self.assertEqual(self.client.post(url + "move/", {"status": "retired"}, format="json").status_code, 409)
        self.assertIsNone(self.client.post(url + "check-in/").json()["assigned_to"])
        self.assertEqual(out().json()["status"], "assigned")
        self.assertEqual(len(self.client.get(url + "history/").json()), 4)
        self.assertEqual(self.client.delete(url).status_code, 405)

    def test_stale_edit_is_refused(self):
        asset = self.make()
        edit = lambda **b: self.client.patch(f"/api/assets/{asset['id']}/", b, format="json")
        self.assertEqual(edit(name="A", version=1).status_code, 200)
        self.assertEqual(edit(name="B", version=1).status_code, 409)
        self.assertEqual(edit(name="B").status_code, 400)
        edit(status="active", version=2)
        self.assertEqual(Asset.objects.get().status, "in_stock")

    def test_duplicates_and_blank_serials(self):
        self.make(serial_number="S1X")
        reply = self.client.post("/api/assets/", {"name": "x", "kind": "laptop", "serial_number": "s1x"}, format="json")
        self.assertEqual(reply.status_code, 400)
        self.make(serial_number="")
        self.make(serial_number="")

    def test_disabled_person_cannot_receive(self):
        Person.objects.update(account_enabled=False)
        reply = self.client.post(f"/api/assets/{self.make()['id']}/check-out/", {"person": self.person.pk}, format="json")
        self.assertEqual(reply.status_code, 400)

    def test_export(self):
        self.make(name="=EVIL()")
        body = b"".join(self.client.get("/api/assets/export/").streaming_content).decode()
        self.assertIn("'=EVIL()", body)


class SyncTests(Base):
    def test_matches_existing_serial_and_is_repeatable(self):
        asset = self.make(serial_number="SERIAL1")
        self.assertEqual(self.intune(device(1)).counts["linked"], 1)
        self.assertEqual(self.intune(device(1)).counts["updated"], 1)
        self.assertEqual(Asset.objects.get().pk, asset["id"])

    def test_people_keep_control_of_owner(self):
        self.intune(device(1, userId="u1"))
        other = Person.objects.create(entra_id="u2", display_name="Other")
        self.intune(device(1, userId="u2"))
        asset = Asset.objects.get()
        self.assertEqual((asset.assigned_to, asset.intune.primary_user), (self.person, other))
        self.assertEqual(Asset.objects.filter(checks()["mismatch"][1]).count(), 1)

    def test_reenrolled_device_keeps_its_asset(self):
        self.intune(device(1))
        self.intune(device(1, id="new"))
        self.assertEqual(IntuneDevice.objects.get().intune_id, "new")

    def test_vanished_then_returned(self):
        self.intune(device(1), device(2))
        self.intune(device(1))
        self.assertFalse(IntuneDevice.objects.get(intune_id="d2").present)
        self.assertEqual(Asset.objects.filter(checks()["missing"][1]).count(), 1)
        self.intune(device(1), device(2))
        self.assertTrue(IntuneDevice.objects.get(intune_id="d2").present)

    def test_mass_disappearance_is_not_believed(self):
        self.intune(*[device(i) for i in range(20)])
        run = self.intune()
        self.assertEqual(run.status, "partial")
        self.assertFalse(IntuneDevice.objects.filter(present=False).exists())

    def test_failed_download_changes_nothing(self):
        self.intune(device(1))

        class Broken:
            def managed_devices(self):
                yield device(2)
                raise MicrosoftError("boom")
        self.assertEqual(sync.run("intune", Broken()).status, "failed")
        self.assertEqual(IntuneDevice.objects.filter(present=True).count(), 1)

    def test_changed_serial_raises_one_conflict(self):
        self.intune(device(1))
        for _ in range(2):
            self.intune(device(1, serialNumber="OTHER9"))
        self.assertEqual(SyncConflict.objects.count(), 1)
        self.assertEqual(Asset.objects.get().serial_number, "SERIAL1")

    def test_one_at_a_time(self):
        cache.add("sync-lock:intune", "someone")
        self.assertIsNone(self.intune(device(1)))

    def test_azure_and_people(self):
        vm = {"id": "/Sub/VM", "name": "vm", "type": "microsoft.compute/virtualmachines"}
        sync.run("azure", Fake(resources=[vm]))
        sync.run("azure", Fake(resources=[{**vm, "id": "/sub/vm"}]))
        self.assertEqual(Asset.objects.filter(source="azure").count(), 1)
        sync.run("people", Fake(users=[{"id": "u2", "displayName": "New", "accountEnabled": True}]))
        self.person.refresh_from_db()
        self.assertFalse(self.person.account_enabled)


@override_settings(INTUNE_ACTIONS_ENABLED=True)
class DeviceActionTests(Base):
    def setUp(self):
        super().setUp()
        self.intune(device(1))
        self.asset = Asset.objects.get()

    def ask(self, action="wipe", **extra):
        return self.client.post("/api/device-actions/", {"asset": self.asset.pk, "action": action, "reason": "Stolen",
                                                         "confirm": "PC-1", **extra}, format="json")

    def decide(self, who, verb="approve"):
        self.client.force_authenticate(who)
        return self.client.post(f"/api/device-actions/{DeviceAction.objects.get().pk}/{verb}/")

    def test_wipe_needs_a_second_admin(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.ask(confirm="wrong").status_code, 400)
        self.assertEqual(self.ask(reason="").status_code, 400)
        self.assertEqual(self.ask().json()["status"], "pending")
        self.assertEqual(self.ask().status_code, 409)
        self.assertEqual(self.decide(self.admin).status_code, 403)
        self.assertEqual(self.decide(self.tech).status_code, 403)
        self.assertEqual(self.decide(user("a2", "admin")).json()["status"], "approved")
        self.assertEqual(self.decide(user("a3", "admin"), "reject").status_code, 409)

    def test_off_by_default(self):
        with override_settings(INTUNE_ACTIONS_ENABLED=False):
            self.assertEqual(self.ask("sync").status_code, 403)

    @patch("inventory.sync.graph")
    def test_sent_once(self, graph):
        self.ask("sync")
        pk = DeviceAction.objects.get().pk
        tasks.send_device_action(pk)
        tasks.send_device_action(pk)
        graph.return_value.device_action.assert_called_once_with("d1", "sync")
        self.assertEqual(DeviceAction.objects.get().status, "sent")

    @patch("inventory.sync.graph")
    def test_timeout_is_reported_as_unknown(self, graph):
        graph.return_value.device_action.side_effect = OutcomeUnknown("timeout")
        self.ask("sync")
        tasks.send_device_action(DeviceAction.objects.get().pk)
        self.assertEqual(DeviceAction.objects.get().status, "unknown")

    @patch("inventory.sync.graph")
    def test_not_sent_after_reenrollment(self, graph):
        self.ask("sync")
        IntuneDevice.objects.update(intune_id="different")
        tasks.send_device_action(DeviceAction.objects.get().pk)
        graph.return_value.device_action.assert_not_called()


CLAIMS = {"oid": "o1", "tid": "tenant", "name": "Sam", "preferred_username": "s@x.com", "roles": ["Asset.Technician"]}


@override_settings(AZURE_TENANT_ID="tenant", SIGN_IN_READY=True)
@patch("inventory.auth._msal")
class SignInTests(APITestCase):
    def callback(self, msal, **claims):
        msal.return_value.initiate_auth_code_flow.return_value = {"auth_uri": "https://login.example/", "state": "s"}
        msal.return_value.acquire_token_by_auth_code_flow.return_value = {"id_token_claims": {**CLAIMS, **claims}}
        self.client.get("/auth/login")
        return self.client.get("/auth/callback?code=c&state=s")

    def test_success_and_role_change(self, msal):
        self.assertEqual(self.callback(msal).status_code, 302)
        self.assertEqual(self.client.get("/api/me/").json()["role"], "technician")
        self.callback(msal, roles=["Asset.Viewer"])
        self.assertEqual(self.client.get("/api/me/").json()["role"], "viewer")
        self.assertEqual(User.objects.count(), 1)

    def test_refusals(self, msal):
        self.assertEqual(self.callback(msal, roles=[]).status_code, 403)
        self.assertEqual(self.callback(msal, tid="other").status_code, 403)
        self.assertEqual(self.client.get("/auth/callback?code=c").status_code, 400)
        self.assertFalse(self.client.get("/api/me/").json()["signed_in"])
