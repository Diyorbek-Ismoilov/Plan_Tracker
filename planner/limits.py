"""Stop one visitor from using up the free AI quota."""

from contextvars import ContextVar

from django.conf import settings
from django.core.cache import cache

# Who is asking: set for web requests, None in the shell.
visitor = ContextVar("visitor", default=None)

HOUR = 60 * 60


def _key():
    return f"ai-uses:{visitor.get()}"


def used_up():
    return visitor.get() is not None and (
        cache.get(_key(), 0) >= settings.AI_LIMIT_PER_HOUR
    )


def count():
    """Count one AI request. The hour starts at the visitor's first one."""
    if visitor.get() is None:
        return
    cache.add(_key(), 0, HOUR)
    cache.incr(_key())


class LimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # By network address, because clearing cookies would reset a session.
        token = visitor.set(request.META.get(settings.CLIENT_IP_HEADER, ""))
        try:
            return self.get_response(request)
        finally:
            visitor.reset(token)
