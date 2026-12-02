import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConflictError(Exception):
    pass


class NotFoundError(Exception):
    pass


class Database:
    SCHEMA_VERSION = 3

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=30000")
        try:
            yield con
        finally:
            con.close()

    def _init(self):
        with self.connect() as con:
            stored_version = con.execute("PRAGMA user_version").fetchone()[0]
            if stored_version > self.SCHEMA_VERSION:
                raise RuntimeError(f"database schema version {stored_version} is newer than supported version {self.SCHEMA_VERSION}")
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript("""
                CREATE TABLE IF NOT EXISTS workspaces (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    title TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('open', 'sealed')),
                    created_at TEXT NOT NULL,
                    media_committed_until_ms INTEGER NOT NULL DEFAULT 0,
                    searchable_until_ms INTEGER NOT NULL DEFAULT 0,
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    sequence INTEGER NOT NULL,
                    start_ms INTEGER NOT NULL,
                    end_ms INTEGER NOT NULL,
                    media_type TEXT NOT NULL CHECK (media_type IN ('video', 'image')),
                    path TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    idempotency_key TEXT,
                    indexed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE(session_id, sequence),
                    UNIQUE(session_id, idempotency_key),
                    CHECK(end_ms > start_ms)
                );
                CREATE INDEX IF NOT EXISTS chunks_time ON chunks(session_id, start_ms, end_ms);
                CREATE TABLE IF NOT EXISTS artifacts (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    chunk_id TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
                    start_ms INTEGER NOT NULL,
                    end_ms INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    text TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    model TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS artifacts_time ON artifacts(session_id, start_ms, end_ms);
                CREATE VIRTUAL TABLE IF NOT EXISTS artifact_fts USING fts5(
                    artifact_id UNINDEXED, text, tokenize='unicode61'
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    chunk_id TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
                    start_ms INTEGER NOT NULL,
                    end_ms INTEGER NOT NULL,
                    state TEXT NOT NULL CHECK (state IN ('queued', 'processing', 'blocked', 'failed', 'done')),
                    attempts INTEGER NOT NULL DEFAULT 0,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(chunk_id, start_ms)
                );
                CREATE TABLE IF NOT EXISTS scene_cache (
                    source_sha256 TEXT NOT NULL,
                    local_start_ms INTEGER NOT NULL,
                    local_end_ms INTEGER NOT NULL,
                    model TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    sample_fps INTEGER NOT NULL,
                    prompt_version TEXT NOT NULL,
                    description TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(source_sha256,local_start_ms,local_end_ms,model,
                                model_version,sample_fps,prompt_version)
                );
            """)
            columns = {row["name"] for row in con.execute("PRAGMA table_info(jobs)")}
            if "start_ms" not in columns:
                con.executescript("""
                    ALTER TABLE jobs RENAME TO jobs_legacy;
                    CREATE TABLE jobs (
                        id TEXT PRIMARY KEY,
                        chunk_id TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
                        start_ms INTEGER NOT NULL,
                        end_ms INTEGER NOT NULL,
                        state TEXT NOT NULL CHECK (state IN ('queued', 'processing', 'blocked', 'failed', 'done')),
                        attempts INTEGER NOT NULL DEFAULT 0,
                        error TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        UNIQUE(chunk_id, start_ms)
                    );
                    INSERT INTO jobs(id,chunk_id,start_ms,end_ms,state,attempts,error,created_at,updated_at)
                    SELECT j.id,j.chunk_id,c.start_ms,c.end_ms,j.state,j.attempts,j.error,j.created_at,j.updated_at
                    FROM jobs_legacy j JOIN chunks c ON c.id=j.chunk_id;
                    DROP TABLE jobs_legacy;
                """)
            con.execute("CREATE INDEX IF NOT EXISTS jobs_chunk_time ON jobs(chunk_id, start_ms)")
            session_columns = {row["name"] for row in con.execute("PRAGMA table_info(sessions)")}
            if "kind" in session_columns:
                con.execute("ALTER TABLE sessions DROP COLUMN kind")
            if "workspace_id" not in session_columns:
                con.execute("ALTER TABLE sessions ADD COLUMN workspace_id TEXT NOT NULL DEFAULT 'default'")
            con.execute("INSERT OR IGNORE INTO workspaces(id,name,created_at) VALUES('default','默认 Workspace',?)", (now(),))
            con.execute("CREATE INDEX IF NOT EXISTS sessions_workspace_created ON sessions(workspace_id, created_at)")
            artifact_columns = {row["name"] for row in con.execute("PRAGMA table_info(artifacts)")}
            if "payload_json" not in artifact_columns:
                con.execute("ALTER TABLE artifacts ADD COLUMN payload_json TEXT NOT NULL DEFAULT '{}'")
            # Early builds stored absolute media paths. Rewrite only paths whose
            # content-addressed file is present under this database's data dir.
            rows = con.execute("SELECT id,session_id,sha256,path FROM chunks").fetchall()
            for row in rows:
                old_path = Path(row["path"])
                if not old_path.is_absolute():
                    continue
                expected_name = row["sha256"] + old_path.suffix
                relative = Path("media") / row["session_id"] / expected_name
                if old_path.name == expected_name and (self.path.parent / relative).is_file():
                    con.execute("UPDATE chunks SET path=? WHERE id=?", (relative.as_posix(), row["id"]))
            con.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")
            con.commit()

    def _row(self, row):
        if row is None:
            return None
        value = dict(row)
        if "path" in value and not Path(value["path"]).is_absolute():
            value["path"] = str((self.path.parent / value["path"]).resolve())
        if "metadata_json" in value:
            value["metadata"] = json.loads(value.pop("metadata_json"))
        if "payload_json" in value:
            value["payload"] = json.loads(value.pop("payload_json"))
        return value

    def create_workspace(self, name: str) -> dict:
        wid = uuid4().hex
        with self.connect() as con:
            try:
                con.execute("INSERT INTO workspaces(id,name,created_at) VALUES(?,?,?)", (wid, name, now()))
                con.commit()
            except sqlite3.IntegrityError as exc:
                raise ConflictError("workspace name already exists") from exc
        return self.get_workspace(wid)

    def get_workspace(self, wid: str) -> dict:
        with self.connect() as con:
            row = con.execute("SELECT * FROM workspaces WHERE id=?", (wid,)).fetchone()
        if row is None:
            raise NotFoundError("workspace not found")
        return self._row(row)

    def list_workspaces(self) -> list[dict]:
        with self.connect() as con:
            rows = con.execute("SELECT * FROM workspaces ORDER BY created_at,id").fetchall()
        return [self._row(row) for row in rows]

    def create_session(self, title: str, metadata: dict, workspace_id: str = "default") -> dict:
        sid = uuid4().hex
        created = now()
        with self.connect() as con:
            if con.execute("SELECT 1 FROM workspaces WHERE id=?", (workspace_id,)).fetchone() is None:
                raise NotFoundError("workspace not found")
            con.execute(
                "INSERT INTO sessions(id,workspace_id,title,status,created_at,metadata_json) VALUES(?,?,?,?,?,?)",
                (sid, workspace_id, title, "open", created, json.dumps(metadata, ensure_ascii=False)),
            )
            con.commit()
        return self.get_session(sid)

    def get_session(self, sid: str) -> dict:
        with self.connect() as con:
            row = con.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if row is None:
            raise NotFoundError("session not found")
        return self._row(row)

    def list_sessions(self, limit: int = 100, workspace_id: str | None = None) -> list[dict]:
        if workspace_id is not None:
            self.get_workspace(workspace_id)
        with self.connect() as con:
            rows = con.execute("""SELECT sessions.*,
                (SELECT id FROM chunks WHERE session_id=sessions.id ORDER BY sequence LIMIT 1) AS cover_chunk_id,
                (SELECT COUNT(*) FROM chunks WHERE session_id=sessions.id) AS chunk_count
                FROM sessions WHERE (? IS NULL OR sessions.workspace_id=?)
                ORDER BY created_at DESC LIMIT ?""", (workspace_id, workspace_id, limit)).fetchall()
        return [self._row(r) for r in rows]

    def seal_session(self, sid: str) -> dict:
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
            if row is None:
                raise NotFoundError("session not found")
            con.execute("UPDATE sessions SET status='sealed' WHERE id=?", (sid,))
            con.commit()
        return self.get_session(sid)

    def find_idempotent_chunk(self, sid: str, key: str) -> dict | None:
        with self.connect() as con:
            row = con.execute(
                "SELECT * FROM chunks WHERE session_id=? AND idempotency_key=?", (sid, key)
            ).fetchone()
        return self._row(row)

    def add_chunk(self, sid: str, path: str, name: str, sha256: str, media_type: str,
                  duration_ms: int, expected_start_ms: int | None, idempotency_key: str | None,
                  window_ms: int = 30000) -> dict:
        chunk_id = uuid4().hex
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            session = con.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
            if session is None:
                raise NotFoundError("session not found")
            if session["status"] != "open":
                raise ConflictError("session is sealed")
            count = con.execute("SELECT COUNT(*) FROM chunks WHERE session_id=?", (sid,)).fetchone()[0]
            start = session["media_committed_until_ms"]
            if expected_start_ms is not None and expected_start_ms != start:
                raise ConflictError(f"expected start {expected_start_ms}ms, next start is {start}ms")
            end = start + duration_ms
            con.execute(
                """INSERT INTO chunks(id,session_id,sequence,start_ms,end_ms,media_type,path,
                   original_name,sha256,idempotency_key,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (chunk_id, sid, count, start, end, media_type, path, name, sha256,
                 idempotency_key, now()),
            )
            con.execute("UPDATE sessions SET media_committed_until_ms=? WHERE id=?", (end, sid))
            for window_start in range(start, end, window_ms):
                con.execute(
                    """INSERT INTO jobs(id,chunk_id,start_ms,end_ms,state,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?)""",
                    (uuid4().hex, chunk_id, window_start, min(window_start + window_ms, end),
                     "queued", now(), now()),
                )
            con.commit()
        return self.get_chunk(chunk_id)

    def get_chunk(self, chunk_id: str) -> dict:
        with self.connect() as con:
            row = con.execute("SELECT * FROM chunks WHERE id=?", (chunk_id,)).fetchone()
        if row is None:
            raise NotFoundError("chunk not found")
        return self._row(row)

    def list_chunks(self, sid: str, start_ms: int | None = None,
                    end_ms: int | None = None, limit: int | None = None) -> list[dict]:
        self.get_session(sid)
        sql = "SELECT * FROM chunks WHERE session_id=?"
        params: list = [sid]
        if start_ms is not None:
            sql += " AND end_ms>?"
            params.append(start_ms)
        if end_ms is not None:
            sql += " AND start_ms<?"
            params.append(end_ms)
        sql += " ORDER BY sequence"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        with self.connect() as con:
            rows = con.execute(sql, params).fetchall()
        return [self._row(r) for r in rows]

    def recover_jobs(self):
        with self.connect() as con:
            con.execute("UPDATE jobs SET state='queued',updated_at=? WHERE state='processing'", (now(),))
            con.commit()

    def claim_job(self) -> dict | None:
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT * FROM jobs WHERE state='queued' ORDER BY created_at LIMIT 1"
            ).fetchone()
            if row is None:
                con.commit()
                return None
            con.execute(
                "UPDATE jobs SET state='processing',attempts=attempts+1,updated_at=? WHERE id=?",
                (now(), row["id"]),
            )
            con.commit()
        return self.get_job(row["id"])

    def get_job(self, job_id: str) -> dict:
        with self.connect() as con:
            row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise NotFoundError("job not found")
        return self._row(row)

    def list_jobs(self, sid: str) -> list[dict]:
        self.get_session(sid)
        with self.connect() as con:
            rows = con.execute(
                """SELECT jobs.* FROM jobs JOIN chunks ON chunks.id=jobs.chunk_id
                   WHERE chunks.session_id=? ORDER BY jobs.start_ms""", (sid,)
            ).fetchall()
        return [self._row(r) for r in rows]

    def finish_job(self, job_id: str, state: str, error: str | None = None):
        with self.connect() as con:
            con.execute(
                "UPDATE jobs SET state=?,error=?,updated_at=? WHERE id=?",
                (state, error, now(), job_id),
            )
            con.commit()

    def retry_jobs(self, sid: str) -> int:
        self.get_session(sid)
        with self.connect() as con:
            count = con.execute(
                """UPDATE jobs SET state='queued',error=NULL,updated_at=? WHERE state IN ('failed','blocked')
                   AND chunk_id IN (SELECT id FROM chunks WHERE session_id=?)""", (now(), sid)
            ).rowcount
            con.commit()
        return count

    def get_scene_cache(self, key: tuple) -> str | None:
        with self.connect() as con:
            row = con.execute(
                """SELECT description FROM scene_cache WHERE source_sha256=?
                   AND local_start_ms=? AND local_end_ms=? AND model=?
                   AND model_version=? AND sample_fps=? AND prompt_version=?""",
                key,
            ).fetchone()
        return row["description"] if row else None

    def put_scene_cache(self, key: tuple, description: str) -> None:
        with self.connect() as con:
            con.execute(
                """INSERT OR IGNORE INTO scene_cache
                   (source_sha256,local_start_ms,local_end_ms,model,model_version,
                    sample_fps,prompt_version,description,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (*key, description, now()),
            )
            con.commit()

    def complete_job(self, job_id: str, artifacts: list[dict], model: str, model_version: str):
        job = self.get_job(job_id)
        chunk_id = job["chunk_id"]
        chunk = self.get_chunk(chunk_id)
        sid = chunk["session_id"]
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            current = con.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
            if current["state"] == "done":
                con.commit()
                return
            for artifact in artifacts:
                aid = uuid4().hex
                con.execute(
                    """INSERT INTO artifacts(id,session_id,chunk_id,start_ms,end_ms,kind,text,
                       payload_json,model,model_version,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (aid, sid, chunk_id, artifact["start_ms"], artifact["end_ms"],
                     artifact["kind"], artifact["text"],
                     json.dumps(artifact.get("payload", {}), ensure_ascii=False),
                     model, model_version, now()),
                )
                con.execute("INSERT INTO artifact_fts(artifact_id,text) VALUES(?,?)", (aid, artifact["text"]))
            con.execute(
                "UPDATE jobs SET state='done',error=NULL,updated_at=? WHERE id=?", (now(), job_id)
            )
            unfinished = con.execute(
                "SELECT 1 FROM jobs WHERE chunk_id=? AND state!='done' LIMIT 1", (chunk_id,)
            ).fetchone()
            if unfinished is None:
                con.execute("UPDATE chunks SET indexed=1 WHERE id=?", (chunk_id,))
            rows = con.execute(
                """SELECT jobs.start_ms,jobs.end_ms,jobs.state FROM jobs
                   JOIN chunks ON chunks.id=jobs.chunk_id
                   WHERE chunks.session_id=? ORDER BY jobs.start_ms""", (sid,)
            ).fetchall()
            watermark = 0
            for row in rows:
                if row["state"] != "done" or row["start_ms"] != watermark:
                    break
                watermark = row["end_ms"]
            con.execute("UPDATE sessions SET searchable_until_ms=? WHERE id=?", (watermark, sid))
            con.commit()

    def add_annotation(self, sid: str, chunk_id: str, start_ms: int, end_ms: int,
                       text: str) -> dict:
        chunk = self.get_chunk(chunk_id)
        if chunk["session_id"] != sid:
            raise NotFoundError("chunk not found in session")
        if start_ms < chunk["start_ms"] or end_ms > chunk["end_ms"] or end_ms <= start_ms:
            raise ConflictError("annotation interval must be within the chunk")
        aid = uuid4().hex
        with self.connect() as con:
            con.execute(
                """INSERT INTO artifacts(id,session_id,chunk_id,start_ms,end_ms,kind,text,
                   payload_json,model,model_version,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (aid, sid, chunk_id, start_ms, end_ms, "annotation", text,
                 json.dumps({"summary": text}, ensure_ascii=False), "human", "v1", now()),
            )
            con.execute("INSERT INTO artifact_fts(artifact_id,text) VALUES(?,?)", (aid, text))
            con.commit()
            row = con.execute("SELECT * FROM artifacts WHERE id=?", (aid,)).fetchone()
        return self._row(row)

    def list_artifacts(self, sid: str, limit: int = 500, start_ms: int | None = None,
                       end_ms: int | None = None) -> list[dict]:
        self.get_session(sid)
        sql = "SELECT * FROM artifacts WHERE session_id=?"
        params: list = [sid]
        if start_ms is not None:
            sql += " AND end_ms>?"
            params.append(start_ms)
        if end_ms is not None:
            sql += " AND start_ms<?"
            params.append(end_ms)
        sql += " ORDER BY start_ms LIMIT ?"
        params.append(limit)
        with self.connect() as con:
            rows = con.execute(sql, params).fetchall()
        return [self._row(r) for r in rows]

    def search(self, query: str, sid: str | None, limit: int,
               workspace_id: str | None = None) -> list[dict]:
        if workspace_id is not None:
            self.get_workspace(workspace_id)
        words = [w for w in query.split() if w]
        fts_query = " OR ".join('"' + w.replace('"', '""') + '"' for w in words)
        hits = []
        with self.connect() as con:
            if fts_query:
                try:
                    rows = con.execute(
                        """SELECT a.*, bm25(artifact_fts) AS rank FROM artifact_fts
                           JOIN artifacts a ON a.id=artifact_fts.artifact_id
                           WHERE artifact_fts MATCH ? AND (? IS NULL OR a.session_id=?)
                           AND (? IS NULL OR a.session_id IN
                                (SELECT id FROM sessions WHERE workspace_id=?))
                           ORDER BY rank LIMIT ?""", (fts_query, sid, sid, workspace_id, workspace_id, limit)
                    ).fetchall()
                    hits = [self._row(r) for r in rows]
                except sqlite3.OperationalError:
                    pass
            if len(hits) < limit:
                rows = con.execute(
                    """SELECT * FROM artifacts WHERE (? IS NULL OR session_id=?)
                       AND (? IS NULL OR session_id IN
                            (SELECT id FROM sessions WHERE workspace_id=?))
                       AND lower(text) LIKE '%' || lower(?) || '%' ORDER BY start_ms LIMIT ?""",
                    (sid, sid, workspace_id, workspace_id, query, limit),
                ).fetchall()
                seen = {h["id"] for h in hits}
                hits.extend(self._row(r) for r in rows if r["id"] not in seen)
        return hits[:limit]
