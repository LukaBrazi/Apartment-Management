"""Pin rows without an organisation to the one they belong to.

Strict multi-tenant scoping hides such rows from everyone but superusers,
and users without a membership see nothing at all.

    python manage.py backfill_tenant_orgs                 # preview
    python manage.py backfill_tenant_orgs --apply         # write
    python manage.py backfill_tenant_orgs --apply --default-org <slug>

Only ``NULL`` values are filled.  The organisation comes from existing
links, in this order:

1. building → entrance → unit;
2. users without any membership → units they currently live in;
3. content → its unit / building, otherwise its author, provided the
   author belongs to exactly one organisation.

Whatever has no such evidence is listed and left alone.  ``--default-org``
assigns the orphan buildings and users to the given organisation: use it
only when all of them really belong there.

Writes go through ``update()`` / ``bulk_create()`` on purpose: ``save()``
would send e-mails and Telegram messages about years-old rows.
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.apartments.models import Building, Entrance, Unit
from apps.issues.models import Issue
from apps.news.models import News
from apps.organizations.models import Organization, OrganizationMembership, OrgRole
from apps.organizations.utils import role_for_occupation
from apps.passes.models import VehiclePass
from apps.posts.models import Announcement, Post
from apps.ratings.models import Rating
from apps.reports.models import Report

# model → (path to the organisation via location, author field)
CONTENT = {
    Issue: ("unit__entrance__building__organization", "reported_by"),
    VehiclePass: ("unit__entrance__building__organization", "tenant"),
    Announcement: ("building__organization", None),
    Post: (None, "author"),
    Report: (None, "reported_by"),
    Rating: (None, "rating_user"),
}


class Command(BaseCommand):
    help = "Fill in missing organisations on legacy rows (preview by default)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply", action="store_true", help="Write the changes to the DB."
        )
        parser.add_argument(
            "--default-org",
            metavar="SLUG",
            help="Organisation for buildings and users that have no other evidence.",
        )

    def handle(self, *args, **options):
        self.default_org = None
        if slug := options["default_org"]:
            self.default_org = Organization.objects.filter(
                slug=slug, is_active=True
            ).first()
            if self.default_org is None:
                raise CommandError(f"Активної організації «{slug}» не знайдено.")

        # The preview performs the same writes and rolls them back, so it
        # also shows rows that depend on earlier steps.
        with transaction.atomic():
            self._fill_locations()
            self._fill_memberships()
            self._fill_content()
            self._fill_news()
            if not options["apply"]:
                transaction.set_rollback(True)

        if options["apply"]:
            self.stdout.write(self.style.SUCCESS("Готово, зміни записано."))
        else:
            self.stdout.write(
                self.style.WARNING(
                    "Це перегляд, нічого не записано. Щоб записати, додай --apply."
                )
            )

    # ── Steps ────────────────────────────────────────────────────────────

    def _fill_locations(self):
        buildings = Building.objects.filter(organization__isnull=True)
        filled = buildings.update(organization=self.default_org) if self.default_org else 0
        self._report("Будинки", filled, buildings)

        for title, model, path in (
            ("Під'їзди", Entrance, "building__organization"),
            ("Квартири", Unit, "entrance__building__organization"),
        ):
            self._report(title, *self._fill_from_path(model, path))

    def _fill_memberships(self):
        """Give users who never had a membership one per current home.

        An inactive membership means the person was removed on purpose, so
        those users are left out altogether.
        """
        today = timezone.localdate()
        users = (
            get_user_model()
            .objects.filter(
                is_active=True, is_superuser=False, organization_memberships=None
            )
            .select_related("profile")
            .prefetch_related("residencies__unit__entrance__building")
        )
        new, unresolved = [], []
        for user in users:
            org_ids = {
                r.unit.entrance.building.organization_id
                for r in user.residencies.all()
                if r.end_date is None or r.end_date >= today
            } - {None}
            if not org_ids and self.default_org:
                org_ids = {self.default_org.pk}
            if not org_ids:
                unresolved.append(user)
                continue
            role = (
                OrgRole.ADMIN
                if user.is_staff
                else role_for_occupation(user.profile.occupation)
            )
            for org_id in sorted(org_ids):
                new.append(
                    OrganizationMembership(user=user, organization_id=org_id, role=role)
                )
        OrganizationMembership.objects.bulk_create(new)
        self._report("Членства", len(new), unresolved)
        for membership in new:
            self.stdout.write(
                f"    + {membership.user.username} → "
                f"{membership.organization.name} ({membership.role})"
            )

    def _fill_content(self):
        for model, (path, author) in CONTENT.items():
            filled = 0
            if path:
                filled, _ = self._fill_from_path(model, path)
            if author:
                filled += self._fill_from_author(model.objects.all(), author)
            self._report(
                str(model._meta.verbose_name_plural),
                filled,
                model.objects.filter(organization__isnull=True),
            )

    def _fill_news(self):
        """Articles by a superuser are global on purpose, the rest are not."""
        news = News.objects.filter(author__is_superuser=False)
        filled = self._fill_from_author(news, "author")
        self._report("Новини", filled, news.filter(organization__isnull=True))

    # ── Helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _fill_from_path(model, path):
        """Copy the organisation found at ``path``; return (filled, rest)."""
        rows = model.objects.filter(organization__isnull=True)
        filled = 0
        org_ids = set(
            rows.filter(**{f"{path}__isnull": False})
            .order_by()
            .values_list(path, flat=True)
        )
        for org_id in org_ids:
            ids = list(rows.filter(**{path: org_id}).values_list("pk", flat=True))
            filled += model.objects.filter(pk__in=ids).update(organization_id=org_id)
        return filled, rows

    @staticmethod
    def _fill_from_author(rows, author):
        """Use the author's organisation when there is exactly one."""
        rows = rows.filter(organization__isnull=True)
        author_ids = set(
            rows.filter(~Q(**{author: None})).order_by().values_list(author, flat=True)
        )
        orgs_by_user: dict[int, set[int]] = {}
        for user_id, org_id in OrganizationMembership.objects.filter(
            user__in=author_ids, is_active=True
        ).values_list("user", "organization"):
            orgs_by_user.setdefault(user_id, set()).add(org_id)

        filled = 0
        for user_id, org_ids in orgs_by_user.items():
            if len(org_ids) == 1:
                filled += rows.filter(**{author: user_id}).update(
                    organization_id=org_ids.pop()
                )
        return filled

    def _report(self, title, filled, unresolved):
        unresolved = list(unresolved)
        self.stdout.write(f"{title}: заповнено {filled}, не визначено {len(unresolved)}")
        for row in unresolved:
            self.stdout.write(self.style.WARNING(f"    ? {self._label(row)}"))

    @staticmethod
    def _label(row):
        name = getattr(row, "username", None) or getattr(row, "title", None) or str(row)
        return f"{name} [{row.pk}]"
