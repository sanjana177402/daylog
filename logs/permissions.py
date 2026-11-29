from django.contrib.auth import get_user_model
from django.http import Http404
from django.shortcuts import get_object_or_404

from .models import FriendLink

User = get_user_model()


def get_shared_link_or_404(viewer, username):
    """
    Return the accepted FriendLink that lets `viewer` see `username`'s log,
    or raise 404. A pending invite, a removed link and a stranger all give
    the same 404, so nothing leaks about whether the account exists.
    """
    owner = get_object_or_404(User, username=username)
    link = (
        FriendLink.objects.filter(owner=owner, viewer=viewer, status=FriendLink.ACCEPTED)
        .select_related("owner")
        .first()
    )
    if link is None:
        raise Http404("Not found")
    return link


def get_shared_owner_or_404(viewer, username):
    return get_shared_link_or_404(viewer, username).owner
