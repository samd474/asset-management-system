import re

from rest_framework import serializers

from assetcore import lifecycle
from assetcore.normalize import clean_serial

from .models import (ActionName, Asset, AuditEvent, AzureResource, DeviceAction, IntuneDevice, Location, Person, Status,
                     SyncConflict, SyncRun)


def display(user):
    return (user.first_name or user.username) if user else None


class LocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Location
        fields = ["id", "name"]


class PersonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Person
        fields = ["id", "display_name", "email", "department", "job_title", "account_enabled"]


class IntuneSerializer(serializers.ModelSerializer):
    primary_user = serializers.CharField(source="primary_user.display_name", default=None)

    class Meta:
        model = IntuneDevice
        exclude = ["id", "asset"]


class AzureSerializer(serializers.ModelSerializer):
    class Meta:
        model = AzureResource
        exclude = ["id", "asset", "key"]


class AssetListSerializer(serializers.ModelSerializer):
    assigned_to = serializers.CharField(source="assigned_to.display_name", default=None)
    location = serializers.CharField(source="location.name", default=None)
    compliance = serializers.CharField(source="intune.compliance", default=None)

    class Meta:
        model = Asset
        fields = ["id", "tag", "name", "kind", "status", "source", "serial_number", "manufacturer", "model",
                  "assigned_to", "location", "compliance"]


class AssetDetailSerializer(serializers.ModelSerializer):
    assigned_to = PersonSerializer()
    location = LocationSerializer()
    intune = serializers.SerializerMethodField()
    azure = serializers.SerializerMethodField()
    moves = serializers.SerializerMethodField()

    class Meta:
        model = Asset
        fields = "__all__"

    def get_intune(self, asset):
        link = getattr(asset, "intune", None)
        return IntuneSerializer(link).data if link else None

    def get_azure(self, asset):
        link = getattr(asset, "azure", None)
        return AzureSerializer(link).data if link else None

    def get_moves(self, asset):
        return lifecycle.allowed(asset.status)


class AssetWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Asset
        fields = ["tag", "name", "kind", "status", "serial_number", "manufacturer", "model", "location", "purchase_date",
                  "cost", "po_number", "warranty_end", "notes"]
        extra_kwargs = {
            "tag": {"required": False, "allow_blank": True, "validators": []},
            "serial_number": {"validators": []},
            "cost": {"min_value": 0},
        }

    def validate_status(self, value):
        if value not in {Status.ORDERED, Status.IN_STOCK, Status.ACTIVE}:
            raise serializers.ValidationError("New assets start as ordered, in stock or active.")
        return value

    def _unique(self, **lookup):
        others = Asset.objects.filter(**lookup)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        other = others.first()
        if other:
            raise serializers.ValidationError(f"Already used by {other.tag} ({other.name}).")

    def validate_tag(self, value):
        value = value.strip()
        if self.instance and not value:
            raise serializers.ValidationError("A tag is required.")
        if value and value != getattr(self.instance, "tag", None) and re.match(r"(IT-\d+|tmp-)", value, re.I):
            raise serializers.ValidationError("Tags like IT-000123 are issued automatically. Leave this blank to get one.")
        if value:
            self._unique(tag=value)
        return value

    def validate_serial_number(self, value):
        cleaned = clean_serial(value)
        if value and not cleaned:
            raise serializers.ValidationError("That looks like a placeholder, not a real serial number.")
        if cleaned:
            self._unique(serial_number=cleaned)
        return cleaned


class CheckOutSerializer(serializers.Serializer):
    person = serializers.PrimaryKeyRelatedField(queryset=Person.objects.all())


class MoveSerializer(serializers.Serializer):
    status = serializers.ChoiceField(Status.choices)


class AuditSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()

    class Meta:
        model = AuditEvent
        fields = ["id", "action", "changes", "at", "actor"]

    def get_actor(self, event):
        return display(event.actor) or "System"


class SyncRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = SyncRun
        fields = "__all__"


class ConflictSerializer(serializers.ModelSerializer):
    class Meta:
        model = SyncConflict
        fields = ["id", "asset", "message", "created_at"]


class DeviceActionSerializer(serializers.ModelSerializer):
    asset_name = serializers.CharField(source="asset.name")
    requested_by = serializers.SerializerMethodField()
    decided_by = serializers.SerializerMethodField()
    can_approve = serializers.SerializerMethodField()

    class Meta:
        model = DeviceAction
        fields = ["id", "asset", "asset_name", "action", "status", "reason", "message", "requested_by", "decided_by",
                  "can_approve", "created_at"]

    def get_requested_by(self, record):
        return display(record.requested_by)

    def get_decided_by(self, record):
        return display(record.decided_by)

    def get_can_approve(self, record):
        return record.requested_by_id != self.context["request"].user.pk


class ActionRequestSerializer(serializers.Serializer):
    asset = serializers.PrimaryKeyRelatedField(queryset=Asset.objects.all())
    action = serializers.ChoiceField(ActionName.choices)
    reason = serializers.CharField(max_length=500, allow_blank=True, default="")
    confirm = serializers.CharField(allow_blank=True, default="", trim_whitespace=False)
