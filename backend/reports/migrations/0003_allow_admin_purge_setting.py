"""Permette `DELETE` su `reports_reportsnapshot` solo quando `app.allow_admin_purge = 'on'` (SET LOCAL)."""

from __future__ import annotations

from django.db import migrations

FORWARD_SQL = """
CREATE OR REPLACE FUNCTION reports_reportsnapshot_immutable() RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' AND current_setting('app.allow_admin_purge', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'ReportSnapshot è immutabile: % non consentito (trigger %)', TG_OP, TG_NAME
        USING ERRCODE = '23000';
END;
$$;
"""

REVERSE_SQL = """
CREATE OR REPLACE FUNCTION reports_reportsnapshot_immutable() RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'ReportSnapshot è immutabile: % non consentito (trigger %)', TG_OP, TG_NAME
        USING ERRCODE = '23000';
END;
$$;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("reports", "0002_snapshot_immutability_trigger"),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL,
            elidable=False,
        ),
    ]
