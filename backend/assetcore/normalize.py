"""Turn Microsoft API payloads into plain, predictable dicts."""
import hashlib
from datetime import datetime, timezone

# Firmware placeholders. Treating these as real serials would merge unrelated devices.
JUNK_SERIALS = {
    "", "0", "NONE", "N/A", "NA", "NULL", "UNKNOWN", "DEFAULTSTRING", "SYSTEMSERIALNUMBER",
    "TOBEFILLEDBYO.E.M.", "TOBEFILLEDBYOEM", "NOTSPECIFIED", "NOTAPPLICABLE", "INVALID",
    "SERIALNUMBER", "123456789",
}


def clean_serial(value):
    """Canonical serial, or None when missing or a known placeholder."""
    serial = "".join(str(value or "").split()).upper()
    if serial in JUNK_SERIALS or len(set(serial)) == 1:
        return None
    return serial[:128]


def parse_time(value):
    """Graph sends 7-digit fractions and uses year 0001 to mean 'never'."""
    if not value:
        return None
    text = value.rstrip("Z").split("+")[0]
    if "." in text:
        head, fraction = text.split(".")
        text = f"{head}.{fraction[:6]}"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.year < 1970:
        return None
    return parsed.replace(tzinfo=timezone.utc)


def device_kind(os_name, model):
    os_name, model = (os_name or "").lower(), (model or "").lower()
    if "ipad" in os_name or "ipad" in model or "galaxy tab" in model:
        return "tablet"
    if os_name.startswith(("ios", "android")):
        return "mobile"
    if "virtual" in model or "cloud pc" in model:
        return "virtual_machine"
    if any(word in model for word in ("optiplex", "prodesk", "elitedesk", "thinkcentre", "imac", "mac mini", "precision tower")):
        return "desktop"
    return "laptop"


def intune_device(raw):
    text = lambda key, size: str(raw.get(key) or "").strip()[:size]
    return {
        "intune_id": raw["id"],
        "entra_device_id": text("azureADDeviceId", 64),
        "device_name": text("deviceName", 255) or raw["id"],
        "serial": clean_serial(raw.get("serialNumber")),
        "manufacturer": text("manufacturer", 128),
        "model": text("model", 128),
        "kind": device_kind(raw.get("operatingSystem"), raw.get("model")),
        "os_name": text("operatingSystem", 64),
        "os_version": text("osVersion", 64),
        "compliance": text("complianceState", 32) or "unknown",
        "owner_type": text("managedDeviceOwnerType", 32),
        "is_encrypted": raw.get("isEncrypted"),
        "storage_total": raw.get("totalStorageSpaceInBytes"),
        "storage_free": raw.get("freeStorageSpaceInBytes"),
        "enrolled_at": parse_time(raw.get("enrolledDateTime")),
        "last_sync_at": parse_time(raw.get("lastSyncDateTime")),
        "user_id": text("userId", 64),
    }


def entra_user(raw):
    text = lambda key, size=255: str(raw.get(key) or "").strip()[:size]
    return {
        "entra_id": raw["id"],
        "display_name": text("displayName") or text("userPrincipalName"),
        "upn": text("userPrincipalName"),
        "email": text("mail") or text("userPrincipalName"),
        "department": text("department", 128),
        "job_title": text("jobTitle", 128),
        "account_enabled": bool(raw.get("accountEnabled")),
    }


def resource_key(resource_id):
    """ARM IDs are case-insensitive and can exceed SQL Server's index key limit, so index a hash."""
    return hashlib.sha256(resource_id.lower().rstrip("/").encode()).hexdigest()


def azure_resource(raw):
    sku = raw.get("sku") or {}
    vm_size = ((raw.get("properties") or {}).get("hardwareProfile") or {}).get("vmSize")
    kind = str(raw.get("type") or "").lower()
    return {
        "key": resource_key(raw["id"]),
        "resource_id": raw["id"],
        "name": str(raw.get("name") or "")[:255],
        "resource_type": kind[:255],
        "kind": "virtual_machine" if kind == "microsoft.compute/virtualmachines" else "cloud_resource",
        "subscription_id": str(raw.get("subscriptionId") or "")[:64],
        "resource_group": str(raw.get("resourceGroup") or "")[:128],
        "region": str(raw.get("location") or "")[:64],
        "sku": str(vm_size or (sku.get("name") if isinstance(sku, dict) else sku) or "")[:128],
        "tags": raw.get("tags") or {},
    }
