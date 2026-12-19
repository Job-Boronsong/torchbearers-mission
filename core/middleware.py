from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse

API_PASSWORD_CHANGE_ALLOWED_PREFIXES = (
    "/api/auth/",
    "/api/home/",
    "/api/projects/",
    "/api/blog/",
    "/api/about/",
    "/api/footer/",
    "/api/stats/",
    "/api/contact/",
    "/api/volunteer/",
    "/api/newsletter/",
)


class ForcePasswordChangeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.user.is_authenticated
            and hasattr(request.user, "userprofile")
            and request.user.userprofile.must_change_password
        ):
            if request.path.startswith("/api/"):
                if not request.path.startswith(API_PASSWORD_CHANGE_ALLOWED_PREFIXES):
                    response = JsonResponse(
                        {
                            "error": "You must change your password before accessing missionary reports.",
                            "must_change_password": True,
                            "password_change_url": reverse("password_change"),
                        },
                        status=403,
                    )
                    response["Cache-Control"] = "no-store, private"
                    response["Pragma"] = "no-cache"
                    return response
                return self.get_response(request)

            allowed_urls = [
                reverse("password_change"),
                reverse("password_change_done"),
                reverse("admin:logout"),
            ]

            if request.path not in allowed_urls:
                return redirect("password_change")

        return self.get_response(request)

