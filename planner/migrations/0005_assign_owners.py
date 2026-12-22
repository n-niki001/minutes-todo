from django.conf import settings
from django.db import migrations, models

# 持ち主の欄ができる前のデータは、ローカルで使っている test アカウントのものにする
DEFAULT_OWNER = "test"
SHARED_MODELS = ["Meeting", "Todo", "Event"]


def assign_owners(apps, schema_editor):
    app_label, model_name = settings.AUTH_USER_MODEL.split(".")
    User = apps.get_model(app_label, model_name)
    models_ = [apps.get_model("planner", name) for name in SHARED_MODELS]
    if not any(m.objects.filter(owner__isnull=True).exists() for m in models_):
        return
    owner = (User.objects.filter(username=DEFAULT_OWNER).first()
             or User.objects.filter(is_superuser=True).order_by("pk").first()
             or User.objects.order_by("pk").first())
    if owner is None:
        # データだけがあってユーザーがいない場合も消さずに残す（"!" はログインできないパスワードの印）
        owner = User.objects.create(username="imported", password="!")
    for m in models_:
        m.objects.filter(owner__isnull=True).update(owner=owner)


class Migration(migrations.Migration):

    dependencies = [
        ("planner", "0004_teams_and_owners"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(assign_owners, migrations.RunPython.noop),
    ] + [
        migrations.AlterField(
            model_name=name.lower(),
            name="owner",
            field=models.ForeignKey(on_delete=models.deletion.CASCADE, related_name="+",
                                    to=settings.AUTH_USER_MODEL, verbose_name="持ち主"),
        )
        for name in SHARED_MODELS
    ]
