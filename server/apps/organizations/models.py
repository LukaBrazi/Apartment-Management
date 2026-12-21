# Imports
import uuid

from apps.common.models import TimeStampedModel
from django.contrib.auth import get_user_model
from django.db import models
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

# Get the user model
User = get_user_model()


def _default_features() -> dict:
    """Default feature flags for a new Organization.

    All core modules are enabled out-of-the-box; an admin can disable
    individual features via the JSONField in Django Admin.
    """
    return {
        "posts": True,
        "issues": True,
        "passes": True,
        "ratings": True,
        "announcements": True,
    }


# ── Organization Type Choices ──────────────────────────────────────────────────

class OrganizationType(models.TextChoices):
    """Типи організацій для управління нерухомістю.

    Інформативне поле — для UI/класифікації.  Логіка прав доступу і
    скоуп квартир працюють через ``Organization`` незалежно від типу.
    """

    HOUSING_COMPLEX = "housing_complex", _("Житловий комплекс")
    COTTAGE_VILLAGE = "cottage_village", _("Котеджне село")
    SINGLE_BUILDING = "single_building", _("Одна будівля")
    MANAGEMENT_COMPANY = "management_company", _("Управляюча компанія")


# ── Organization Role Choices ──────────────────────────────────────────────────

class OrgRole(models.TextChoices):
    """Ролі користувачів в організації"""

    SUPER_ADMIN = "super_admin", _("Суперадміністратор")
    DIRECTOR = "director", _("Директор")
    ADMIN = "admin", _("Адміністратор")
    STAFF = "staff", _("Персонал")
    RESIDENT = "resident", _("Мешканець")


# Higher number = more authority.  An actor manages only roles strictly
# below their own, so nobody can promote themselves or touch a superior.
ROLE_RANK = {
    OrgRole.RESIDENT: 0,
    OrgRole.STAFF: 1,
    OrgRole.ADMIN: 2,
    OrgRole.DIRECTOR: 3,
    OrgRole.SUPER_ADMIN: 4,
}


# ── Organization Model ────────────────────────────────────────────────────────

class Organization(TimeStampedModel):
    """Organization Model

    Модель організації для многотенантної системи.

    Extends:
        TimeStampedModel

    Attributes:
        pkid (BigAutoField): Первинний ключ.
        id (UUIDField): Унікальний ідентифікатор UUID.
        name (CharField): Назва організації.
        slug (SlugField): URL-дружелюзний слаг.
        type (CharField): Тип організації (вибір).
        owner (ForeignKey): Власник організації.
        features (JSONField): Функції, що активовані в організації.
        address (CharField): Адреса організації.
        city (CharField): Місто організації.
        description (TextField): Опис організації.
        phone (CharField): Телефон организації.
        email (EmailField): Email організації.
        is_active (BooleanField): Чи є організація активною.

    Meta Class:
        verbose_name (str): Людинозрозуміла назва моделі.
        verbose_name_plural (str): Людинозрозуміла множинна назва моделі.
        ordering (list): Порядок за замовчуванням.

    Methods:
        __str__(): Рядкове представлення моделі.
        is_feature_enabled(feature: str) -> bool: Перевірити, активна ли функція.
        get_enabled_features() -> list: Отримати список активних функцій.
    """

    # Attributes
    pkid = models.BigAutoField(primary_key=True, editable=False)
    id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(_("Organization Name"), max_length=255)
    slug = models.SlugField(_("Slug"), unique=True, max_length=255)
    type = models.CharField(
        _("Organization Type"),
        max_length=30,
        choices=OrganizationType.choices,
        default=OrganizationType.HOUSING_COMPLEX,
    )
    owner = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="owned_organizations",
        verbose_name=_("Owner"),
    )
    features = models.JSONField(
        _("Features"),
        default=_default_features,
        help_text=_("Feature flags for this organization"),
    )
    address = models.CharField(
        _("Address"),
        max_length=500,
        blank=True,
        default="",
    )
    city = models.CharField(
        _("City"),
        max_length=100,
        blank=True,
        default="",
    )
    description = models.TextField(
        _("Description"),
        blank=True,
        default="",
    )
    phone = models.CharField(
        _("Phone"),
        max_length=20,
        blank=True,
        default="",
    )
    email = models.EmailField(
        _("Email"),
        blank=True,
        default="",
    )
    is_active = models.BooleanField(
        _("Active"),
        default=True,
        db_index=True,
    )
    # PR-13: demo-scope marker — defense-in-depth for ``seed_demo --reset``.
    # The reset filter deletes ``is_demo=True`` organizations. An
    # organization that a human operator created by hand stays safe as
    # long as this flag is False — which is the default for every row
    # created outside the seed module.
    is_demo = models.BooleanField(
        _("Demo Organization"),
        default=False,
        db_index=True,
        help_text=_(
            "Marks seed-created demo organizations. The nightly reset "
            "only deletes organizations with is_demo=True."
        ),
    )

    # Meta Class
    class Meta:
        """Meta Class

        Attributes:
            verbose_name (str): Людинозрозуміла назва моделі.
            verbose_name_plural (str): Людинозрозуміла множинна назва моделі.
            ordering (list): Порядок за замовчуванням.
        """

        verbose_name = _("Organization")
        verbose_name_plural = _("Organizations")
        ordering = ["-created_at"]

    # String Representation
    def __str__(self) -> str:
        """Return the string representation of the organization.

        Returns:
            str: The string representation of the organization.
        """
        return self.name

    # Save Method
    def save(self, *args, **kwargs) -> None:
        """Save the organization.

        Автоматично генерує слаг з назви, якщо не вказаний.

        ``allow_unicode=True`` is required so Cyrillic / non-ASCII org
        names don't all collapse to "" and collide on the unique
        constraint.  Falls back to a UUID prefix if the name produces an
        empty slug (e.g., pure emoji / symbol names).  Appends a counter
        suffix to guarantee uniqueness without a full slug regeneration.
        """
        if not self.slug:
            base = slugify(self.name, allow_unicode=True) or str(self.id or "")[:8] or "org"
            slug = base
            counter = 1
            qs = self.__class__.objects.exclude(pk=self.pk) if self.pk else self.__class__.objects.all()
            while qs.filter(slug=slug).exists():
                slug = f"{base}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    # Feature Flag Methods
    def is_feature_enabled(self, feature: str) -> bool:
        """Перевірити, активна ли функція в організації.

        Args:
            feature (str): Назва функції.

        Returns:
            bool: True якщо функція активна, False інакше.
        """
        return self.features.get(feature, False) is True

    def get_enabled_features(self) -> list:
        """Отримати список активних функцій.

        Returns:
            list: Список назв активних функцій.
        """
        return [
            feature
            for feature, enabled in self.features.items()
            if enabled is True
        ]


# ── Organization Membership Model ──────────────────────────────────────────────

class OrganizationMembership(TimeStampedModel):
    """Organization Membership Model

    Модель членства користувача в організації.

    Extends:
        TimeStampedModel

    Attributes:
        pkid (BigAutoField): Первинний ключ.
        id (UUIDField): Унікальний ідентифікатор UUID.
        user (ForeignKey): Користувач.
        organization (ForeignKey): Організація.
        role (CharField): Роль користувача в організації.
        is_active (BooleanField): Чи є членство активним.
        staff_type (CharField): Тип персоналу (пусто для не-персоналу).
        joined_at (DateTimeField): Коли користувач приєднався.
        invited_by (ForeignKey): Хто запросив користувача.

    Meta Class:
        verbose_name (str): Людинозрозуміла назва моделі.
        verbose_name_plural (str): Людинозрозуміла множинна назва моделі.
        unique_together (list): Унікальні обмеження.
        ordering (list): Порядок за замовчуванням.

    Methods:
        __str__(): Рядкове представлення моделі.
        is_director_or_above() -> bool: Перевірити, є ли користувач директором або вище.
        is_admin_or_above() -> bool: Перевірити, є ли користувач адміністратором або вище.
        can_invite_users() -> bool: Перевірити, може ли користувач запрошувати користувачів.
    """

    # Attributes
    pkid = models.BigAutoField(primary_key=True, editable=False)
    id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="organization_memberships",
        verbose_name=_("User"),
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="memberships",
        verbose_name=_("Organization"),
    )
    role = models.CharField(
        _("Role"),
        max_length=30,
        choices=OrgRole.choices,
        default=OrgRole.RESIDENT,
    )
    is_active = models.BooleanField(
        _("Active"),
        default=True,
        db_index=True,
    )
    staff_type = models.CharField(
        _("Staff Type"),
        max_length=100,
        blank=True,
        default="",
        help_text=_("Type of staff (e.g., electrician, plumber)"),
    )
    joined_at = models.DateTimeField(
        _("Joined At"),
        auto_now_add=True,
    )
    invited_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_org_invitations",
        verbose_name=_("Invited By"),
    )

    # Meta Class
    class Meta:
        """Meta Class

        Attributes:
            verbose_name (str): Людинозрозуміла назва моделі.
            verbose_name_plural (str): Людинозрозуміла множинна назва моделі.
            unique_together (list): Унікальні обмеження.
            ordering (list): Порядок за замовчуванням.
        """

        verbose_name = _("Organization Membership")
        verbose_name_plural = _("Organization Memberships")
        unique_together = [("user", "organization")]
        ordering = ["-created_at"]
        indexes = [
            # PR-7: ``get_user_organizations(user)`` runs on every authenticated
            # request via IssueListAPIView, VehiclePassListAPIView, etc. The
            # query filters by ``user`` AND ``is_active=True`` simultaneously;
            # without a composite index Postgres can only use one of the
            # single-column indexes (``user_id`` FK or ``is_active``) and has
            # to filter the rest in memory. This composite covers the hot
            # auth-path predicate exactly.
            models.Index(
                fields=["user", "is_active"],
                name="orgmem_user_active_idx",
            ),
        ]

    # String Representation
    def __str__(self) -> str:
        """Return the string representation of the membership.

        Returns:
            str: The string representation of the membership.
        """
        return f"{self.user.full_name} → {self.organization.name} ({self.role})"

    # Permission Check Methods
    def is_director_or_above(self) -> bool:
        """Перевірити, є ли користувач директором або вище.

        Returns:
            bool: True якщо директор або суперадміністратор, False інакше.
        """
        return self.role in [OrgRole.SUPER_ADMIN, OrgRole.DIRECTOR]

    def is_admin_or_above(self) -> bool:
        """Перевірити, є ли користувач адміністратором або вище.

        Returns:
            bool: True якщо адміністратор, директор або суперадміністратор, False інакше.
        """
        return self.role in [
            OrgRole.SUPER_ADMIN,
            OrgRole.DIRECTOR,
            OrgRole.ADMIN,
        ]

    def can_manage_role(self, role: str) -> bool:
        """Whether this member may grant ``role`` or manage its holder."""
        return (
            self.is_active
            and self.is_admin_or_above()
            and ROLE_RANK[self.role] > ROLE_RANK[role]
        )

    def can_invite_users(self) -> bool:
        """Перевірити, може ли користувач запрошувати користувачів.

        Returns:
            bool: True якщо може запрошувати, False інакше.
        """
        return self.is_admin_or_above()
