"""Offline source and restore revision guards; no PostgreSQL connection."""

import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import backup_local_database as backup
import check_db_revision as gate


class FakeConnection:
    def __init__(self, revision):
        self.revision = revision

    def execute(self, statement):
        assert "transaction_read_only" in statement
        return self

    def fetchone(self):
        return (
            "lingaasys360",
            "lingaasys360",
            "5432",
            "180000",
            "on",
            self.revision,
            "18/main",
        )


def test_current_head_and_pre_migration_source_are_backed_up():
    assert backup.REVISION == gate.SUPPORTED_REVISION
    assert backup.BACKUP_REVISIONS == {"e53a7f4b2c19", backup.REVISION}
    for revision in backup.BACKUP_REVISIONS:
        assert backup.source_identity(FakeConnection(revision)) == revision


def test_older_archive_remains_restorable_but_not_a_new_backup_source():
    assert backup.RESTORABLE_REVISIONS == {"c82b4e916fa0", *backup.BACKUP_REVISIONS}
    with pytest.raises(backup.guard.IsolationError, match="Primary revision"):
        backup.source_identity(FakeConnection("c82b4e916fa0"))


def test_unknown_revision_fails_closed():
    with pytest.raises(backup.guard.IsolationError, match="Primary revision"):
        backup.source_identity(FakeConnection("unknown"))
