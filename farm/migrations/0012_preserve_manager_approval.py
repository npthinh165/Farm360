from django.db import migrations

def preserve(apps,schema_editor):
    Membership=apps.get_model('farm','Membership')
    for obj in Membership.objects.filter(role='manager'):
        obj.grants=list(dict.fromkeys(list(obj.grants or [])+['approve_livestock','approve_stock']))
        obj.save(update_fields=['grants'])

class Migration(migrations.Migration):
    dependencies=[('farm','0011_ux_v9_incident')]
    operations=[migrations.RunPython(preserve,migrations.RunPython.noop)]
