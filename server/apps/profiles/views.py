# Imports
import os
import uuid
from typing import Dict, List

from apps.common.pagination import StandardPagination
from apps.common.renderers import GenericJSONRenderer
from apps.profiles.models import Profile
from apps.profiles.serializers import (
    AdminCreateUserSerializer,
    AdminUpdateProfileSerializer,
    AvatarUploadSerializer,
    ProfileSerializer,
    UpdateProfileSerializer,
)
from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist
from django.core.files.base import ContentFile
from django.db.models import Avg, OuterRef, Prefetch, QuerySet, Subquery
from django.http import Http404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, generics, permissions, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

# Get the user model
User = get_user_model()


def with_list_relations(qs: QuerySet) -> QuerySet:
    """Load everything ``ProfileSerializer`` reads in a fixed number of queries."""
    from apps.apartments.models import Residency
    from apps.ratings.models import Rating

    average = (
        Rating.objects.filter(rated_user=OuterRef("user"))
        .order_by()
        .values("rated_user")
        .annotate(average=Avg("rating"))
        .values("average")
    )
    return (
        qs.select_related("user")
        .annotate(rating_average=Subquery(average))
        .prefetch_related(
            "buildings",
            Prefetch(
                "user__residencies",
                queryset=Residency.objects.filter(is_primary=True).select_related(
                    "unit__entrance__building"
                ),
                to_attr="primary_residencies",
            ),
        )
    )


def _scope_profiles_to_user_orgs(qs: QuerySet, user) -> QuerySet:
    """Scope a ``Profile`` queryset to the caller's organisations.

    Strict multi-tenant isolation for the staff-only profile endpoints.
    Branches:

    * unauthenticated → empty queryset (defence-in-depth; callers also
      enforce ``IsAdminUser`` / ``IsAuthenticated``);
    * superuser → all profiles;
    * regular staff user → profiles whose ``user`` is an active member
      of at least one of the caller's active organisations.  A staff
      user without any active membership sees no profiles — there is
      no fallback.

    ``distinct()`` because a single profile may match multiple
    memberships when the staff user and target user co-belong to more
    than one organisation.
    """
    from apps.organizations.utils import get_user_organizations

    if not user.is_authenticated:
        return qs.none()
    if user.is_superuser:
        return qs
    user_orgs = get_user_organizations(user)
    return qs.filter(
        user__organization_memberships__organization__in=user_orgs,
        user__organization_memberships__is_active=True,
    ).distinct()


# ProfileListAPIView Class
class ProfileListAPIView(generics.ListAPIView):
    """ProfileListAPIView

    ProfileListAPIView class is used to list profiles.

    Extends:
        generics.ListAPIView

    Attributes:
        serializer_class (ProfileSerializer): The profile serializer class.
        renderer_classes (tuple): The renderer classes.
        pagination_class (StandardPagination): The pagination class.
        object_label (str): The object label.
        filter_backends (tuple): The filter backends.
        search_fields (tuple): The search fields.
        filterset_fields (tuple): The filter fields.

    Methods:
        get_queryset() -> List[Profile]: Get the queryset.
    """

    # Attributes
    serializer_class = ProfileSerializer
    renderer_classes = (GenericJSONRenderer,)
    pagination_class = StandardPagination
    object_label = "profiles"
    permission_classes = [permissions.IsAdminUser]  # GDPR: тільки staff бачить список мешканців
    filter_backends = (DjangoFilterBackend, filters.SearchFilter)
    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        # user__email ВИДАЛЕНО: GDPR — user enumeration через email пошук
    )
    filterset_fields = ("occupation", "gender", "country_of_origin")

    # Method to get the queryset
    def get_queryset(self) -> List[Profile]:
        """Get the queryset.

        Returns:
            List[Profile]: The queryset scoped to the caller's organisations.
        """

        # Tenant profiles scoped to the staff caller's organisations.
        base = (
            Profile.objects.select_related("user")
            .exclude(user__is_staff=True)
            .exclude(user__is_superuser=True)
            .filter(occupation=Profile.Occupation.TENANT)
        )
        return with_list_relations(
            _scope_profiles_to_user_orgs(base, self.request.user)
        )


# ProfileDetailAPIView Class
class ProfileDetailAPIView(generics.RetrieveAPIView):
    """ProfileDetailAPIView

    ProfileDetailAPIView class is used to retrieve a profile.

    Extends:
        generics.RetrieveAPIView

    Attributes:
        serializer_class (ProfileSerializer): The profile serializer class.
        renderer_classes (tuple): The renderer classes.
        object_label (str): The object label.

    Methods:
        get_queryset() -> QuerySet: Get the queryset.
        get_object() -> Profile: Get the object.

    Raises:
        Http404: If the profile does not exist.
    """

    # Attributes
    serializer_class = ProfileSerializer
    renderer_classes = (GenericJSONRenderer,)
    object_label = "profile"
    permission_classes = [permissions.IsAuthenticated]

    # Method to get the queryset
    def get_queryset(self) -> QuerySet:
        """Get the queryset.

        Returns:
            QuerySet: The queryset scoped to the caller's own user row.
        """

        # ``get_object`` pins to ``user=self.request.user``, so this
        # queryset is mostly decorative — but keeping it scoped to the
        # current user is defence-in-depth against any future subclass
        # that might change the lookup.
        return Profile.objects.select_related("user").filter(
            user=self.request.user,
        )

    # Method to get the object
    def get_object(self) -> Profile:
        """Get the object.

        Returns:
            Profile: The profile.

        Raises:
            Http404: If the profile does not exist.
        """

        # Try to get the profile
        try:
            # Return the profile
            return self.get_queryset().get(user=self.request.user)

        # If the profile does not exist
        except Profile.DoesNotExist:
            # Raise an Http404 error
            raise Http404("Profile does not exist")


# ProfileUpdateAPIView Class
class ProfileUpdateAPIView(generics.RetrieveUpdateAPIView):
    """ProfileUpdateAPIView

    ProfileUpdateAPIView class is used to update a profile.

    Extends:
        generics.RetrieveUpdateAPIView

    Attributes:
        serializer_class (UpdateProfileSerializer): The update profile serializer class.
        renderer_classes (tuple): The renderer classes.
        object_label (str): The object label.

    Methods:
        get_queryset() -> None: Get the queryset.
        get_object() -> Profile: Get the object.
        perform_update(serializer: UpdateProfileSerializer) -> Profile: Perform the update.
    """

    # Attributes
    serializer_class = UpdateProfileSerializer
    renderer_classes = (GenericJSONRenderer,)
    object_label = "profile"

    # Method to get the queryset
    def get_queryset(self) -> None:
        """Get the queryset.

        Returns:
            None
        """

        # Return an empty queryset
        return Profile.objects.none()

    # Method to get the object
    def get_object(self) -> Profile:
        """Get the object.

        Returns:
            Profile: The profile.
        """

        # Get or create the profile
        profile, _ = Profile.objects.get_or_create(user=self.request.user)

        # Return the profile
        return profile

    # Method to perform the update
    def perform_update(self, serializer: UpdateProfileSerializer) -> Profile:
        """Perform the update.

        Args:
            serializer (UpdateProfileSerializer): The update profile serializer.

        Returns:
            Profile: The profile.
        """

        # Get the user data
        user_data = serializer.validated_data.pop("user", {})

        # Save the profile
        profile = serializer.save()

        # Get the user and update the user
        User.objects.filter(id=self.request.user.id).update(**user_data)

        # Return the profile
        return profile


# AvatarUploadAPIView Class
class AvatarUploadAPIView(APIView):
    """AvatarUploadAPIView

    AvatarUploadAPIView class is used to upload an avatar.

    Extends:
        APIView

    Methods:
        patch(request: Request, *args: Dict, **kwargs: Dict) -> Response: Patch method.
        upload_avatar(request: Request, *args: Dict, **kwargs: Dict) -> Response: Upload the avatar.

    Raises:
        Http404: If the profile does not exist.
    """

    # Method to patch
    def patch(self, request: Request, *args: Dict, **kwargs: Dict) -> Response:
        """Method to patch.

        Args:
            request (Request): The request.
            *args (Dict): The arguments.
            **kwargs (Dict): The keyword arguments.

        Returns:
            Response: The response.
        """

        # Return the upload avatar method
        return self.upload_avatar(request, *args, **kwargs)

    # Method to upload the avatar
    def upload_avatar(self, request: Request, *args: Dict, **kwargs: Dict) -> Response:
        """Method to upload the avatar.

        Args:
            request (Request): The request.
            *args (Dict): The arguments.
            **kwargs (Dict): The keyword arguments.

        Returns:
            Response: The response.

        Raises:
            Http404: If the profile does not exist.
        """

        # Try to get the user profile
        try:
            profile = request.user.profile

        # If the profile does not exist
        except ObjectDoesNotExist:
            # Raise an Http404 error
            raise Http404("Profile does not exist")

        # Get the avatar upload serializer
        serializer = AvatarUploadSerializer(profile, data=request.data)

        # If the serializer is valid
        if serializer.is_valid():
            # Get the image
            image = serializer.validated_data.get("avatar")

            # If the image is None
            if image is None:
                # Return a response
                return Response(
                    {"avatar": ["This field is required."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Read the image content
            image_content = image.read()

            # Get the image extension
            ext = os.path.splitext(image.name)[1]

            # Generate a unique image name
            image_name = f"{uuid.uuid4()}{ext}"

            # Save the image
            profile.avatar.save(image_name, ContentFile(image_content))

            # Return a response
            return Response(
                {"message": "Avatar uploaded successfully"},
                status=status.HTTP_200_OK,
            )

        # Return a response
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )


# NonTenantProfileListAPIView Class
class NonTenantProfileListAPIView(generics.ListAPIView):
    """NonTenantProfileListAPIView

    NonTenantProfileListAPIView class is used to list non-tenant profiles.

    Extends:
        generics.ListAPIView

    Attributes:
        serializer_class (ProfileSerializer): The profile serializer class.
        renderer_classes (tuple): The renderer classes.
        pagination_class (StandardPagination): The pagination class.
        object_label (str): The object label.
        filter_backends (tuple): The filter backends.
        search_fields (tuple): The search fields.
        filterset_fields (tuple): The filter fields.

    Methods:
        get_queryset() -> List[Profile]: Get the queryset.
    """

    # Attributes
    serializer_class = ProfileSerializer
    renderer_classes = (GenericJSONRenderer,)
    pagination_class = StandardPagination
    object_label = "non_tenant_profiles"
    permission_classes = [permissions.IsAdminUser]  # GDPR: тільки staff бачить список персоналу
    filter_backends = (DjangoFilterBackend, filters.SearchFilter)
    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        # user__email ВИДАЛЕНО: GDPR — user enumeration через email пошук
    )
    filterset_fields = ("occupation", "gender", "country_of_origin")

    # Method to get the queryset
    def get_queryset(self) -> List[Profile]:
        """Get the queryset.

        Returns:
            List[Profile]: The queryset scoped to the caller's organisations.
        """

        # Non-tenant (staff/personnel) profiles scoped to the caller's
        # organisations — staff from another organisation remain hidden.
        base = (
            Profile.objects.select_related("user")
            .exclude(user__is_staff=True)
            .exclude(user__is_superuser=True)
            .exclude(occupation=Profile.Occupation.TENANT)
        )
        return with_list_relations(
            _scope_profiles_to_user_orgs(base, self.request.user)
        )


# ProfileAdminListAPIView Class
class ProfileAdminListAPIView(generics.ListAPIView):
    """ProfileAdminListAPIView

    ProfileAdminListAPIView class is used by staff to list all profiles,
    including staff and superuser profiles.

    Extends:
        generics.ListAPIView

    Attributes:
        serializer_class (ProfileSerializer): The profile serializer class.
        renderer_classes (tuple): The renderer classes.
        pagination_class (StandardPagination): The pagination class.
        object_label (str): The object label.
        permission_classes (list): The list of permission classes.
        filter_backends (tuple): The filter backends.
        search_fields (tuple): The search fields.
        filterset_fields (tuple): The filter fields.

    Methods:
        get_queryset() -> List[Profile]: Get the queryset.
    """

    # Attributes
    serializer_class = ProfileSerializer
    renderer_classes = (GenericJSONRenderer,)
    pagination_class = StandardPagination
    object_label = "profiles"
    permission_classes = [permissions.IsAdminUser]
    filter_backends = (DjangoFilterBackend, filters.SearchFilter)
    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        "user__email",
    )
    filterset_fields = ("occupation", "gender", "country_of_origin")

    # Method to get the queryset
    def get_queryset(self) -> List[Profile]:
        """Get the queryset.

        Returns:
            List[Profile]: All profiles (including staff) scoped to the
            caller's organisations.
        """

        # All profiles — staff, tenants, the lot — but scoped to the
        # caller's organisations.  Cross-tenant profile enumeration is
        # the exact leak this view was exposing before.
        base = Profile.objects.select_related("user").all()
        return with_list_relations(
            _scope_profiles_to_user_orgs(base, self.request.user)
        )


# ProfileAdminUpdateAPIView Class
class ProfileAdminUpdateAPIView(generics.RetrieveUpdateAPIView):
    """ProfileAdminUpdateAPIView

    ProfileAdminUpdateAPIView class is used by staff to update any profile
    identified by slug.

    Extends:
        generics.RetrieveUpdateAPIView

    Attributes:
        serializer_class (UpdateProfileSerializer): The update profile serializer class.
        renderer_classes (tuple): The renderer classes.
        object_label (str): The object label.
        permission_classes (list): The list of permission classes.
        lookup_field (str): The lookup field.
        http_method_names (list): Allowed HTTP methods.
    """

    # Attributes
    serializer_class = AdminUpdateProfileSerializer
    renderer_classes = (GenericJSONRenderer,)
    object_label = "profile"
    permission_classes = [permissions.IsAdminUser]
    lookup_field = "slug"
    http_method_names = ["get", "patch"]

    def get_queryset(self):
        """Return profiles scoped to the caller's organisations.

        Prevents cross-tenant profile update via slug enumeration.
        """
        base = Profile.objects.select_related("user").all()
        return _scope_profiles_to_user_orgs(base, self.request.user)


class AdminCreateUserAPIView(generics.CreateAPIView):
    serializer_class = AdminCreateUserSerializer
    permission_classes = [permissions.IsAdminUser]
    renderer_classes = (GenericJSONRenderer,)
    object_label = "profile"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        profile = Profile.objects.get(user=user)
        profile_data = ProfileSerializer(profile, context={"request": request}).data
        return Response(profile_data, status=status.HTTP_201_CREATED)
