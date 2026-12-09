"""Read-only: edits belong in the app, where they are checked and audited."""
from django.contrib import admin

from . import models


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for model in (models.Asset, models.Person, models.IntuneDevice, models.AzureResource, models.Assignment,
              models.AuditEvent, models.SyncRun, models.SyncConflict, models.DeviceAction):
    admin.site.register(model, ReadOnly)
admin.site.register(models.Location)
