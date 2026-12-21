# Imports
import logging

from django.contrib.auth import get_user_model
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.common.renderers import GenericJSONRenderer
from apps.organizations.features import Feature
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.permissions import IsAdminOrAbove, IsDirectorOrAbove
from apps.organizations.roles import OrgPermissionMixin
from apps.organizations.serializers import (
    AddMemberSerializer,
    OrganizationAdminUpdateSerializer,
    OrganizationCreateSerializer,
    OrganizationDetailSerializer,
    OrganizationMembershipSerializer,
    OrganizationSerializer,
)

User = get_user_model()

# Get the logger
logger = logging.getLogger(__name__)


# ── Organization ViewSet ──────────────────────────────────────────────────────

class OrganizationViewSet(viewsets.ModelViewSet):
    """OrganizationViewSet

    ViewSet для управління організаціями.

    Extends:
        viewsets.ModelViewSet

    Attributes:
        queryset (QuerySet): QuerySet організацій.
        serializer_class (Serializer): Клас серіалізатора.
        renderer_classes (list): Класи рендерерів.
        permission_classes (list): Класи дозволів.

    Methods:
        get_queryset: Отримати QuerySet.
        get_serializer_class: Отримати клас серіалізатора.
        perform_create: Виконати створення організації.
        members: Action для управління членами.
    """

    queryset = Organization.objects.all()
    renderer_classes = (GenericJSONRenderer,)
    permission_classes = (permissions.IsAuthenticated,)

    def get_queryset(self):
        """Отримати QuerySet організацій.

        Суперадміністратори бачать всі організації.
        Звичайні користувачи бачать тільки організації, до яких вони належать.

        Returns:
            QuerySet: QuerySet організацій.
        """
        if self.request.user.is_superuser:
            return Organization.objects.all()

        return Organization.objects.filter(
            memberships__user=self.request.user,
            memberships__is_active=True,
        ).distinct()

    def get_serializer_class(self):
        """Отримати клас серіалізатора.

        Для create - OrganizationCreateSerializer.
        Для retrieve - OrganizationDetailSerializer.
        Для інших - OrganizationSerializer.

        Returns:
            Serializer: Клас серіалізатора.
        """
        if self.action == "create":
            return OrganizationCreateSerializer
        elif self.action == "retrieve":
            return OrganizationDetailSerializer
        elif (
            self.action in ("update", "partial_update")
            and not self.request.user.is_superuser
        ):
            return OrganizationAdminUpdateSerializer
        return OrganizationSerializer

    def perform_update(self, serializer):
        """Змінювати організацію може її адміністратор або суперюзер."""
        if not OrgPermissionMixin.is_admin_of(
            self.request.user, serializer.instance
        ):
            raise PermissionDenied(
                "You do not have permission to update this organization."
            )
        serializer.save()

    def create(self, request, *args, **kwargs):
        """Створити організацію.

        Дозволено тільки авторизованим користувачам.
        Створюється членство DIRECTOR для користувача та встановлюються функції за замовчуванням.

        Args:
            request: HTTP request.

        Returns:
            Response: Відповідь з новою організацією.

        Raises:
            PermissionDenied: Якщо користувач не авторизован.
        """
        if not request.user.is_superuser:
            raise PermissionDenied("Only superusers can create organizations.")

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org = serializer.save()

        # Створити членство DIRECTOR для власника
        OrganizationMembership.objects.create(
            user=request.user,
            organization=org,
            role="director",
            invited_by=None,
        )

        # Логувати створення
        logger.info(f"Organization '{org.name}' created by {request.user.full_name}")

        # Повернути детальну серіалізацію
        detail_serializer = OrganizationDetailSerializer(org)
        return Response(detail_serializer.data, status=status.HTTP_201_CREATED)

    def retrieve(self, request, *args, **kwargs):
        """Отримати деталі організації.

        Дозволено членам організації та суперадміністраторам.

        Args:
            request: HTTP request.

        Returns:
            Response: Детальна інформація про організацію.

        Raises:
            PermissionDenied: Якщо користувач не має доступу.
        """
        org = self.get_object()

        # Перевірити доступ
        if (
            not request.user.is_superuser
            and not OrganizationMembership.objects.filter(
                user=request.user, organization=org, is_active=True
            ).exists()
        ):
            raise PermissionDenied("You do not have access to this organization.")

        serializer = self.get_serializer(org)
        return Response(serializer.data)

    def destroy(self, request, *args, **kwargs):
        """Видалити організацію.

        Тільки суперадміністратор: видалення каскадно зносить будинки,
        квартири та членства.  Щоб вимкнути ЖК, є ``is_active=False``.

        Args:
            request: HTTP request.

        Returns:
            Response: Відповідь про видалення.

        Raises:
            PermissionDenied: Якщо користувач не суперадміністратор.
        """
        org = self.get_object()

        if not request.user.is_superuser:
            raise PermissionDenied("Only superusers can delete organizations.")

        logger.info(f"Organization '{org.name}' deleted by {request.user.full_name}")
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["get", "post"], url_path="members")
    def members(self, request, pk=None):
        """Управління членами організації.

        GET: Отримати список членів (потребує ролі ADMIN або вище).
        POST: Додати нового члена (потребує ролі ADMIN або вище).

        Args:
            request: HTTP request.
            pk: UUID організації.

        Returns:
            Response: Список членів або результат додавання.

        Raises:
            PermissionDenied: Якщо користувач не має доступу.
        """
        org = self.get_object()

        # Перевірити членство
        membership = OrganizationMembership.objects.filter(
            user=request.user, organization=org
        ).first()
        if not membership and not request.user.is_superuser:
            raise PermissionDenied("You are not a member of this organization.")

        if request.method == "GET":
            # The list contains e-mails, so ordinary members do not get it.
            if not OrgPermissionMixin.is_admin_of(request.user, org):
                raise PermissionDenied(
                    "You do not have permission to view members."
                )

            # Отримати членів
            members = org.memberships.filter(is_active=True).select_related("user")
            serializer = OrganizationMembershipSerializer(members, many=True)
            return Response(serializer.data)

        elif request.method == "POST":
            # Додати члена
            if not request.user.is_superuser:
                if not membership.is_admin_or_above():
                    raise PermissionDenied(
                        "You do not have permission to add members."
                    )

            serializer = AddMemberSerializer(
                data=request.data,
                context={"organization": org, "request": request},
            )
            serializer.is_valid(raise_exception=True)

            user = User.objects.get(email=serializer.validated_data["user_email"])
            role = serializer.validated_data["role"]
            staff_type = serializer.validated_data.get("staff_type", "")

            if not request.user.is_superuser:
                if not membership.can_manage_role(role):
                    raise PermissionDenied(
                        "You do not have permission to grant this role."
                    )
                # Staff can edit the profiles of their members, and a
                # profile is shared by all organisations.  Only the
                # platform may link a user who already lives elsewhere.
                if (
                    user.organization_memberships.filter(is_active=True)
                    .exclude(organization=org)
                    .exists()
                ):
                    raise ValidationError(
                        "Користувач уже належить до іншої організації. "
                        "Зверніться до адміністратора платформи."
                    )

            # Перевірити, чи користувач вже член
            existing = OrganizationMembership.objects.filter(
                user=user, organization=org
            ).first()
            if existing:
                raise ValidationError(
                    "This user is already a member of this organization."
                )

            # Створити членство
            new_membership = OrganizationMembership.objects.create(
                user=user,
                organization=org,
                role=role,
                staff_type=staff_type,
                invited_by=request.user,
            )

            logger.info(
                f"User {user.full_name} added to {org.name} by {request.user.full_name}"
            )

            serializer = OrganizationMembershipSerializer(new_membership)
            return Response(serializer.data, status=status.HTTP_201_CREATED)


# ── Organization Membership ViewSet ────────────────────────────────────────────

class OrganizationMembershipViewSet(viewsets.ModelViewSet):
    """OrganizationMembershipViewSet

    ViewSet для управління членством в організаціях.

    Extends:
        viewsets.ModelViewSet

    Attributes:
        queryset (QuerySet): QuerySet членства.
        serializer_class (Serializer): Клас серіалізатора.
        renderer_classes (list): Класи рендерерів.
        permission_classes (list): Класи дозволів.

    Methods:
        get_queryset: Отримати QuerySet.
        destroy: Видалити членство.
    """

    queryset = OrganizationMembership.objects.all()
    serializer_class = OrganizationMembershipSerializer
    renderer_classes = (GenericJSONRenderer,)
    permission_classes = (permissions.IsAuthenticated,)
    # No POST: members are added through ``organizations/<id>/members/``,
    # which checks roles.  Here ``organization`` is read-only, so a create
    # could only end in an IntegrityError.
    http_method_names = ["get", "patch", "put", "delete", "head", "options"]

    def get_queryset(self):
        """Отримати QuerySet членства.

        Суперадміністратори бачать все членство.
        Звичайні користувачи бачать членство лише в організаціях, до яких вони належать,
        та тільки якщо вони ADMIN або вище.

        Returns:
            QuerySet: QuerySet членства.
        """
        if self.request.user.is_superuser:
            return OrganizationMembership.objects.all()

        # Отримати організації, де користувач є адміністратором
        admin_orgs = Organization.objects.filter(
            memberships__user=self.request.user,
            memberships__role__in=["super_admin", "director", "admin"],
            memberships__is_active=True,
        )

        return OrganizationMembership.objects.filter(organization__in=admin_orgs)

    def perform_update(self, serializer):
        """Керувати можна лише учасниками й ролями, нижчими за власну."""
        user = self.request.user
        if not user.is_superuser:
            target = serializer.instance
            actor = OrgPermissionMixin.get_membership(user, target.organization)
            new_role = serializer.validated_data.get("role", target.role)
            if not (
                actor
                and actor.can_manage_role(target.role)
                and actor.can_manage_role(new_role)
            ):
                raise PermissionDenied(
                    "You do not have permission to change this membership."
                )
        serializer.save()

    def list(self, request, *args, **kwargs):
        """Отримати список членства.

        Args:
            request: HTTP request.

        Returns:
            Response: Список членства.
        """
        # Отримати організацію з query параметрів
        organization_id = request.query_params.get("organization_id")
        if organization_id:
            org = Organization.objects.filter(id=organization_id).first()
            if not org:
                raise PermissionDenied("Organization not found.")

            # Перевірити доступ
            if not request.user.is_superuser:
                membership = OrganizationMembership.objects.filter(
                    user=request.user, organization=org
                ).first()
                if not membership:
                    raise PermissionDenied(
                        "You are not a member of this organization."
                    )

            queryset = org.memberships.filter(is_active=True)
            serializer = self.get_serializer(queryset, many=True)
            return Response(serializer.data)

        return super().list(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        """Видалити членство.

        Дозволено адміністраторам організації та суперадміністраторам.
        Адміністратор не може видалити самого себе, якщо він останній адміністратор.

        Args:
            request: HTTP request.

        Returns:
            Response: Результат видалення.

        Raises:
            PermissionDenied: Якщо користувач не має доступу.
        """
        membership = self.get_object()
        org = membership.organization

        # Перевірити доступ
        if not request.user.is_superuser:
            actor_membership = OrganizationMembership.objects.filter(
                user=request.user, organization=org
            ).first()
            is_self = membership.user_id == request.user.pk
            if not actor_membership or not (
                is_self or actor_membership.can_manage_role(membership.role)
            ):
                raise PermissionDenied(
                    "You do not have permission to remove members."
                )

        # Перевірити, чи це останній адміністратор
        if membership.is_admin_or_above():
            admin_count = org.memberships.filter(
                role__in=["super_admin", "director", "admin"],
                is_active=True,
            ).count()
            if admin_count <= 1:
                raise ValidationError(
                    "Cannot remove the last administrator from the organization."
                )

        logger.info(
            f"User {membership.user.full_name} removed from {org.name} by {request.user.full_name}"
        )

        membership.is_active = False
        membership.save()

        return Response(status=status.HTTP_204_NO_CONTENT)
