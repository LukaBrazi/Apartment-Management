"""Announcement API views."""
from apps.apartments.models import Building
from apps.organizations.utils import get_user_organizations, scope_to_user_orgs
from apps.posts.models import Announcement
from django.db.models import Q
from rest_framework import generics, permissions, serializers


def _scope_announcements(user):
    """Announcements of the caller's organisations.

    The building decides when there is one; a notice for the whole ЖК has
    no building and carries only ``organization``.
    """
    qs = Announcement.objects.select_related("building")
    if user.is_superuser:
        return qs
    orgs = get_user_organizations(user)
    return qs.filter(
        Q(building__organization__in=orgs)
        | Q(building__isnull=True, organization__in=orgs)
    )


class AnnouncementSerializer(serializers.ModelSerializer):
    building_name = serializers.ReadOnlyField(source="building.name")

    class Meta:
        model = Announcement
        fields = ["id", "building_name", "title", "body", "is_active", "created_at"]


class AnnouncementListAPIView(generics.ListAPIView):
    """Tenants see active announcements for their building only.
    Staff/admin and guards see all active announcements for their organization.
    """

    serializer_class = AnnouncementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff or user.is_superuser:
            return _scope_announcements(user).filter(is_active=True)

        qs = Announcement.objects.filter(is_active=True)

        # Every authenticated user has a Profile (signal-created at user
        # creation).  Guards and workers see all announcements for their
        # org's buildings; tenants see only their own building via the
        # primary Residency.
        occupation = user.profile.occupation

        if occupation != "tenant":
            from apps.organizations.utils import get_user_organizations

            user_orgs = get_user_organizations(user)
            return qs.filter(building__organization__in=user_orgs)

        # Tenant: filter to their building via Residency (canonical source
        # after PR-11 removed Profile.primary_unit FK).
        from apps.apartments.models import Residency
        residency = (
            Residency.objects.filter(user=user, is_primary=True)
            .select_related("unit__entrance__building")
            .first()
        )
        unit = residency.unit if residency else None
        if unit is not None and unit.entrance_id:
            return qs.filter(building=unit.entrance.building)
        # No residency linked → no announcements.
        return qs.none()


class AnnouncementAdminSerializer(serializers.ModelSerializer):
    """Admin serializer for announcements — building is a writable FK."""

    building = serializers.SlugRelatedField(
        slug_field='id',
        queryset=Building.objects.all()
    )
    building_name = serializers.ReadOnlyField(source="building.name")

    class Meta:
        model = Announcement
        fields = ["id", "building", "building_name", "title", "body", "is_active", "created_at"]

    def validate_building(self, building):
        allowed = scope_to_user_orgs(
            Building.objects.filter(pk=building.pk), self.context["request"].user
        )
        if not allowed.exists():
            raise serializers.ValidationError("Немає доступу до цього будинку.")
        return building


class AnnouncementAdminListCreateAPIView(generics.ListCreateAPIView):
    """Admin view: list all announcements (including inactive) and create new ones."""

    serializer_class = AnnouncementAdminSerializer
    permission_classes = [permissions.IsAdminUser]

    def get_queryset(self):
        return _scope_announcements(self.request.user).order_by("-created_at")


class AnnouncementAdminDetailAPIView(generics.RetrieveAPIView):
    """Admin view: retrieve a single announcement by UUID id."""

    serializer_class = AnnouncementAdminSerializer
    permission_classes = [permissions.IsAdminUser]
    lookup_field = "id"

    def get_queryset(self):
        return _scope_announcements(self.request.user)


class AnnouncementAdminUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    """Admin view: PATCH or DELETE an announcement by UUID id."""

    serializer_class = AnnouncementAdminSerializer
    permission_classes = [permissions.IsAdminUser]
    lookup_field = "id"
    http_method_names = ["get", "patch", "delete"]

    def get_queryset(self):
        return _scope_announcements(self.request.user)
