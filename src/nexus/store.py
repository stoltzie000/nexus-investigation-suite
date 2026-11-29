"""Program-isolated SQLite storage with source-to-claim provenance."""

from __future__ import annotations

import json
import hashlib
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse

PROGRAMS = {"cold-case", "conspiracy"}
CLAIM_TYPES = {"reported_fact", "official_conclusion", "lead", "hypothesis", "counterevidence"}
SOURCE_RELATIONS = {"supports", "contradicts", "contextualizes"}
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS app_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS records (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '', jurisdiction TEXT NOT NULL DEFAULT '',
    incident_date TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, publisher TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL, publication_date TEXT, event_date TEXT,
    accessed_at TEXT NOT NULL, archive_url TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY, record_id TEXT NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    statement TEXT NOT NULL,
    claim_type TEXT NOT NULL CHECK (claim_type IN
      ('reported_fact','official_conclusion','lead','hypothesis','counterevidence')),
    status TEXT NOT NULL DEFAULT 'unreviewed' CHECK (status IN
      ('unreviewed','accepted','contested','rejected','withdrawn')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claim_sources (
    claim_id TEXT NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE RESTRICT,
    relation TEXT NOT NULL CHECK (relation IN ('supports','contradicts','contextualizes')),
    passage TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (claim_id, source_id, relation)
);
CREATE TABLE IF NOT EXISTS review_events (
    id TEXT PRIMARY KEY, object_type TEXT NOT NULL, object_id TEXT NOT NULL,
    action TEXT NOT NULL, rationale TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT 'local-user', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feeds (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL UNIQUE,
 keywords_json TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
 created_at TEXT NOT NULL, last_checked_at TEXT
);
CREATE TABLE IF NOT EXISTS monitor_hits (
 id TEXT PRIMARY KEY, feed_id TEXT NOT NULL REFERENCES feeds(id) ON DELETE CASCADE,
 entry_key TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL,
 published_text TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
 matched_terms_json TEXT NOT NULL, entry_sha256 TEXT NOT NULL,
 first_seen_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new'
 CHECK(status IN ('new','reviewed','dismissed')), UNIQUE(feed_id,entry_key)
);
CREATE TABLE IF NOT EXISTS monitor_runs (
 id TEXT PRIMARY KEY, feed_id TEXT NOT NULL REFERENCES feeds(id) ON DELETE CASCADE,
 status TEXT NOT NULL CHECK(status IN ('success','error')),
 items_seen INTEGER NOT NULL DEFAULT 0, new_hits INTEGER NOT NULL DEFAULT 0,
 error_type TEXT NOT NULL DEFAULT '', started_at TEXT NOT NULL, finished_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candidate_links (
 id TEXT PRIMARY KEY,
 claim_a_id TEXT NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
 claim_b_id TEXT NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
 kind TEXT NOT NULL,
 source_basis_json TEXT NOT NULL,
 basis_sha256 TEXT NOT NULL,
 algorithm_version TEXT NOT NULL,
 review_status TEXT NOT NULL DEFAULT 'pending'
 CHECK(review_status IN ('pending','accepted','rejected')),
 reviewer_rationale TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL,
 reviewed_at TEXT,
 UNIQUE(claim_a_id,claim_b_id,algorithm_version,basis_sha256)
);
CREATE INDEX IF NOT EXISTS idx_monitor_hits_status ON monitor_hits(status,first_seen_at);
CREATE INDEX IF NOT EXISTS idx_monitor_runs_feed ON monitor_runs(feed_id,finished_at);
CREATE INDEX IF NOT EXISTS idx_candidate_links_review ON candidate_links(review_status,created_at);
CREATE INDEX IF NOT EXISTS idx_claims_record ON claims(record_id);
CREATE INDEX IF NOT EXISTS idx_sources_publication_date ON sources(publication_date);
CREATE INDEX IF NOT EXISTS idx_events_object ON review_events(object_type, object_id, created_at);
CREATE TRIGGER IF NOT EXISTS review_events_no_update
BEFORE UPDATE ON review_events BEGIN SELECT RAISE(ABORT, 'review events are immutable'); END;
CREATE TRIGGER IF NOT EXISTS review_events_no_delete
BEFORE DELETE ON review_events BEGIN SELECT RAISE(ABORT, 'review events are immutable'); END;
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_date(value: str | None, field: str) -> str | None:
    if value in (None, ""):
        return None
    if not DATE_PATTERN.fullmatch(value):
        raise ValueError(f"{field} must use YYYY-MM-DD")
    date.fromisoformat(value)
    return value


def validate_sha256(value: str) -> str:
    if value and not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ValueError("sha256 must contain exactly 64 hexadecimal characters")
    return value.lower()


class Store:
    """A Store is bound to one program and refuses a mismatched database."""

    def __init__(self, program: str, path: str | Path | None = None) -> None:
        if program not in PROGRAMS:
            raise ValueError(f"program must be one of: {', '.join(sorted(PROGRAMS))}")
        self.program = program
        self.path = Path(path) if path else Path.home() / ".nexus-investigation-suite" / f"{program}.sqlite3"

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self) -> None:
        with self.connect() as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_metadata'"
            ).fetchone()
            if exists:
                bound = db.execute(
                    "SELECT value FROM app_metadata WHERE key='program'"
                ).fetchone()
                if bound and bound["value"] != self.program:
                    raise ValueError(
                        f"database belongs to {bound['value']}; refusing to open it as {self.program}"
                    )
            db.executescript(SCHEMA)
            db.execute("INSERT OR IGNORE INTO app_metadata VALUES('program', ?)", (self.program,))
            db.execute("INSERT OR IGNORE INTO app_metadata VALUES('schema_version', '3')")
            db.execute("UPDATE app_metadata SET value='3' WHERE key='schema_version'")

    @staticmethod
    def _event(db: sqlite3.Connection, object_type: str, object_id: str,
               action: str, rationale: str = "") -> None:
        db.execute(
            """INSERT INTO review_events
               (id, object_type, object_id, action, rationale, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (str(uuid.uuid4()), object_type, object_id, action, rationale, utc_now()),
        )

    def add_record(self, title: str, kind: str, description: str = "",
                   jurisdiction: str = "", incident_date: str | None = None) -> str:
        self.initialize()
        if not title.strip() or not kind.strip():
            raise ValueError("title and kind are required")
        incident_date = validate_date(incident_date, "incident_date")
        record_id = str(uuid.uuid4())
        with self.connect() as db:
            db.execute(
                """INSERT INTO records
                   (id, kind, title, description, jurisdiction, incident_date, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (record_id, kind.strip(), title.strip(), description.strip(),
                 jurisdiction.strip(), incident_date, utc_now()),
            )
            self._event(db, "record", record_id, "created")
        return record_id

    def add_source(self, title: str, url: str, publisher: str = "",
                   publication_date: str | None = None, event_date: str | None = None,
                   archive_url: str = "", sha256: str = "", notes: str = "") -> str:
        self.initialize()
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("url must be an absolute http(s) URL")
        if archive_url:
            archived = urlparse(archive_url)
            if archived.scheme not in {"http", "https"} or not archived.netloc:
                raise ValueError("archive_url must be an absolute http(s) URL")
        if not title.strip():
            raise ValueError("title is required")
        publication_date = validate_date(publication_date, "publication_date")
        event_date = validate_date(event_date, "event_date")
        sha256 = validate_sha256(sha256)
        source_id = str(uuid.uuid4())
        with self.connect() as db:
            db.execute(
                """INSERT INTO sources
                   (id, title, publisher, url, publication_date, event_date, accessed_at,
                    archive_url, sha256, notes, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (source_id, title.strip(), publisher.strip(), url, publication_date,
                 event_date, utc_now(), archive_url, sha256, notes.strip(), utc_now()),
            )
            self._event(db, "source", source_id, "created")
        return source_id

    def add_claim(self, record_id: str, statement: str, claim_type: str,
                  status: str = "unreviewed") -> str:
        self.initialize()
        if claim_type not in CLAIM_TYPES:
            raise ValueError(f"claim_type must be one of: {', '.join(sorted(CLAIM_TYPES))}")
        if status != "unreviewed":
            raise ValueError("new claims must start unreviewed; use review-claim after checking sources")
        if not statement.strip():
            raise ValueError("statement is required")
        claim_id = str(uuid.uuid4())
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM records WHERE id=?", (record_id,)).fetchone():
                raise ValueError("record_id does not exist in this program database")
            db.execute(
                """INSERT INTO claims(id, record_id, statement, claim_type, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (claim_id, record_id, statement.strip(), claim_type, status, utc_now()),
            )
            self._event(db, "claim", claim_id, "created")
        return claim_id

    def link_source(self, claim_id: str, source_id: str, relation: str,
                    passage: str = "") -> None:
        self.initialize()
        if relation not in SOURCE_RELATIONS:
            raise ValueError(f"relation must be one of: {', '.join(sorted(SOURCE_RELATIONS))}")
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM claims WHERE id=?", (claim_id,)).fetchone():
                raise ValueError("claim_id does not exist in this program database")
            if not db.execute("SELECT 1 FROM sources WHERE id=?", (source_id,)).fetchone():
                raise ValueError("source_id does not exist in this program database")
            db.execute(
                "INSERT INTO claim_sources(claim_id, source_id, relation, passage) VALUES (?, ?, ?, ?)",
                (claim_id, source_id, relation, passage.strip()),
            )
            self._event(db, "claim", claim_id, "source_linked",
                        json.dumps({"source_id": source_id, "relation": relation}))

    def show_record(self, record_id: str) -> dict:
        self.initialize()
        with self.connect() as db:
            record = db.execute("SELECT * FROM records WHERE id=?", (record_id,)).fetchone()
            if not record:
                raise ValueError("record_id does not exist in this program database")
            result = dict(record)
            result["claims"] = []
            object_ids = {record_id}
            claims = db.execute(
                "SELECT * FROM claims WHERE record_id=? ORDER BY created_at", (record_id,)
            ).fetchall()
            for claim in claims:
                item = dict(claim)
                object_ids.add(claim["id"])
                item["sources"] = []
                for source in db.execute(
                    """SELECT s.*, cs.relation, cs.passage
                       FROM claim_sources cs JOIN sources s ON s.id=cs.source_id
                       WHERE cs.claim_id=? ORDER BY s.publication_date, s.title""",
                    (claim["id"],),
                ).fetchall():
                    source_item = dict(source)
                    object_ids.add(source["id"])
                    item["sources"].append(source_item)
                result["claims"].append(item)
            marks = ",".join("?" for _ in object_ids)
            result["review_events"] = [
                dict(event) for event in db.execute(
                    f"""SELECT object_type, object_id, action, rationale, actor, created_at
                        FROM review_events WHERE object_id IN ({marks}) ORDER BY created_at""",
                    tuple(object_ids),
                ).fetchall()
            ]
            return result


    def add_feed(self, name: str, url: str, keywords: list[str]) -> str:
        self.initialize()
        parsed = urlparse(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.port not in (None, 443)):
            raise ValueError("feed URL must be absolute HTTPS without credentials")
        cleaned = list(dict.fromkeys(term.strip().casefold() for term in keywords if term.strip()))
        if not name.strip() or not cleaned:
            raise ValueError("feed name and at least one keyword are required")
        feed_id = str(uuid.uuid4())
        try:
            with self.connect() as db:
                db.execute(
                    """INSERT INTO feeds(id,name,url,keywords_json,created_at)
                       VALUES(?,?,?,?,?)""",
                    (feed_id,name.strip(),url,json.dumps(cleaned),utc_now()),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("that feed URL is already registered in this program") from error
        return feed_id

    def list_feeds(self) -> list[dict]:
        self.initialize()
        with self.connect() as db:
            result = []
            for row in db.execute("SELECT * FROM feeds ORDER BY name COLLATE NOCASE"):
                item = dict(row)
                item["keywords"] = json.loads(item.pop("keywords_json"))
                result.append(item)
            return result

    def save_monitor_hit(self, feed_id: str, entry_key: str, title: str, url: str,
                         published_text: str, summary: str, matched_terms: list[str],
                         entry_sha256: str) -> str | None:
        hit_id = str(uuid.uuid4())
        with self.connect() as db:
            cursor = db.execute(
                """INSERT OR IGNORE INTO monitor_hits
                   (id,feed_id,entry_key,title,url,published_text,summary,
                    matched_terms_json,entry_sha256,first_seen_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (hit_id,feed_id,entry_key,title[:500],url,published_text[:200],
                 summary[:3000],json.dumps(matched_terms),entry_sha256,utc_now()),
            )
            if cursor.rowcount == 0:
                return None
            self._event(db,"monitor_hit",hit_id,"discovered")
        return hit_id

    def record_monitor_run(self, feed_id: str, status: str, items_seen: int,
                           new_hits: int, error_type: str, started_at: str) -> None:
        if status not in {"success","error"}:
            raise ValueError("invalid monitor run status")
        finished_at = utc_now()
        with self.connect() as db:
            db.execute(
                """INSERT INTO monitor_runs
                   (id,feed_id,status,items_seen,new_hits,error_type,started_at,finished_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (str(uuid.uuid4()),feed_id,status,items_seen,new_hits,error_type,started_at,finished_at),
            )
            db.execute("UPDATE feeds SET last_checked_at=? WHERE id=?",(finished_at,feed_id))

    def list_monitor_hits(self, limit: int = 50, status: str | None = None) -> list[dict]:
        self.initialize()
        if not 1 <= limit <= 500:
            raise ValueError("limit must be from 1 to 500")
        if status and status not in {"new","reviewed","dismissed"}:
            raise ValueError("invalid hit status")
        query = "SELECT h.*,f.name AS feed_name FROM monitor_hits h JOIN feeds f ON f.id=h.feed_id"
        params: tuple = ()
        if status:
            query += " WHERE h.status=?"
            params = (status,)
        query += " ORDER BY h.first_seen_at DESC LIMIT ?"
        params += (limit,)
        with self.connect() as db:
            result = []
            for row in db.execute(query,params):
                item = dict(row)
                item["matched_terms"] = json.loads(item.pop("matched_terms_json"))
                result.append(item)
            return result

    def review_monitor_hit(self, hit_id: str, status: str, rationale: str = "") -> None:
        self.initialize()
        if status not in {"reviewed","dismissed"}:
            raise ValueError("status must be reviewed or dismissed")
        with self.connect() as db:
            cursor = db.execute("UPDATE monitor_hits SET status=? WHERE id=?",(status,hit_id))
            if cursor.rowcount == 0:
                raise ValueError("monitor hit was not found in this program database")
            self._event(db,"monitor_hit",hit_id,status,rationale.strip())


    def review_claim(self, claim_id: str, status: str, rationale: str = "") -> None:
        self.initialize()
        if status not in {"accepted", "contested", "rejected", "withdrawn"}:
            raise ValueError("status must be accepted, contested, rejected, or withdrawn")
        with self.connect() as db:
            cursor = db.execute("UPDATE claims SET status=? WHERE id=?", (status, claim_id))
            if cursor.rowcount == 0:
                raise ValueError("claim was not found in this program database")
            self._event(db, "claim", claim_id, status, rationale.strip())

    def inference_corpus(self) -> list[dict]:
        """Return reviewed claims and their cited sources from this database only."""
        self.initialize()
        with self.connect() as db:
            rows = db.execute(
                """SELECT c.id AS claim_id, c.record_id, r.title AS record_title,
                          c.statement, c.claim_type, c.status,
                          s.id AS source_id, s.title AS source_title, s.url,
                          s.publication_date, cs.relation, cs.passage
                   FROM claims c
                   JOIN records r ON r.id=c.record_id
                   JOIN claim_sources cs ON cs.claim_id=c.id
                   JOIN sources s ON s.id=cs.source_id
                   WHERE c.status IN ('accepted','contested')
                   ORDER BY c.id, s.id, cs.relation"""
            ).fetchall()
            claims = {}
            for row in rows:
                item = claims.setdefault(row["claim_id"], {
                    "claim_id": row["claim_id"], "record_id": row["record_id"],
                    "record_title": row["record_title"], "statement": row["statement"],
                    "claim_type": row["claim_type"], "status": row["status"], "sources": [],
                })
                item["sources"].append({
                    "source_id": row["source_id"], "title": row["source_title"],
                    "url": row["url"], "publication_date": row["publication_date"],
                    "relation": row["relation"], "passage": row["passage"],
                })
            return list(claims.values())

    def save_candidate_links(
        self, suggestions: list[dict], algorithm_version: str
    ) -> list[dict]:
        """Persist source-grounded suggestions without changing claim review state."""
        self.initialize()
        if not algorithm_version.strip():
            raise ValueError("algorithm_version is required")
        saved = []
        with self.connect() as db:
            for suggestion in suggestions:
                claim_ids = sorted((
                    suggestion["claim_a"]["claim_id"],
                    suggestion["claim_b"]["claim_id"],
                ))
                basis_json = json.dumps(
                    suggestion["basis"], sort_keys=True, ensure_ascii=False
                )
                basis_sha256 = hashlib.sha256(basis_json.encode("utf-8")).hexdigest()
                db.execute(
                    """INSERT OR IGNORE INTO candidate_links
                       (id,claim_a_id,claim_b_id,kind,source_basis_json,basis_sha256,
                        algorithm_version,created_at)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        str(uuid.uuid4()), claim_ids[0], claim_ids[1],
                        suggestion["kind"], basis_json, basis_sha256,
                        algorithm_version, utc_now(),
                    ),
                )
                row = db.execute(
                    """SELECT * FROM candidate_links
                       WHERE claim_a_id=? AND claim_b_id=? AND algorithm_version=?
                         AND basis_sha256=?""",
                    (*claim_ids, algorithm_version, basis_sha256),
                ).fetchone()
                item = dict(row)
                item["source_basis"] = json.loads(item.pop("source_basis_json"))
                saved.append(item)
        return saved

    def list_candidate_links(
        self, limit: int = 100, status: str | None = None
    ) -> list[dict]:
        self.initialize()
        if not 1 <= limit <= 500:
            raise ValueError("limit must be from 1 to 500")
        if status and status not in {"pending", "accepted", "rejected"}:
            raise ValueError("invalid candidate-link status")
        query = "SELECT * FROM candidate_links"
        params: tuple = ()
        if status:
            query += " WHERE review_status=?"
            params = (status,)
        query += " ORDER BY created_at DESC LIMIT ?"
        params += (limit,)
        with self.connect() as db:
            result = []
            for row in db.execute(query, params):
                item = dict(row)
                item["source_basis"] = json.loads(item.pop("source_basis_json"))
                result.append(item)
            return result

    def review_candidate_link(
        self, candidate_id: str, status: str, rationale: str
    ) -> None:
        self.initialize()
        if status not in {"accepted", "rejected"}:
            raise ValueError("status must be accepted or rejected")
        if not rationale.strip():
            raise ValueError("review rationale is required")
        with self.connect() as db:
            cursor = db.execute(
                """UPDATE candidate_links
                   SET review_status=?,reviewer_rationale=?,reviewed_at=?
                   WHERE id=?""",
                (status, rationale.strip(), utc_now(), candidate_id),
            )
            if cursor.rowcount == 0:
                raise ValueError(
                    "candidate link was not found in this program database"
                )
            self._event(
                db, "candidate_link", candidate_id, status, rationale.strip()
            )
