import csv

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, connection, transaction
from django.db.models import Count, Q
from django.http import JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from assetcore.reconcile import csv_safe

from . import services
from . import serializers as s
from .attention import checks
from .models import Asset, DeviceAction, IntuneDevice, Location, Person, Status, SyncConflict, SyncRun
from .permissions import has_role, role_of
from .tasks import sync_one


def healthz(request):
    return JsonResponse({"ok": True})


def readyz(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        cache.get("readyz")
    except Exception:
        return JsonResponse({"ok": False}, status=503)
    return JsonResponse({"ok": True})


@method_decorator(ensure_csrf_cookie, name="dispatch")
class MeView(APIView):
    """Open to signed-out visitors so the sign-in page knows what to offer."""
    permission_classes = [AllowAny]

    def get(self, request):
        user = request.user
        return Response({
            "signed_in": user.is_authenticated,
            "name": s.display(user) if user.is_authenticated else None,
            "role": role_of(user),
            "microsoft_login": settings.SIGN_IN_READY,
            "local_login": settings.LOCAL_LOGIN_ENABLED,
            "device_actions": settings.INTUNE_ACTIONS_ENABLED,
        })


class DashboardView(APIView):
    def get(self, request):
        def tally(queryset, field):
            return {row[field]: row["n"] for row in queryset.order_by().values(field).annotate(n=Count("id"))}

        last = {}
        for source in ("people", "intune", "azure"):
            run = SyncRun.objects.filter(source=source).first()
            last[source] = s.SyncRunSerializer(run).data if run else None
        return Response({
            "total": Asset.objects.exclude(status=Status.DISPOSED).count(),
            "status": tally(Asset.objects.all(), "status"),
            "compliance": tally(IntuneDevice.objects.filter(present=True), "compliance"),
            "attention": [{"key": key, "label": label, "count": Asset.objects.filter(query).count()}
                          for key, (label, query) in checks().items()],
            "open_conflicts": SyncConflict.objects.filter(resolved_at__isnull=True).count(),
            "pending_actions": DeviceAction.objects.filter(status="pending").count(),
            "last_sync": last,
        })


class Echo:
    def write(self, value):
        return value


class AssetViewSet(viewsets.ReadOnlyModelViewSet):
    """No delete: assets are retired and disposed, so their history survives."""

    def get_queryset(self):
        queryset = Asset.objects.select_related("assigned_to", "location", "intune__primary_user", "azure")
        if self.action not in {"list", "export"}:
            return queryset
        params = self.request.query_params
        for field in ("status", "kind", "source"):
            if params.get(field):
                queryset = queryset.filter(**{field: params[field]})
        check = params.get("attention")
        if check:
            known = checks()
            if check not in known:
                raise ValidationError({"attention": "Unknown filter."})
            queryset = queryset.filter(known[check][1])
        for word in params.get("q", "").split()[:6]:
            queryset = queryset.filter(
                Q(tag__icontains=word) | Q(name__icontains=word) | Q(serial_number__icontains=word)
                | Q(model__icontains=word) | Q(manufacturer__icontains=word)
                | Q(assigned_to__display_name__icontains=word))
        return queryset

    def get_serializer_class(self):
        return s.AssetListSerializer if self.action == "list" else s.AssetDetailSerializer

    def _detail(self, asset, status=200):
        return Response(s.AssetDetailSerializer(self.get_queryset().get(pk=asset.pk)).data, status=status)

    def create(self, request):
        form = s.AssetWriteSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        try:
            return self._detail(services.create_asset(request.user, **form.validated_data), 201)
        except IntegrityError:
            raise services.Conflict("That tag or serial number was just used by another asset.")

    def partial_update(self, request, pk=None):
        asset = self.get_object()
        form = s.AssetWriteSerializer(asset, data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        fields = dict(form.validated_data)
        fields.pop("status", None)  # only via check-out, check-in and move
        version = request.data.get("version")
        if type(version) is not int:
            raise ValidationError({"version": "Required."})
        try:
            return self._detail(services.update_asset(asset.pk, request.user, version, fields))
        except IntegrityError:
            raise services.Conflict("That tag or serial number was just used by another asset.")

    @action(detail=True, methods=["post"], url_path="check-out")
    def check_out(self, request, pk=None):
        form = s.CheckOutSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        return self._detail(services.check_out(self.get_object().pk, request.user, form.validated_data["person"]))

    @action(detail=True, methods=["post"], url_path="check-in")
    def check_in(self, request, pk=None):
        return self._detail(services.check_in(self.get_object().pk, request.user))

    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        form = s.MoveSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        return self._detail(services.move(self.get_object().pk, request.user, form.validated_data["status"]))

    @action(detail=True)
    def history(self, request, pk=None):
        events = self.get_object().events.select_related("actor")[:200]
        return Response(s.AuditSerializer(events, many=True).data)

    @action(detail=False)
    def export(self, request):
        columns = ["tag", "name", "kind", "status", "source", "serial_number", "manufacturer", "model", "assigned_to",
                   "location", "purchase_date", "cost", "po_number", "warranty_end"]
        writer = csv.writer(Echo())
        assets = list(self.get_queryset())

        def rows():
            yield writer.writerow(columns)
            for asset in assets:
                yield writer.writerow([csv_safe(getattr(asset, column)) for column in columns])

        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="assets-{timezone.localdate()}.csv"'
        return response


class PersonViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = s.PersonSerializer

    def get_queryset(self):
        queryset = Person.objects.filter(account_enabled=True)
        for word in self.request.query_params.get("q", "").split()[:4]:
            queryset = queryset.filter(Q(display_name__icontains=word) | Q(email__icontains=word))
        return queryset


class LocationViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    queryset = Location.objects.all()
    serializer_class = s.LocationSerializer
    pagination_class = None


class SyncRunViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = SyncRun.objects.all()
    serializer_class = s.SyncRunSerializer

    def create(self, request):
        source = request.data.get("source")
        if source not in {"people", "intune", "azure"}:
            raise ValidationError({"source": "Choose people, intune or azure."})
        if not settings.SIGN_IN_READY:
            raise ValidationError("Microsoft has not been configured on this server.")
        sync_one.delay(source)
        return Response({"queued": source}, status=202)


class ConflictViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = SyncConflict.objects.filter(resolved_at__isnull=True)
    serializer_class = s.ConflictSerializer

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        conflict = self.get_object()
        with transaction.atomic():
            conflict.resolved_at, conflict.resolved_by = timezone.now(), request.user
            conflict.save()
            if conflict.asset:
                services.audit(conflict.asset, request.user, "sync conflict resolved", message=conflict.message)
        return Response(status=204)


class DeviceActionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = s.DeviceActionSerializer

    def get_queryset(self):
        return DeviceAction.objects.select_related("asset", "requested_by", "decided_by")

    def create(self, request):
        form = s.ActionRequestSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        record = services.request_action(request.user, **form.validated_data)
        return Response(self.get_serializer(record).data, status=201)

    def _decide(self, request, approve):
        if not has_role(request.user, "admin"):
            raise PermissionDenied("Only administrators can decide this.")
        record = services.decide_action(self.get_object().pk, request.user, approve)
        return Response(self.get_serializer(record).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._decide(request, True)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._decide(request, False)
