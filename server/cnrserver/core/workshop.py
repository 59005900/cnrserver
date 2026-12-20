from contextlib import contextmanager

_SCHEMA = """
CREATE TABLE IF NOT EXISTS workshop (
    id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, kind INTEGER, idx INTEGER,
    shadow INTEGER, info BLOB, preview BLOB, content BLOB);
CREATE UNIQUE INDEX IF NOT EXISTS workshop_active ON workshop(owner,kind,idx) WHERE shadow=0;
CREATE TABLE IF NOT EXISTS workshop_versions (
    id INTEGER, version INTEGER, info TEXT, created INTEGER, PRIMARY KEY(id, version));
CREATE TABLE IF NOT EXISTS workshop_actions (
    uid INTEGER, action TEXT, target INTEGER, value INTEGER, PRIMARY KEY(uid, action, target));
CREATE TABLE IF NOT EXISTS contest_calendar (
    contest INTEGER PRIMARY KEY, start INTEGER NOT NULL, settled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY, contest INTEGER, target INTEGER, reporter INTEGER, reason INTEGER, description TEXT,
    created INTEGER NOT NULL, resolved INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS reports_target ON reports(target, resolved);
CREATE INDEX IF NOT EXISTS reports_reporter ON reports(reporter);
CREATE TABLE IF NOT EXISTS contest_bans (
    contest INTEGER, owner INTEGER, kind INTEGER, PRIMARY KEY(contest,owner,kind));
CREATE TABLE IF NOT EXISTS contest_entries (
    contest INTEGER, share INTEGER, owner INTEGER, kind INTEGER,
    PRIMARY KEY(contest, share), UNIQUE(contest, owner, kind));
CREATE TABLE IF NOT EXISTS contest_votes (
    contest INTEGER, uid INTEGER, round INTEGER, share INTEGER,
    PRIMARY KEY(contest, uid, round, share));
CREATE INDEX IF NOT EXISTS votes_by_entry ON contest_votes(contest, share);
CREATE TRIGGER IF NOT EXISTS withdraw_entry AFTER DELETE ON contest_entries
BEGIN
    DELETE FROM contest_votes WHERE contest=OLD.contest AND share=OLD.share;
END;
CREATE TRIGGER IF NOT EXISTS withdraw_publication AFTER DELETE ON workshop
BEGIN
    DELETE FROM contest_entries WHERE share=OLD.id
        AND contest NOT IN (SELECT contest FROM contest_calendar WHERE settled=1);
END;
CREATE TABLE IF NOT EXISTS workshop_downloads (
    share INTEGER, uid INTEGER, time INTEGER, PRIMARY KEY(share, uid));
CREATE TABLE IF NOT EXISTS workshop_copies (
    uid INTEGER, kind INTEGER, idx INTEGER, source BLOB, PRIMARY KEY(uid,kind,idx));
"""


class WorkshopStore:
    def __init__(self, db, lock):
        self.db, self.lock = db, lock
        with lock:
            db.executescript(_SCHEMA)
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='contest_reports'").fetchone():
                with db:
                    db.execute("BEGIN")
                    db.execute("INSERT INTO reports SELECT id,contest,share,reporter,reason,description,0,0 FROM contest_reports")
                    db.execute("DROP TABLE contest_reports")

    @contextmanager
    def transaction(self):
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield self.db

    def query(self, sql, *args):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def single(self, sql, *args):
        rows = self.query(sql, *args)
        return rows[0] if rows else None

    def snapshot(self, owner, kind, index, info, preview, content, shadow=False, notes=""):
        with self.lock:
            self.db.execute("BEGIN")
            try:
                if not info.id:
                    info.id = self.db.execute(
                        "INSERT INTO workshop(owner,kind,idx,shadow) VALUES(?,?,?,?)",
                        (owner, kind, index, shadow)).lastrowid
                self.db.execute("UPDATE workshop SET info=?,preview=?,content=? WHERE id=?",
                                (info.SerializeToString(), preview, content, info.id))
                if not shadow:
                    self.db.execute("INSERT INTO workshop_versions VALUES(?,?,?,?)",
                                    (info.id, info.version, notes, info.updateTime))
                self.db.commit()
            except Exception:
                self.db.rollback()
                raise
