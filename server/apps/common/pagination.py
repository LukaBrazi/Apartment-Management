"""Shared pagination for list endpoints."""
from rest_framework.pagination import PageNumberPagination


def stable_order(queryset):
    """Append the primary key to the ordering of ``queryset``.

    Rows that tie on the ordering fields (bulk-created ones share
    ``created_at``) may come in a different order for every page, so some
    get repeated and others never show up.
    """
    query = getattr(queryset, "query", None)
    if query is None or query.is_sliced or query.combinator:
        return queryset
    ordering = query.order_by
    if not ordering and query.default_ordering:
        ordering = queryset.model._meta.ordering
    if {"pk", "-pk", "?"} & set(ordering):
        return queryset
    return queryset.order_by(*ordering, "pk")


class StandardPagination(PageNumberPagination):
    """Ten rows a page; clients may ask for up to a hundred."""

    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100

    def paginate_queryset(self, queryset, request, view=None):
        return super().paginate_queryset(stable_order(queryset), request, view)
