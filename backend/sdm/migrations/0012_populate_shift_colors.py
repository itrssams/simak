from django.db import migrations


SHIFT_COLOR_DEFAULTS = {
    'P': '#10b981',    # Emerald — Pagi Shift
    'P1': '#3b82f6',   # Blue — Pagi Non-Shift Sen-Jum
    'P2': '#06b6d4',   # Cyan — Pagi Sabtu
    'PR': '#14b8a6',   # Teal — Pagi Khusus
    'PB': '#14b8a6',   # Teal — Pagi Khusus CS
    'PS': '#65a30d',   # Lime — Pagi-Siang Double
    'S': '#d97706',    # Amber Gold — Siang
    'SM': '#ea580c',   # Deep Orange — Siang-Malam Double
    'M': '#7c3aed',    # Violet — Malam
    'L': '#475569',    # Slate — Libur / Off
    'CT': '#ec4899',   # Pink Magenta — Cuti
    'SA': '#dc2626',   # Crimson Red — Sakit
    'I': '#f43f5e',    # Rose — Izin
    'IP': '#e11d48',   # Rose — Izin Pagi
    'IS': '#e11d48',   # Rose — Izin Siang
    'IM': '#e11d48',   # Rose — Izin Malam
    'ST': '#6366f1',   # Indigo — Studi / Tugas Belajar
}


def populate_shift_colors(apps, schema_editor):
    Shift = apps.get_model('sdm', 'Shift')
    for shift in Shift.objects.all():
        if not (shift.warna or '').strip():
            kode = (shift.kode or '').strip().upper()
            fallback = '#475569' if shift.is_libur else '#3b82f6'
            shift.warna = SHIFT_COLOR_DEFAULTS.get(kode, fallback)
            shift.save(update_fields=['warna'])


class Migration(migrations.Migration):

    dependencies = [
        ('sdm', '0011_sdmautomationconfig'),
    ]

    operations = [
        migrations.RunPython(populate_shift_colors, migrations.RunPython.noop),
    ]
