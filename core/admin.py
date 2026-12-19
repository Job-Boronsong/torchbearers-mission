from django.urls import path, reverse
from django.shortcuts import render, redirect, get_object_or_404
import csv
from datetime import datetime
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import admin, messages
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils.html import format_html
from django.utils.html import mark_safe
from django.utils.html import escape
from django.utils.timezone import now
from django.utils import timezone
from django import forms
from django.forms import modelformset_factory

from adminsortable2.admin import SortableAdminMixin

from .models import (
    MissionVision,
    DirectorMessage,
    Project,
    BlogPost,
    Volunteer,
    Donation,
    ContactMessage,
    Newsletter,
    NewsletterAllowedDomain,
    NewsletterSubscriber,
    NewsletterOpen, NewsletterClick,
    FooterContent,
    TeamMember,
    WhoWeAre,
    Article,
    CarouselSlide,
    LoginAudit,
    DiscipleshipReport,
    MANDATORY_INDICATOR_FIELDS,
    OPTIONAL_INDICATOR_FIELDS,
    NARRATIVE_INDICATOR_FIELDS,
)
from .report_api_views import build_discipleship_csv_response, user_can_review_reports

from django.contrib.admin import AdminSite
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from .models import UserProfile


# =====================================================
# USER PROFILE INLINE — security & missionary reporting roles
# =====================================================
class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name = "Security & Reporting Access"
    verbose_name_plural = "Security & Reporting Access"
    fields = (
        "must_change_password",
        "is_missionary",
        "is_report_reviewer",
        "default_ministry_context",
    )


class UserAdmin(BaseUserAdmin):
    inlines = (UserProfileInline,)


admin.site.unregister(User)
admin.site.register(User, UserAdmin)


# =====================================================
# ABOUT US — COMBINED FORMS
# =====================================================
class MissionVisionForm(forms.ModelForm):
    class Meta:
        model = MissionVision
        fields = ['hero_image', 'hero_title', 'hero_subtitle', 'vision_and_purpose', 'statement_of_faith']
        widgets = {
            'hero_title': forms.TextInput(attrs={'style': 'width:100%'}),
            'hero_subtitle': forms.TextInput(attrs={'style': 'width:100%'}),
            'vision_and_purpose': forms.Textarea(attrs={'rows': 6}),
            'statement_of_faith': forms.Textarea(attrs={'rows': 6}),
        }

class WhoWeAreForm(forms.ModelForm):
    class Meta:
        model = WhoWeAre
        fields = ['title', 'content']
        widgets = {
            'title': forms.TextInput(attrs={'style': 'width:100%'}),
            'content': forms.Textarea(attrs={'rows': 8}),
        }

def about_us_admin_view(request):
    mv  = MissionVision.objects.first()
    who = WhoWeAre.objects.first()

    if request.method == 'POST':
        mv_form  = MissionVisionForm(request.POST, request.FILES, instance=mv, prefix='mv')
        who_form = WhoWeAreForm(request.POST, instance=who, prefix='who')

        if mv_form.is_valid() and who_form.is_valid():
            mv_form.save()
            who_form.save()
            messages.success(request, 'About Us page saved successfully.')
            return redirect(request.path)
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        mv_form  = MissionVisionForm(instance=mv, prefix='mv')
        who_form = WhoWeAreForm(instance=who, prefix='who')

    return render(request, 'admin/about_us_combined.html', {
        'mv_form':      mv_form,
        'who_form':     who_form,
        'title':        'About Us Page',
        'site_header':  admin.site.site_header,
        'has_permission': True,
        'opts': type('opts', (), {'app_label': 'core', 'verbose_name': 'About Us'})(),
    })


# =====================================================
# CUSTOM ADMIN SITE — grouping + branding
# =====================================================
class TorchbearersAdminSite(AdminSite):
    site_header = "Torchbearers Missions Admin"
    site_title = "Torchbearers Admin Portal"
    index_title = "Welcome to Torchbearers Missions Dashboard"

    def index(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context['stats'] = {
            'blog_posts':             BlogPost.objects.count(),
            'projects':               Project.objects.filter(is_active=True).count(),
            'team_members':           TeamMember.objects.filter(is_active=True).count(),
            'volunteers':             Volunteer.objects.count(),
            'donations':              Donation.objects.count(),
            'contact_messages':       ContactMessage.objects.filter(is_read=False).count(),
            'newsletter_subscribers': NewsletterSubscriber.objects.filter(is_active=True).count(),
        }
        return super().index(request, extra_context)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('about-us/', self.admin_view(about_us_admin_view), name='about_us_page'),
        ]
        return custom_urls + urls

    def get_app_list(self, request, app_label=None):
        app_list = super().get_app_list(request, app_label)

        hidden_model_names = {'MissionVision', 'WhoWeAre', 'Article'}

        for app in app_list:
            app['models'] = [m for m in app['models'] if m['object_name'] not in hidden_model_names]

        app_list = [a for a in app_list if a['models']]

        # Single "About Us Page" entry at the top
        app_list.insert(0, {
            'name': 'About Us',
            'app_label': 'about_us',
            'app_url': '/admin/about-us/',
            'has_module_perms': True,
            'models': [{
                'name': 'About Us Page',
                'object_name': 'AboutUsPage',
                'admin_url': '/admin/about-us/',
                'add_url': None,
                'view_only': False,
            }],
        })

        return app_list


# Replace default admin site class in-place so all @admin.register() decorators work
admin.site.__class__ = TorchbearersAdminSite
admin.site.site_header = "Torchbearers Missions Admin"
admin.site.site_title  = "Torchbearers Admin Portal"
admin.site.index_title = "Welcome to Torchbearers Missions Dashboard"


# =====================================================
# DONATIONS
# =====================================================
@admin.register(Donation)
class DonationAdmin(admin.ModelAdmin):
    list_display = ("donor_name", "email", "amount", "payment_method", "is_verified", "created_at")
    list_filter = ("payment_method", "is_verified", "created_at")
    search_fields = ("donor_name", "email", "transaction_id")
    readonly_fields = ("transaction_id", "created_at")



# =====================================================
# VOLUNTEERS
# =====================================================
@admin.register(Volunteer)
class VolunteerAdmin(admin.ModelAdmin):
    list_display = ("full_name", "email", "phone", "created_at")
    list_filter = ("created_at",)


# =====================================================
# PROJECTS
# =====================================================
@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("title", "is_active", "created_at")
    list_filter = ("is_active", "created_at")
    search_fields = ("title",)
    prepopulated_fields = {"slug": ("title",)}


# =====================================================
# BLOG POSTS
# =====================================================
@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "is_published",
        "created_at",
        "feature_image_preview",
    )
    list_filter = ("is_published", "created_at")
    search_fields = ("title", "content")
    prepopulated_fields = {"slug": ("title",)}
    readonly_fields = ("feature_image_preview",)

    fieldsets = (
        ("Content", {
            "fields": ("title", "slug", "content", "feature_image")
        }),
        ("SEO", {
            "fields": ("seo_title", "seo_description"),
        }),
        ("Publishing", {
            "fields": ("is_published",),
        }),
    )

    def feature_image_preview(self, obj):
        if obj.feature_image:
            return format_html(
                '<img src="{}" style="max-height:120px;border-radius:6px;" />',
                obj.feature_image.url,
            )
        return "—"


# =====================================================
# CONTACT MESSAGES
# =====================================================
@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "subject", "is_read", "created_at")
    list_filter = ("is_read", "created_at")
    search_fields = ("name", "email", "subject")


# =====================================================
# TEAM MEMBERS
# =====================================================
# DIRECTOR'S MESSAGE
# =====================================================
@admin.register(DirectorMessage)
class DirectorMessageAdmin(admin.ModelAdmin):
    list_display = ("name", "title", "is_active")
    fields = ("name", "title", "photo", "message", "is_active")


# =====================================================
@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = ("name", "role", "order", "is_active")
    list_editable = ("order", "is_active")


# =====================================================
# FOOTER CONTENT
# =====================================================
@admin.register(FooterContent)
class FooterContentAdmin(admin.ModelAdmin):
    list_display = ("email", "phone", "whatsapp")


# =====================================================
# CAROUSEL SLIDES
# =====================================================
@admin.register(CarouselSlide)
class CarouselSlideAdmin(SortableAdminMixin, admin.ModelAdmin):
    list_display = ("image_preview", "title", "is_active")
    list_editable = ("is_active",)
    readonly_fields = ("image_preview",)
    ordering = ("order",)

    def image_preview(self, obj):
        if obj.image:
            return format_html(
                '<img src="{}" style="height:80px;border-radius:6px;" />',
                obj.image.url,
            )
        return "No Image"


# =====================================================
# LOGIN AUDITS
# =====================================================
@admin.register(LoginAudit)
class LoginAuditAdmin(admin.ModelAdmin):
    list_display = ("user", "ip_address", "successful", "timestamp")
    list_filter = ("successful", "timestamp")



# =====================================================
# EXPORT CSV ACTION
# =====================================================
@admin.action(description="Export active subscribers (CSV)")
def export_newsletter_csv(modeladmin, request, queryset):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="newsletter_subscribers.csv"'

    writer = csv.writer(response)
    writer.writerow(["Email", "Subscribed At"])

    for sub in queryset.filter(is_active=True):
        writer.writerow([sub.email, sub.subscribed_at])

    return response


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(admin.ModelAdmin):
    list_display = ("email", "subscribed_at", "is_active")
    search_fields = ("email",)
    list_filter = ("is_active",)
    actions = [export_newsletter_csv]


@admin.register(NewsletterAllowedDomain)
class NewsletterAllowedDomainAdmin(admin.ModelAdmin):
    list_display = ("domain", "created_at")
    search_fields = ("domain",)
    readonly_fields = ("created_at",)
    ordering = ("domain",)


# =====================================================
# NEWSLETTER ADMIN
# =====================================================
@admin.register(Newsletter)
class NewsletterAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "subject",
        "created_at",
        "sent",
        "open_count",
        "click_count",
    )

    readonly_fields = ("created_at", "preview")
    fields = ("title", "subject", "body", "preview")
    actions = ("send_newsletter_action",)

    # =========================
    # PREVIEW
    # =========================
    def preview(self, obj):
        if not obj.pk:
            return "Save the newsletter to preview it."

        html = render_to_string(
            "newsletter/email_wrapper.html",
            {
                "subject": obj.subject,
                "body": obj.body,
                "first_name": "Subscriber",
                "year": timezone.now().year,
                "unsubscribe_url": "#",
            }
        )

        return format_html(
            '<iframe style="width:100%;height:500px;border:1px solid #ccc;" srcdoc="{}"></iframe>',
            html,
        )

    preview.short_description = "Newsletter Preview"

    # =========================
    # ACTION BUTTON
    # =========================
    def send_newsletter_action(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(
                request,
                "Select exactly ONE newsletter.",
                level=messages.ERROR,
            )
            return

        newsletter = queryset.first()
        return redirect("admin:newsletter_send", newsletter.id)

    send_newsletter_action.short_description = "Send newsletter"

    # =========================
    # CUSTOM URL
    # =========================
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "send/<int:newsletter_id>/",
                self.admin_site.admin_view(self.send_newsletter_view),
                name="newsletter_send",
            ),
        ]
        return custom_urls + urls

    # =========================
    # SEND VIEW (OPTION A CORE)
    # =========================
    def send_newsletter_view(self, request, newsletter_id):
        newsletter = get_object_or_404(Newsletter, id=newsletter_id)
        subscribers = NewsletterSubscriber.objects.filter(is_active=True)

        if request.method == "POST":
            selected_ids = request.POST.getlist("subscribers")

            if not selected_ids:
                self.message_user(request, "Select at least one subscriber.", messages.ERROR)
                return redirect(request.path)

            sent = 0
            for sub in subscribers.filter(id__in=selected_ids):

                unsubscribe_url = request.build_absolute_uri(
                    reverse("core:newsletter_unsubscribe", args=[sub.unsubscribe_token])
                )

                open_pixel = request.build_absolute_uri(
                    reverse("core:newsletter_open_pixel", args=[newsletter.id, sub.id])
                )

                # 🔑 THIS IS OPTION A
                html_body = render_to_string(
                    "newsletter/email_wrapper.html",
                    {
                        "subject": newsletter.subject,
                        "body": newsletter.body,
                        "first_name": sub.first_name or "Friend",
                        "year": timezone.now().year,
                        "unsubscribe_url": unsubscribe_url,
                    }
                ) + f'<img src="{open_pixel}" width="1" height="1" style="display:none;">'

                email = EmailMultiAlternatives(
                    subject=newsletter.subject,
                    body="Please view this email in an HTML-compatible client.",
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    to=[sub.email],
                )

                email.attach_alternative(html_body, "text/html")
                email.extra_headers = {
                    "List-Unsubscribe": f"<{unsubscribe_url}>"
                }

                email.send()
                sent += 1

            newsletter.sent = True
            newsletter.save(update_fields=["sent"])

            self.message_user(
                request,
                f"Newsletter sent to {sent} subscribers.",
                messages.SUCCESS,
            )
            return redirect("admin:core_newsletter_changelist")

        return render(
            request,
            "admin/newsletter_select_subscribers.html",
            {
                "newsletter": newsletter,
                "subscribers": subscribers,
            },
        )

    # =========================
    # ANALYTICS
    # =========================
    def open_count(self, obj):
        return NewsletterOpen.objects.filter(newsletter=obj).count()

    def click_count(self, obj):
        return NewsletterClick.objects.filter(newsletter=obj).count()

    open_count.short_description = "Opens"
    click_count.short_description = "Clicks"


# =====================================================
# DISCIPLESHIP REPORTS (Authorized Reviewers Only)
# =====================================================
@admin.action(description="Export selected submitted/reviewed reports (CSV)")
def export_discipleship_reports_csv(modeladmin, request, queryset):
    if not user_can_review_reports(request.user):
        return HttpResponse(
            "Authorized mission reviewer permission is required.",
            status=403,
            content_type="text/plain; charset=utf-8",
        )
    allowed_qs = queryset.filter(
        status__in=(
            DiscipleshipReport.STATUS_SUBMITTED,
            DiscipleshipReport.STATUS_REVIEWED,
        )
    ).select_related("missionary", "reviewed_by")
    return build_discipleship_csv_response(
        allowed_qs,
        filename="discipleship-reports-selected.csv",
        mode="reports",
    )


@admin.register(DiscipleshipReport)
class DiscipleshipReportAdmin(admin.ModelAdmin):
    actions = [export_discipleship_reports_csv]
    list_display = (
        "reporting_period_display",
        "missionary_display",
        "church_context",
        "status",
        "submitted_at",
        "reviewed_by",
    )
    list_filter = ("status", "reporting_period", "submitted_at")
    search_fields = (
        "missionary_name",
        "church_context",
        "missionary__username",
        "missionary__first_name",
        "missionary__last_name",
    )
    ordering = ("-reporting_period", "-submitted_at")
    readonly_fields = (
        "missionary",
        "missionary_name",
        "reporting_period",
        "church_context",
        "submitted_at",
        "reviewed_by",
        "reviewed_at",
        "created_at",
        "updated_at",
        *MANDATORY_INDICATOR_FIELDS,
        *OPTIONAL_INDICATOR_FIELDS,
        *NARRATIVE_INDICATOR_FIELDS,
    )
    fieldsets = (
        ("Reporting Context", {
            "fields": (
                "missionary",
                "missionary_name",
                "reporting_period",
                "church_context",
                "submitted_at",
            )
        }),
        ("Mandatory Indicators (14)", {
            "fields": MANDATORY_INDICATOR_FIELDS,
        }),
        ("Optional Indicators (14)", {
            "fields": OPTIONAL_INDICATOR_FIELDS,
        }),
        ("Narrative Indicators (4)", {
            "fields": NARRATIVE_INDICATOR_FIELDS,
        }),
        ("Mission Review", {
            "fields": ("status", "reviewer_notes", "reviewed_by", "reviewed_at"),
        }),
    )

    def reporting_period_display(self, obj):
        return obj.reporting_period_str
    reporting_period_display.short_description = "Reporting Period"
    reporting_period_display.admin_order_field = "reporting_period"

    def missionary_display(self, obj):
        return obj.missionary_name or obj.missionary.get_full_name() or obj.missionary.username
    missionary_display.short_description = "Missionary"

    def has_module_permission(self, request):
        return user_can_review_reports(request.user)

    def has_view_permission(self, request, obj=None):
        return user_can_review_reports(request.user)

    def has_change_permission(self, request, obj=None):
        return user_can_review_reports(request.user)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return bool(request.user and request.user.is_superuser)

    def get_queryset(self, request):
        qs = super().get_queryset(request).select_related("missionary", "reviewed_by")
        if not user_can_review_reports(request.user):
            return qs.none()
        return qs.filter(
            status__in=(
                DiscipleshipReport.STATUS_SUBMITTED,
                DiscipleshipReport.STATUS_REVIEWED,
            )
        )

    def save_model(self, request, obj, form, change):
        if obj.status == DiscipleshipReport.STATUS_REVIEWED:
            obj.reviewed_by = request.user
            obj.reviewed_at = timezone.now()
        super().save_model(request, obj, form, change)
