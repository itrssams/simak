from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0020_alter_user_role'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='is_aset_verifikator',
            field=models.BooleanField(default=False),
        ),
    ]
