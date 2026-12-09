"""Small clients for Microsoft Graph and Azure Resource Graph.

A client takes get_token, a zero-argument callable returning a bearer token.
"""
import time
from urllib.parse import urlsplit

import requests

RETRYABLE = {429, 500, 502, 503, 504}


class MicrosoftError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class OutcomeUnknown(MicrosoftError):
    """The request may or may not have taken effect. Never retry these blindly."""


class Client:
    base = ""

    def __init__(self, get_token, session=None, sleep=time.sleep, attempts=5):
        self.get_token = get_token
        self.session = session or requests.Session()
        self.sleep = sleep
        self.attempts = attempts

    def request(self, method, url, *, json=None, safe=True):
        """safe=False means the call changes something, so it is sent exactly once."""
        url = url if url.startswith("https://") else self.base + url
        # A paging link is server-supplied; don't send our token to another host.
        if urlsplit(url)[:2] != urlsplit(self.base)[:2]:
            raise MicrosoftError(f"Refusing to call unexpected host {urlsplit(url).netloc}")
        attempts = self.attempts if safe else 1
        for attempt in range(1, attempts + 1):
            headers = {"Authorization": f"Bearer {self.get_token()}", "Accept": "application/json"}
            try:
                response = self.session.request(
                    method, url, json=json, headers=headers, timeout=(10, 60), allow_redirects=False)
            except requests.RequestException as exc:
                if not safe:
                    raise OutcomeUnknown(f"No response from Microsoft: {type(exc).__name__}") from exc
                if attempt == attempts:
                    raise MicrosoftError(f"Could not reach Microsoft: {type(exc).__name__}") from exc
                self.sleep(2 ** attempt)
                continue
            if 200 <= response.status_code < 300:
                return response.json() if response.content else {}
            if not safe and response.status_code >= 500:
                raise OutcomeUnknown(self._message(response), response.status_code)
            if response.status_code in RETRYABLE and attempt < attempts:
                retry_after = response.headers.get("Retry-After", "")
                self.sleep(min(int(retry_after), 120) if retry_after.isdigit() else 2 ** attempt)
                continue
            raise MicrosoftError(self._message(response), response.status_code)

    @staticmethod
    def _message(response):
        try:
            error = response.json()["error"]
            return f"{response.status_code} {error.get('code')}: {error.get('message')}"[:1000]
        except (ValueError, KeyError, TypeError, AttributeError):
            return f"{response.status_code} from Microsoft"


class GraphClient(Client):
    base = "https://graph.microsoft.com"

    def pages(self, path):
        url, visited = path, set()
        while url:
            if url in visited:
                raise MicrosoftError("Graph returned a paging loop")
            visited.add(url)
            body = self.request("GET", url)
            yield from body["value"]
            url = body.get("@odata.nextLink")

    def users(self):
        return self.pages("/v1.0/users?$top=999&$select=id,displayName,userPrincipalName,mail,"
                          "department,jobTitle,accountEnabled&$filter=userType eq 'Member'")

    def managed_devices(self):
        return self.pages("/v1.0/deviceManagement/managedDevices?$top=500&$select=id,deviceName,serialNumber,"
                          "manufacturer,model,operatingSystem,osVersion,complianceState,isEncrypted,"
                          "managedDeviceOwnerType,totalStorageSpaceInBytes,freeStorageSpaceInBytes,"
                          "enrolledDateTime,lastSyncDateTime,azureADDeviceId,userId")

    ACTIONS = {
        "sync": ("syncDevice", None),
        "reboot": ("rebootNow", None),
        "lock": ("remoteLock", None),
        "retire": ("retire", None),
        "wipe": ("wipe", {"keepEnrollmentData": False, "keepUserData": False}),
    }

    def device_action(self, intune_id, action):
        name, body = self.ACTIONS[action]
        self.request("POST", f"/v1.0/deviceManagement/managedDevices/{intune_id}/{name}", json=body, safe=False)


class ArmClient(Client):
    base = "https://management.azure.com"

    def resources(self, subscriptions, types):
        if not subscriptions:
            raise MicrosoftError("No Azure subscriptions are configured (AZURE_SUBSCRIPTION_IDS)")
        quoted = ", ".join("'" + t.replace("'", "") + "'" for t in types)
        query = (f"Resources | where type in~ ({quoted}) | project id, name, type, location, "
                 "resourceGroup, subscriptionId, sku, tags, properties | order by id asc")
        token, seen = None, set()
        while True:
            options = {"$top": 1000, "resultFormat": "objectArray"}
            if token:
                options["$skipToken"] = token
            # This POST is a read-only query, so retrying it is fine.
            body = self.request("POST", "/providers/Microsoft.ResourceGraph/resources?api-version=2022-10-01",
                                json={"subscriptions": subscriptions, "query": query, "options": options})
            yield from body["data"]
            token = body.get("$skipToken")
            if not token:
                return
            if token in seen:
                raise MicrosoftError("Azure Resource Graph returned a paging loop")
            seen.add(token)
