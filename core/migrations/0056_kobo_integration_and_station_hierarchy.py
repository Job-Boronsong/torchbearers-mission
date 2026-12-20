from django.conf import settings
    from django.db import migrations, models
    import django.db.models.deletion


    class Migration(migrations.Migration):

      dependencies = [
          ("core", "0055_userprofile_roles_and_discipleshipreport"),
          migrations.swappable_dependency(settings.AUTH_USER_MODEL),
      ]

      operations = [
          migrations.AddField(
              model_name="userprofile",
              name="role",
              field=models.CharField(
                  choices=[
                      ("missionary", "Missionary"),
                      ("assistant_secretary", "Assistant Mission Secretary"),
                      ("mission_secretary", "Mission Secretary"),
                  ],
                  default="missionary",
                  max_length=32,
              ),
          ),
          migrations.AddField(
              model_name="userprofile",
              name="station_name",
              field=models.CharField(blank=True, default="", max_length=200),
          ),
          migrations.AddField(
              model_name="userprofile",
              name="district_name",
              field=models.CharField(blank=True, default="", max_length=200),
          ),
          migrations.AddField(
              model_name="userprofile",
              name="region_name",
              field=models.CharField(blank=True, default="", max_length=200),
          ),
          migrations.AddField(
              model_name="userprofile",
              name="kobo_username",
              field=models.CharField(
                  blank=True,
                  default="",
                  help_text="Authorised KoboToolbox reporter username mapped to this TMMS account.",
                  max_length=150,
              ),
          ),
          migrations.AddField(
              model_name="discipleshipreport",
              name="station_name",
              field=models.CharField(blank=True, default="", max_length=200),
          ),
          migrations.AddField(
              model_name="discipleshipreport",
              name="district_name",
              field=models.CharField(blank=True, default="", max_length=200),
          ),
          migrations.AddField(
              model_name="discipleshipreport",
              name="region_name",
              field=models.CharField(blank=True, default="", max_length=200),
          ),
          migrations.AddField(
              model_name="discipleshipreport",
              name="source",
              field=models.CharField(
                  choices=[
                      ("tmms", "TMMS Portal"),
                      ("kobo_webhook", "Kobo Webhook"),
                      ("kobo_api", "Kobo REST API"),
                  ],
                  default="tmms",
                  max_length=24,
              ),
          ),
          migrations.AddField(
              model_name="discipleshipreport",
              name="kobo_submission_id",
              field=models.CharField(blank=True, max_length=128, null=True, unique=True),
          ),
          migrations.AddField(
              model_name="discipleshipreport",
              name="kobo_instance_uuid",
              field=models.CharField(blank=True, max_length=128, null=True),
          ),
          migrations.AddField(
              model_name="discipleshipreport",
              name="kobo_submitted_by",
              field=models.CharField(blank=True, default="", max_length=150),
          ),
          migrations.AlterField(
              model_name="discipleshipreport",
              name="status",
              field=models.CharField(
                  choices=[
                      ("draft", "Draft"),
                      ("submitted", "Submitted"),
                      ("secretary_reviewed", "Secretary Reviewed"),
                      ("referred_back", "Referred Back"),
                      ("reviewed", "Approved"),
                  ],
                  db_index=True,
                  default="draft",
                  max_length=20,
              ),
          ),
          migrations.CreateModel(
              name="KoboSyncLog",
              fields=[
                  ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                  ("mode", models.CharField(choices=[("webhook", "Webhook"), ("rest_sync", "REST API Sync")], max_length=24)),
                  ("status", models.CharField(default="success", max_length=24)),
                  ("imported_count", models.PositiveIntegerField(default=0)),
                  ("duplicate_count", models.PositiveIntegerField(default=0)),
                  ("rejected_count", models.PositiveIntegerField(default=0)),
                  ("message", models.TextField(blank=True, default="")),
                  ("created_at", models.DateTimeField(auto_now_add=True)),
                  (
                      "triggered_by",
                      models.ForeignKey(
                          blank=True,
                          null=True,
                          on_delete=django.db.models.deletion.SET_NULL,
                          related_name="kobo_sync_logs",
                          to=settings.AUTH_USER_MODEL,
                      ),
                  ),
              ],
              options={"ordering": ("-created_at",)},
          ),
      ]
    