from django import template

register = template.Library()


@register.filter
def lookup(mapping, key):
    """``{{ counts|lookup:status }}`` - read a dict entry by a variable key."""
    return mapping.get(key, 0) if hasattr(mapping, "get") else 0

