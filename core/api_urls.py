from django.urls import path
from . import api_views, kobo_api_views, report_api_views

urlpatterns = [
    path("home/", api_views.api_home, name="api_home"),
    path("projects/", api_views.api_project_list, name="api_project_list"),
    path("projects/<slug:slug>/", api_views.api_project_detail, name="api_project_detail"),
    path("blog/", api_views.api_blog_list, name="api_blog_list"),
    path("blog/<slug:slug>/", api_views.api_blog_detail, name="api_blog_detail"),
    path("about/", api_views.api_about, name="api_about"),
    path("footer/", api_views.api_footer, name="api_footer"),
    path("contact/", api_views.api_contact, name="api_contact"),
    path("volunteer/", api_views.api_volunteer, name="api_volunteer"),
    path("newsletter/subscribe/", api_views.api_newsletter_subscribe, name="api_newsletter_subscribe"),
    path("newsletter/unsubscribe/<uuid:token>/", api_views.api_newsletter_unsubscribe, name="api_newsletter_unsubscribe"),
    path("stats/", api_views.api_stats, name="api_stats"),

    # Session authentication for missionary reporting
    path("auth/csrf/", report_api_views.api_auth_csrf, name="api_auth_csrf"),
    path("auth/me/", report_api_views.api_auth_me, name="api_auth_me"),
    path("auth/login/", report_api_views.api_auth_login, name="api_auth_login"),
    path("auth/logout/", report_api_views.api_auth_logout, name="api_auth_logout"),

    # Private missionary discipleship reports
    path("reports/", report_api_views.api_missionary_reports, name="api_missionary_reports"),
    path("reports/<int:report_id>/", report_api_views.api_missionary_report_detail, name="api_missionary_report_detail"),

    # Authorized mission reviewer endpoints
    path("reports/review/", report_api_views.api_review_reports, name="api_review_reports"),
    path("reports/review/export/", report_api_views.api_review_reports_export, name="api_review_reports_export"),
    path("reports/review/compliance/", report_api_views.api_review_compliance, name="api_review_compliance"),
    path("reports/review/<int:report_id>/", report_api_views.api_review_report_detail, name="api_review_report_detail"),
    path("reports/review/<int:report_id>/acknowledge/", report_api_views.api_review_report_acknowledge, name="api_review_report_acknowledge"),

      # KoboToolbox integration (Option A config status + Option B webhook & REST sync)
      path("kobo/config/", kobo_api_views.api_kobo_config, name="api_kobo_config"),
      path("kobo/webhook/", kobo_api_views.api_kobo_webhook, name="api_kobo_webhook"),
      path("kobo/sync/", kobo_api_views.api_kobo_sync, name="api_kobo_sync"),
    ]
    