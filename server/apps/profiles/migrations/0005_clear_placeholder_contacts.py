"""Remove the made-up contacts that used to be the model defaults."""
from django.db import migrations


def clear_placeholders(apps, schema_editor):
    Profile = apps.get_model("profiles", "Profile")
    Profile.objects.filter(phone_number="+919204178296").update(phone_number="")
    Profile.objects.filter(country_of_origin="IN", city_of_origin="Nagpur").update(
        country_of_origin="UA", city_of_origin=""
    )


class Migration(migrations.Migration):

    dependencies = [("profiles", "0004_neutral_contact_defaults")]

    operations = [
        migrations.RunPython(clear_placeholders, migrations.RunPython.noop),
    ]
