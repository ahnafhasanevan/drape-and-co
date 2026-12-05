from .services import navigation_collections


def collection_navigation(request):
    return {"navigation_collections": navigation_collections()}
