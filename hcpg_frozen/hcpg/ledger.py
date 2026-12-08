"""Durable disclosure history with a host-visible continuity anchor."""
import os
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from .trusted import BoundaryError


class DisclosureLedger:
    def __init__(self, path, *, expected_id=None):
        self.path = Path(path)
        self.anchor = Path(str(self.path)+".anchor")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialized = False
        if self.anchor.exists() and not self.path.exists():
            raise BoundaryError("LEDGER_MISSING")
        if expected_id and (not self.path.exists() or not self.anchor.exists()):
            raise BoundaryError("LEDGER_MISSING")
        with self.tx() as db:
            # Do not use executescript: it implicitly commits an active transaction.
            for sql in (
                "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)",
                """CREATE TABLE IF NOT EXISTS events(
                  id TEXT PRIMARY KEY, subject TEXT NOT NULL, idem TEXT NOT NULL,
                  fingerprint TEXT NOT NULL, dataset TEXT NOT NULL, snapshot TEXT NOT NULL,
                  session TEXT NOT NULL, channel TEXT NOT NULL, state TEXT NOT NULL,
                  decision TEXT NOT NULL, record TEXT, artifact TEXT, created REAL NOT NULL,
                  UNIQUE(subject, idem))""",
                "CREATE INDEX IF NOT EXISTS history ON events(subject,dataset,snapshot,state)",
                "CREATE TABLE IF NOT EXISTS transitions(seq INTEGER PRIMARY KEY, event TEXT NOT NULL, state TEXT NOT NULL, at REAL NOT NULL)",
            ): db.execute(sql)
            row = db.execute("SELECT value FROM meta WHERE key='ledger_id'").fetchone()
            anchor_id = self.anchor.read_text(encoding="ascii").strip() if self.anchor.exists() else None
            if anchor_id and (not row or row[0] != anchor_id): raise BoundaryError("LEDGER_ID_MISMATCH")
            if expected_id and (not row or row[0] != expected_id): raise BoundaryError("LEDGER_ID_MISMATCH")
            self.ledger_id = row[0] if row else uuid.uuid4().hex
            db.execute("INSERT OR IGNORE INTO meta VALUES('ledger_id',?)", (self.ledger_id,))
            if anchor_id is None:
                # Exclusive creation and fsync precede DB commit; a crash fails closed.
                with self.anchor.open('x',encoding='ascii') as f:
                    f.write(self.ledger_id);f.flush();os.fsync(f.fileno())
        self._initialized = True

    @contextmanager
    def tx(self):
        if self._initialized:
            if not self.path.exists() or not self.anchor.exists(): raise BoundaryError("LEDGER_MISSING")
            if self.anchor.read_text(encoding='ascii').strip() != self.ledger_id: raise BoundaryError("LEDGER_ID_MISMATCH")
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout=30000")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            if self._initialized:
                row = db.execute("SELECT value FROM meta WHERE key='ledger_id'").fetchone()
                if not row or row[0] != self.ledger_id: raise BoundaryError("LEDGER_ID_MISMATCH")
            if getattr(self,"_public_continuity",None) is not None:self._public_continuity.verify(db)
            yield db
            if getattr(self,"_public_continuity",None) is not None:self._public_continuity.advance(db)
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
