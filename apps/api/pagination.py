from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """?page=2&page_size=50 The max_page_size stops clients from pulling huge pages."""

    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100
