"""Database-level integrity guarantees (ACC-01, INV-03, SEC-01). These hold even against direct SQL
from the application account."""
from django.db import migrations

SQL = r"""
-- 1. Journal entries: posted/reversed are immutable; posting requires a balanced entry.
CREATE OR REPLACE FUNCTION dac_je_guard() RETURNS trigger AS $$
DECLARE d numeric; c numeric; n integer;
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.state IN ('posted','reversed') THEN
      RAISE EXCEPTION 'DAC: posted journal entry % cannot be deleted; post a reversal instead', OLD.id;
    END IF;
    RETURN OLD;
  END IF;
  IF OLD.state = 'reversed' THEN
    RAISE EXCEPTION 'DAC: reversed journal entry % is immutable', OLD.id;
  END IF;
  IF OLD.state = 'posted' THEN
    IF NEW.state <> 'reversed' OR NEW.date <> OLD.date OR NEW.number <> OLD.number OR NEW.company_id <> OLD.company_id
       OR NEW.period_id <> OLD.period_id OR NEW.source_type <> OLD.source_type OR NEW.source_id <> OLD.source_id
       OR NEW.event_type <> OLD.event_type OR NEW.memo <> OLD.memo THEN
      RAISE EXCEPTION 'DAC: posted journal entry % is immutable (only posted -> reversed is allowed)', OLD.id;
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.state = 'posted' THEN
    SELECT coalesce(sum(debit),0), coalesce(sum(credit),0), count(*) INTO d, c, n FROM ledger_journalline WHERE entry_id = NEW.id;
    IF n < 2 OR d <> c THEN
      RAISE EXCEPTION 'DAC: journal entry % is not balanced (debit %, credit %, lines %)', NEW.id, d, c, n;
    END IF;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS dac_je_guard ON ledger_journalentry;
CREATE TRIGGER dac_je_guard BEFORE UPDATE OR DELETE ON ledger_journalentry FOR EACH ROW EXECUTE FUNCTION dac_je_guard();

CREATE OR REPLACE FUNCTION dac_jl_guard() RETURNS trigger AS $$
DECLARE st text;
BEGIN
  SELECT state INTO st FROM ledger_journalentry WHERE id = COALESCE(NEW.entry_id, OLD.entry_id);
  IF st IN ('posted','reversed') THEN
    RAISE EXCEPTION 'DAC: lines of posted journal entry % are immutable', COALESCE(NEW.entry_id, OLD.entry_id);
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS dac_jl_guard ON ledger_journalline;
CREATE TRIGGER dac_jl_guard BEFORE INSERT OR UPDATE OR DELETE ON ledger_journalline FOR EACH ROW EXECUTE FUNCTION dac_jl_guard();

-- 2. Append-only tables.
CREATE OR REPLACE FUNCTION dac_append_only() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'DAC: table % is append-only', TG_TABLE_NAME;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS dac_stockmove_append_only ON inventory_stockmove;
CREATE TRIGGER dac_stockmove_append_only BEFORE UPDATE OR DELETE ON inventory_stockmove FOR EACH ROW EXECUTE FUNCTION dac_append_only();
DROP TRIGGER IF EXISTS dac_audit_append_only ON core_auditevent;
CREATE TRIGGER dac_audit_append_only BEFORE UPDATE OR DELETE ON core_auditevent FOR EACH ROW EXECUTE FUNCTION dac_append_only();
"""

REVERSE = r"""
DROP TRIGGER IF EXISTS dac_je_guard ON ledger_journalentry;
DROP TRIGGER IF EXISTS dac_jl_guard ON ledger_journalline;
DROP TRIGGER IF EXISTS dac_stockmove_append_only ON inventory_stockmove;
DROP TRIGGER IF EXISTS dac_audit_append_only ON core_auditevent;
DROP FUNCTION IF EXISTS dac_je_guard(); DROP FUNCTION IF EXISTS dac_jl_guard(); DROP FUNCTION IF EXISTS dac_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [("ledger", "0001_initial"), ("inventory", "0003_initial"), ("core", "0002_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
