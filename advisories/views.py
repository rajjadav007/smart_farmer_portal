"""Read-only agricultural advisory viewing for farmers."""

from django.shortcuts import render

from accounts.decorators import farmer_required
from advisories.services import AdvisoryService


@farmer_required
def advisory_list_view(request):
    """Display all published, currently valid advisories."""
    advisories = AdvisoryService().list_published_valid()
    return render(
        request,
        "farmer/advisories/list.html",
        {"current_user": request.current_user, "advisories": advisories},
    )


@farmer_required
def advisory_detail_view(request, advisory_id: str):
    """Display details of a single published, currently valid advisory."""
    advisory = AdvisoryService().get_published_valid_by_id(advisory_id)
    if not advisory:
        return render(request, "farmer/not_found.html", {"item_name": "Advisory"}, status=404)
    return render(
        request,
        "farmer/advisories/detail.html",
        {"current_user": request.current_user, "advisory": advisory},
    )
