from django.urls import include, path, re_path

from trips.api.views import spa_index

urlpatterns = [
    path("api/", include("trips.api.urls")),
    # Everything else is the React single-page app.
    re_path(r"^(?!api/|static/|assets/).*$", spa_index, name="spa"),
]
