from datetime import datetime, timedelta, timezone

import pytest
import requests

from assetcore import lifecycle, normalize, reconcile
from assetcore.microsoft import ArmClient, GraphClient, MicrosoftError, OutcomeUnknown

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


class Reply:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self.body, self.headers = status, body, headers or {}
        self.content = b"" if body is None else b"x"

    def json(self):
        if self.body is None:
            raise ValueError
        return self.body


class Session:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def make(cls, *replies):
    slept = []
    session = Session(*replies)
    return cls(lambda: "tok", session=session, sleep=slept.append), session, slept


def device(id, serial="ABC", days=0):
    return {"intune_id": id, "serial": serial, "last_sync_at": NOW - timedelta(days=days)}


@pytest.mark.parametrize("raw", [None, "", "Default string", "To be filled by O.E.M.", "0000000", "System Serial Number"])
def test_junk_serials_never_match(raw):
    assert normalize.clean_serial(raw) is None


def test_serial_is_canonical():
    assert normalize.clean_serial(" 5cg 12ab ") == "5CG12AB"


def test_times():
    assert normalize.parse_time("0001-01-01T00:00:00Z") is None
    assert normalize.parse_time("nonsense") is None
    assert normalize.parse_time("2026-01-02T03:04:05.1234567Z").microsecond == 123456


def test_device_with_almost_no_data():
    d = normalize.intune_device({"id": "x"})
    assert d["device_name"] == "x" and d["serial"] is None and d["compliance"] == "unknown"


@pytest.mark.parametrize("os,model,kind", [("iOS", "iPhone 15", "mobile"), ("iPadOS", "", "tablet"), ("iOS", "iPad Pro", "tablet"),
    ("Windows", "OptiPlex 7010", "desktop"), ("Windows", "Latitude", "laptop"), ("Windows", "Virtual Machine", "virtual_machine")])
def test_kind(os, model, kind):
    assert normalize.device_kind(os, model) == kind


def test_resource_key_ignores_case():
    assert normalize.resource_key("/Subs/A/") == normalize.resource_key("/subs/a")


def test_azure_vm_size_and_null_fields():
    r = normalize.azure_resource({"id": "/a", "type": "Microsoft.Compute/virtualMachines", "sku": None, "tags": None,
                                  "properties": {"hardwareProfile": {"vmSize": "D2s"}}})
    assert (r["sku"], r["kind"], r["tags"]) == ("D2s", "virtual_machine", {})


def test_reimaged_device_newest_wins():
    winners, ambiguous = reconcile.dedupe_devices([device("old", days=90), device("new")])
    assert [w["intune_id"] for w in winners] == ["new"] and ambiguous == []


def test_two_live_devices_sharing_a_serial_are_flagged():
    _, ambiguous = reconcile.dedupe_devices([device("a", days=1), device("b")])
    assert [(x["intune_id"], y["intune_id"]) for x, y in ambiguous] == [("b", "a")]


def test_devices_without_serial_stay_separate():
    winners, _ = reconcile.dedupe_devices([device("a", None), device("b", None)])
    assert len(winners) == 2


@pytest.mark.parametrize("known,missing,ok", [(100, 30, True), (100, 31, False), (5, 5, True), (500, 500, False)])
def test_breaker(known, missing, ok):
    assert reconcile.safe_to_mark_missing(known, missing) is ok


def test_csv_formula_is_defused():
    assert reconcile.csv_safe("=cmd()") == "'=cmd()" and reconcile.csv_safe(None) == "" and reconcile.csv_safe("ok") == "ok"


def test_lifecycle():
    assert not lifecycle.can_move("in_stock", "assigned")
    assert not lifecycle.can_move("assigned", "retired")
    assert lifecycle.allowed("disposed") == []
    targets = set().union(*lifecycle.TRANSITIONS.values())
    assert targets <= set(lifecycle.TRANSITIONS)


def test_paging_follows_links():
    c, s, _ = make(GraphClient, Reply(body={"value": [1], "@odata.nextLink": "https://graph.microsoft.com/v1.0/n"}), Reply(body={"value": [2]}))
    assert list(c.users()) == [1, 2]
    assert s.calls[1][1] == "https://graph.microsoft.com/v1.0/n"


def test_token_never_sent_to_another_host():
    c, s, _ = make(GraphClient, Reply(body={"value": [], "@odata.nextLink": "https://evil.example/n"}))
    with pytest.raises(MicrosoftError, match="unexpected host"):
        list(c.users())
    assert len(s.calls) == 1


def test_throttling_honours_retry_after():
    c, _, slept = make(GraphClient, Reply(429, headers={"Retry-After": "7"}), Reply(body={"value": []}))
    list(c.users())
    assert slept == [7]


def test_paging_loop_stops():
    page = {"value": [], "@odata.nextLink": "https://graph.microsoft.com/v1.0/n"}
    c, *_ = make(GraphClient, Reply(body=page), Reply(body=page))
    with pytest.raises(MicrosoftError, match="loop"):
        list(c.users())


def test_permission_error_is_not_retried():
    c, s, _ = make(GraphClient, Reply(403, {"error": {"code": "Forbidden", "message": "no"}}))
    with pytest.raises(MicrosoftError, match="403 Forbidden: no"):
        list(c.users())
    assert len(s.calls) == 1


@pytest.mark.parametrize("reply", [requests.Timeout(), Reply(503), Reply(500)])
def test_wipe_is_sent_exactly_once(reply):
    c, s, _ = make(GraphClient, reply)
    with pytest.raises(OutcomeUnknown):
        c.device_action("id", "wipe")
    assert len(s.calls) == 1


def test_rejected_action_is_a_definite_failure():
    c, *_ = make(GraphClient, Reply(404))
    with pytest.raises(MicrosoftError) as e:
        c.device_action("id", "sync")
    assert not isinstance(e.value, OutcomeUnknown)


def test_action_success_has_no_body():
    c, s, _ = make(GraphClient, Reply(204))
    c.device_action("id", "lock")
    assert s.calls[0][1].endswith("/managedDevices/id/remoteLock")


def test_azure_paging():
    c, s, _ = make(ArmClient, Reply(body={"data": [1], "$skipToken": "t"}), Reply(503), Reply(body={"data": [2]}))
    assert list(c.resources(["s"], ["a/b"])) == [1, 2]
    assert s.calls[-1][2]["json"]["options"]["$skipToken"] == "t"


def test_azure_needs_subscriptions():
    c, *_ = make(ArmClient)
    with pytest.raises(MicrosoftError):
        list(c.resources([], ["a/b"]))
