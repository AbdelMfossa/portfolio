from django.db import migrations, models
from django.utils.text import slugify


def populate_project_slugs(apps, schema_editor):
    Project = apps.get_model('portfolio', 'Project')
    used = set()
    for project in Project.objects.all().order_by('pk'):
        base = slugify(project.title)[:200] or f'projet-{project.pk}'
        candidate = base
        i = 2
        while candidate in used:
            candidate = f'{base}-{i}'
            i += 1
        used.add(candidate)
        project.slug = candidate
        project.save(update_fields=['slug'])


class Migration(migrations.Migration):

    dependencies = [
        ('portfolio', '0008_visitorlog_portfolio_v_session_f92ef2_idx'),
    ]

    operations = [
        migrations.AddField(
            model_name='project',
            name='slug',
            field=models.SlugField(blank=True, max_length=220, null=True, verbose_name='Slug (URL)'),
        ),
        migrations.RunPython(populate_project_slugs, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='project',
            name='slug',
            field=models.SlugField(blank=True, max_length=220, unique=True, verbose_name='Slug (URL)'),
        ),
    ]
