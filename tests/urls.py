from django.urls import include, path

urlpatterns = [
    path("posts/api/", include("stapel_posts.urls")),
    path("cdn/", include("stapel_cdn.urls")),
]
