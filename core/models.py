from django_ckeditor_5.fields import CKEditor5Field
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
import uuid
from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils.text import slugify
from django.utils import timezone
from django.utils.html import mark_safe, strip_tags
from .utils.image import optimize_image
from PIL import Image
from io import BytesIO
from django.core.files.base import ContentFile
import re


# =========================
# Mission & Vision
# =========================
class MissionVision(models.Model):
    hero_image = models.ImageField(upload_to='about/', blank=True, null=True, help_text="Background image for the About Us hero section")
    hero_title = models.CharField(max_length=200, default="About Us", help_text="Main heading shown on the About Us hero")
    hero_subtitle = models.CharField(max_length=400, blank=True, default="A community dedicated to shining light in dark places.", help_text="Subtitle shown below the heading")
    vision_and_purpose = models.TextField()
    statement_of_faith = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "Mission Vision & Faith"


# =========================
# Director's Message
# =========================
class DirectorMessage(models.Model):
    name = models.CharField(max_length=100, default="Director")
    title = models.CharField(max_length=100, default="Executive Director")
    photo = models.ImageField(upload_to='director/', blank=True, null=True)
    message = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Director's Message"
        verbose_name_plural = "Director's Message"

    def __str__(self):
        return f"Message from {self.name}"


# =========================
# Projects
# =========================
class Project(models.Model):
    title = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True)
    description = CKEditor5Field("Description", config_name="default")
    feature_image = models.ImageField(upload_to='projects/', blank=True, null=True)
    is_active = models.BooleanField(default=True)
    show_donate = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


# =========================
# Blog
# =========================
class BlogPost(models.Model):
    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, blank=True)
    content = CKEditor5Field("Content", config_name="default")
    feature_image = models.ImageField(upload_to='blog/', blank=True, null=True)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    seo_title = models.CharField(max_length=60, blank=True, help_text="Recommend: 50-60 characters")
    seo_description = models.CharField(max_length=160, blank=True, help_text="Recommend: 150-160 characters")


    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


# =========================
# Volunteers 
# =========================
class Volunteer(models.Model):
    full_name = models.CharField(max_length=200)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=30)
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.full_name


# =========================
# Donations
# =========================
validate_flutterwave_transaction_id = RegexValidator(
    regex=r"\A[0-9]{1,100}\Z",
    message="Transaction ID must contain only ASCII digits.",
)


class Donation(models.Model):
    PAYMENT_METHODS = (
        ('momo', 'Mobile Money'),
        ('card', 'Visa Card'),
    )

    MOMO_NETWORKS = (
        ('mtn', 'MTN MoMo'),
        ('telecel', 'Telecel Cash'),
    )

    donor_name = models.CharField(max_length=200, blank=True)
    email = models.EmailField()
    phone_number = models.CharField(max_length=20, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=10, choices=PAYMENT_METHODS)
    momo_network = models.CharField(max_length=10, choices=MOMO_NETWORKS, blank=True)
    transaction_id = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True,
        validators=[validate_flutterwave_transaction_id],
    )
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"GHS {self.amount} - {self.payment_method}"


# =========================
# Contact Messages
# =========================
class ContactMessage(models.Model):
    name = models.CharField(max_length=200)
    email = models.EmailField()
    subject = models.CharField(max_length=200)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.subject} - {self.name}"


# =========================
# Team Members
# =========================
class TeamMember(models.Model):
    name = models.CharField(max_length=100)
    role = models.CharField(max_length=100)
    photo = models.ImageField(upload_to='team/', blank=True, null=True)
    facebook = models.URLField(blank=True, null=True)
    twitter = models.URLField(blank=True, null=True)
    linkedin = models.URLField(blank=True, null=True)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return self.name

# =========================
# Footer Content
# =========================
class FooterContent(models.Model):
    address = models.CharField(max_length=255)
    email = models.EmailField()
    phone = models.CharField(max_length=255)

    whatsapp = models.CharField(
        max_length=20,
        help_text="International format e.g. 233XXXXXXXXX"
    )

    facebook = models.URLField(blank=True)
    twitter = models.URLField(blank=True)
    linkedin = models.URLField(blank=True)

    map_embed = models.TextField(
        help_text="Paste Google Maps iframe code here"
    )

    def __str__(self):
        return "Footer Content"



class Article(models.Model):
    CATEGORY_CHOICES = (
        ('blog', 'Blog'),
        ('project', 'Project'),
    )

    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    title = models.CharField(max_length=255)
    subtitle = models.CharField(max_length=255, blank=True)
    author = models.CharField(max_length=100, blank=True)
    featured_image = models.ImageField(upload_to='articles/', blank=True)
    content = models.TextField()  # rich text later
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class CarouselSlide(models.Model):

    LAYOUT_CHOICES = (
        ("center", "Center"),
        ("left", "Left aligned"),
        ("right", "Right aligned"),
    )

    title = models.CharField(max_length=200)
    subtitle = models.TextField(blank=True)
    image = models.ImageField(upload_to="carousel/")
    button_text = models.CharField(max_length=100, blank=True)
    button_link = models.URLField(blank=True)
    layout = models.CharField(
        max_length=10,
        choices=LAYOUT_CHOICES,
        default="center"
    )
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

        if self.image:
            img = Image.open(self.image)
            img = img.convert("RGB")

            # Resize (safe for large screens)
            img.thumbnail((1920, 1080))

            buffer = BytesIO()
            img.save(buffer, format="WEBP", quality=80)

            self.image.save(
                self.image.name.split(".")[0] + ".webp",
                ContentFile(buffer.getvalue()),
                save=False
            )

            super().save(update_fields=["image"])

    def __str__(self):
        return self.title




class WhoWeAre(models.Model):
    title = models.CharField(
        max_length=200,
        default="Who We Are"
    )

    content = models.TextField(
        help_text="Main description for Who We Are section"
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Who We Are"
        verbose_name_plural = "Who We Are"

    def __str__(self):
        return self.title


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    must_change_password = models.BooleanField(default=True)
    is_missionary = models.BooleanField(
        default=False,
        help_text="Grants access to submit and manage monthly discipleship reports.",
    )
    is_report_reviewer = models.BooleanField(
        default=False,
        help_text="Grants access to review submitted monthly discipleship reports.",
    )
    default_ministry_context = models.CharField(
        max_length=200,
        blank=True,
        help_text="Optional default church or ministry context prefilled on new reports.",
    )
      ROLE_MISSIONARY = "missionary"
      ROLE_ASSISTANT_SECRETARY = "assistant_secretary"
      ROLE_MISSION_SECRETARY = "mission_secretary"
      ROLE_CHOICES = (
          (ROLE_MISSIONARY, "Missionary"),
          (ROLE_ASSISTANT_SECRETARY, "Assistant Mission Secretary"),
          (ROLE_MISSION_SECRETARY, "Mission Secretary"),
      )
      role = models.CharField(max_length=32, choices=ROLE_CHOICES, default=ROLE_MISSIONARY)
      station_name = models.CharField(max_length=200, blank=True, default="")
      district_name = models.CharField(max_length=200, blank=True, default="")
      region_name = models.CharField(max_length=200, blank=True, default="")
      kobo_username = models.CharField(
          max_length=150,
          blank=True,
          default="",
          help_text="Authorised KoboToolbox reporter username mapped to this TMMS account.",
      )

    def __str__(self):
        return self.user.username

@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.create(user=instance)


class LoginAudit(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    successful = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.user} @ {self.timestamp}"


class NewsletterSubscriber(models.Model):
    first_name = models.CharField(max_length=100, blank=True)
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    subscribed_at = models.DateTimeField(auto_now_add=True)

    unsubscribe_token = models.UUIDField(
        default=uuid.uuid4,
        editable=False
    )

    def __str__(self):
        return self.email


class Newsletter(models.Model):
    title = models.CharField(max_length=200)
    subject = models.CharField(max_length=255)
    body = models.TextField(help_text="HTML content only (no <html> or <body>)")
    created_at = models.DateTimeField(auto_now_add=True)
    sent = models.BooleanField(default=False)

    def __str__(self):
        return self.title


class NewsletterAllowedDomain(models.Model):
    """An exact hostname that newsletter links may redirect to."""

    domain = models.CharField(
        max_length=253,
        unique=True,
        help_text=(
            "Hostname only, for example partner.example.org. "
            "Do not include a scheme, path, port, or wildcard."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Newsletter allowed domain"
        verbose_name_plural = "Newsletter allowed domains"
        ordering = ("domain",)

    def clean(self):
        value = (self.domain or "").strip().lower().rstrip(".")
        if not value:
            raise ValidationError({"domain": "Enter a domain name."})

        if len(value) > 253 or any(
            character in value for character in ("/", "?", "#", "@", ":", "\\")
        ):
            raise ValidationError({
                "domain": (
                    "Enter a hostname only; schemes, paths, ports, credentials, "
                    "and wildcards are not allowed."
                )
            })

        try:
            ascii_value = value.encode("idna").decode("ascii")
        except UnicodeError:
            raise ValidationError({"domain": "Enter a valid domain name."})

        labels = ascii_value.split(".")
        if (
            len(labels) < 2
            or len(ascii_value) > 253
            or any(
                not label
                or len(label) > 63
                or label.startswith("-")
                or label.endswith("-")
                or not re.fullmatch(r"[a-z0-9-]+", label)
                for label in labels
            )
            or not re.fullmatch(r"[a-z0-9-]+", labels[-1])
            or not any(character.isalpha() for character in labels[-1])
        ):
            raise ValidationError({"domain": "Enter a valid public domain name."})

        self.domain = ascii_value

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.domain


class NewsletterClick(models.Model):
    newsletter = models.ForeignKey(Newsletter, on_delete=models.CASCADE)
    subscriber = models.ForeignKey(NewsletterSubscriber, on_delete=models.CASCADE)
    url = models.URLField()
    clicked_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.subscriber.email} clicked {self.url}"



class NewsletterOpen(models.Model):
    newsletter = models.ForeignKey(Newsletter, on_delete=models.CASCADE)
    subscriber = models.ForeignKey(NewsletterSubscriber, on_delete=models.CASCADE)
    opened_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("newsletter", "subscriber")

    def __str__(self):
        return f"{self.subscriber.email} opened {self.newsletter.title}"


# =========================
# Missionary Discipleship Reporting
# =========================
MANDATORY_INDICATOR_FIELDS = (
    # A. Evangelism and outreach
    "people_reached",
    "heard_gospel",
    "decisions_follow_christ",
    "referred_follow_up",
    # B. Follow-up and integration
    "people_followed_up",
    "successfully_contacted",
    "connected_local_church",
    # C. Discipleship activities
    "enrolled_discipleship",
    "active_disciples",
    "discipleship_sessions",
    "individual_mentoring",
    "group_bible_study",
    # D. Service and leadership
    "ministry_activities",
    "leadership_training",
)

OPTIONAL_INDICATOR_FIELDS = (
    # A. Evangelism and outreach
    "further_engagement",
    # B. Follow-up and integration
    "new_believers_attending",
    "inactive_people",
    # C. Discipleship activities
    "foundational_lessons",
    # D. Spiritual growth and development
    "biblical_understanding",
    "prayer_bible_habits",
    "christian_character",
    "church_fellowship",
    "readiness_service",
    # E. Service and leadership development
    "ministry_responsibilities",
    "mentored_leadership",
    # F. Multiplication
    "discipling_others",
    "multiplication_new_disciples",
    "groups_established",
)

NARRATIVE_INDICATOR_FIELDS = (
    "testimonies",
    "challenges",
    "pastoral_support",
    "next_month_plans",
)

MIN_REPORTING_YEAR = 2020


class DiscipleshipReport(models.Model):
    STATUS_DRAFT = "draft"
      STATUS_SUBMITTED = "submitted"
      STATUS_SECRETARY_REVIEWED = "secretary_reviewed"
      STATUS_REFERRED_BACK = "referred_back"
      STATUS_REVIEWED = "reviewed"
      STATUS_CHOICES = (
          (STATUS_DRAFT, "Draft"),
          (STATUS_SUBMITTED, "Submitted"),
          (STATUS_SECRETARY_REVIEWED, "Secretary Reviewed"),
          (STATUS_REFERRED_BACK, "Referred Back"),
          (STATUS_REVIEWED, "Approved"),
      )
      SOURCE_TMMS = "tmms"
      SOURCE_KOBO_WEBHOOK = "kobo_webhook"
      SOURCE_KOBO_API = "kobo_api"
      SOURCE_CHOICES = (
          (SOURCE_TMMS, "TMMS Portal"),
          (SOURCE_KOBO_WEBHOOK, "Kobo Webhook"),
          (SOURCE_KOBO_API, "Kobo REST API"),
      )

    missionary = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="discipleship_reports",
    )
    missionary_name = models.CharField(
        max_length=200,
        blank=True,
        help_text="Name of the missionary or designated church leader submitting this report.",
    )
    reporting_period = models.DateField(
        help_text="Stored as the first day of the reporting month (YYYY-MM-01).",
    )
    church_context = models.CharField(
        max_length=200,
        blank=True,
        help_text="Church or ministry context for this reporting period.",
    )
      station_name = models.CharField(max_length=200, blank=True, default="")
      district_name = models.CharField(max_length=200, blank=True, default="")
      region_name = models.CharField(max_length=200, blank=True, default="")
      source = models.CharField(max_length=24, choices=SOURCE_CHOICES, default=SOURCE_TMMS)
      kobo_submission_id = models.CharField(max_length=128, null=True, blank=True, unique=True)
      kobo_instance_uuid = models.CharField(max_length=128, null=True, blank=True)
      kobo_submitted_by = models.CharField(max_length=150, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_DRAFT,
        db_index=True,
    )

    # 1. Mandatory numerical indicators (14) — null allowed only while draft; 0 is distinct from null
    people_reached = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people reached")
    heard_gospel = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people who heard the Gospel")
    decisions_follow_christ = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people who made decisions to follow Christ")
    referred_follow_up = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people referred for follow-up")

    people_followed_up = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people followed up")
    successfully_contacted = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people successfully contacted")
    connected_local_church = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people connected to a local church")

    enrolled_discipleship = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people enrolled in discipleship")
    active_disciples = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of active disciples")
    discipleship_sessions = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of discipleship sessions conducted")
    individual_mentoring = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of individual mentoring sessions")
    group_bible_study = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of group Bible study sessions")

    ministry_activities = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of disciples participating in ministry activities")
    leadership_training = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number receiving leadership training")

    # 2. Optional numerical indicators (14) — null means not applicable / blank; 0 means explicitly zero
    further_engagement = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people who expressed interest in further engagement")

    new_believers_attending = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of new believers attending church")
    inactive_people = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of people who stopped responding or became inactive")

    foundational_lessons = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of participants completing foundational discipleship lessons")

    biblical_understanding = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of disciples demonstrating improved biblical understanding")
    prayer_bible_habits = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number developing consistent prayer and Bible-reading habits")
    christian_character = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number demonstrating growth in Christian character")
    church_fellowship = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number actively participating in church fellowship")
    readiness_service = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number showing readiness for Christian service")

    ministry_responsibilities = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number taking up ministry responsibilities")
    mentored_leadership = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number being mentored for leadership")

    discipling_others = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of disciples actively discipling others")
    multiplication_new_disciples = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of new disciples emerging through multiplication")
    groups_established = models.PositiveIntegerField(null=True, blank=True, verbose_name="Number of discipleship groups established or led by trained disciples")

    # 3. Narrative indicators (4)
    testimonies = models.TextField(blank=True, verbose_name="Significant testimonies of spiritual transformation")
    challenges = models.TextField(blank=True, verbose_name="Challenges affecting discipleship and spiritual growth")
    pastoral_support = models.TextField(blank=True, verbose_name="Disciples requiring special attention or pastoral support")
    next_month_plans = models.TextField(blank=True, verbose_name="Plans and priorities for the next month")

    # Submission & review audit fields
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_discipleship_reports",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer_notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-reporting_period", "-updated_at")
        verbose_name = "Discipleship Report"
        verbose_name_plural = "Discipleship Reports"
        constraints = [
            models.UniqueConstraint(
                fields=["missionary", "reporting_period"],
                name="unique_missionary_reporting_period",
            ),
        ]
        permissions = [
            ("submit_discipleshipreport", "Can submit monthly discipleship reports"),
            ("review_discipleshipreport", "Can review submitted monthly discipleship reports"),
        ]

    @property
    def reporting_period_str(self):
        return self.reporting_period.strftime("%Y-%m") if self.reporting_period else ""

    def clean(self):
        errors = {}
        if self.reporting_period:
            # Always normalize to first day of month
            self.reporting_period = self.reporting_period.replace(day=1)
            today = timezone.localdate()
            current_month = today.replace(day=1)
            if self.reporting_period > current_month:
                errors["reporting_period"] = "Reporting period cannot be in the future."
            elif self.reporting_period.year < MIN_REPORTING_YEAR:
                errors["reporting_period"] = (
                    f"Reporting period must be {MIN_REPORTING_YEAR}-01 or later."
                )

        if self.status in (self.STATUS_SUBMITTED, self.STATUS_REVIEWED):
            if not (self.church_context or "").strip():
                errors["church_context"] = "Church / ministry context is required before submission."
            for field_name in MANDATORY_INDICATOR_FIELDS:
                if getattr(self, field_name) is None:
                    errors[field_name] = (
                        "Required before submission. Enter 0 if none occurred; blank is not treated as zero."
                    )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        display_name = self.missionary_name or self.missionary.get_full_name() or self.missionary.username
        return f"{display_name} — {self.reporting_period_str} ({self.get_status_display()})"


    class KoboSyncLog(models.Model):
      """Audit log for KoboToolbox webhook receipts and REST API sync runs."""

      MODE_WEBHOOK = "webhook"
      MODE_REST_SYNC = "rest_sync"
      MODE_CHOICES = (
          (MODE_WEBHOOK, "Webhook"),
          (MODE_REST_SYNC, "REST API Sync"),
      )

      mode = models.CharField(max_length=24, choices=MODE_CHOICES)
      status = models.CharField(max_length=24, default="success")
      imported_count = models.PositiveIntegerField(default=0)
      duplicate_count = models.PositiveIntegerField(default=0)
      rejected_count = models.PositiveIntegerField(default=0)
      message = models.TextField(blank=True, default="")
      triggered_by = models.ForeignKey(
          settings.AUTH_USER_MODEL,
          null=True,
          blank=True,
          on_delete=models.SET_NULL,
          related_name="kobo_sync_logs",
      )
      created_at = models.DateTimeField(auto_now_add=True)

      class Meta:
          ordering = ("-created_at",)

      def __str__(self):
          return f"{self.mode} ({self.status}) @ {self.created_at:%Y-%m-%d %H:%M}"
    