import secrets
from django.db import migrations, models

QR_TOKEN_ALPHABET = '0123456789abcdefghjkmnpqrstvwxyz'


def _gen_token(length=12):
    return ''.join(secrets.choice(QR_TOKEN_ALPHABET) for _ in range(length))


def populate_aset_qr_tokens(apps, schema_editor):
    Aset = apps.get_model('aset', 'Aset')
    existing = set(
        Aset.objects.exclude(qr_token__isnull=True).exclude(qr_token='').values_list('qr_token', flat=True)
    )
    to_update = []
    for aset in Aset.objects.filter(models.Q(qr_token__isnull=True) | models.Q(qr_token='')).order_by('id'):
        token = _gen_token()
        while token in existing:
            token = _gen_token()
        existing.add(token)
        aset.qr_token = token
        to_update.append(aset)
    if to_update:
        Aset.objects.bulk_update(to_update, ['qr_token'], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('aset', '0018_decouple_asetruangan_from_unit'),
    ]

    operations = [
        migrations.AddField(
            model_name='aset',
            name='qr_token',
            field=models.CharField(blank=True, db_index=True, editable=False, max_length=24, null=True),
        ),
        migrations.RunPython(populate_aset_qr_tokens, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='aset',
            name='qr_token',
            field=models.CharField(blank=True, db_index=True, editable=False, max_length=24, unique=True),
        ),
    ]
