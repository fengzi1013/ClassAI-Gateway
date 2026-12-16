"""ClassAI-Gateway 3.1 database schema and helpers.
SQLite is configured for WAL mode and foreign-key enforcement.
"""
from __future__ import annotations
import hashlib, hmac, secrets, sqlite3, time
from pathlib import Path

SCHEMA = r'''
CREATE TABLE IF NOT EXISTS admin_users (
 id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, display_name TEXT NOT NULL DEFAULT '',
 role TEXT NOT NULL DEFAULT 'teacher' CHECK(role IN ('admin','teacher')),
 enabled INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_sessions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, admin_id INTEGER NOT NULL,
 token_hash TEXT NOT NULL UNIQUE, expires_at INTEGER NOT NULL, created_at INTEGER NOT NULL,
 FOREIGN KEY(admin_id) REFERENCES admin_users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS students (
 id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, display_name TEXT NOT NULL,
 class_name TEXT NOT NULL DEFAULT '', student_no TEXT NOT NULL DEFAULT '',
 profile_note TEXT NOT NULL DEFAULT '',
 enabled INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_students_class ON students(class_name, enabled);
CREATE TABLE IF NOT EXISTS student_sessions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL,
 token_hash TEXT NOT NULL UNIQUE, expires_at INTEGER NOT NULL, created_at INTEGER NOT NULL,
 last_ip TEXT NOT NULL DEFAULT '', last_user_agent TEXT NOT NULL DEFAULT '',
 FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS devices (
 id INTEGER PRIMARY KEY AUTOINCREMENT, ip TEXT NOT NULL UNIQUE,
 device_code TEXT NOT NULL UNIQUE, enabled INTEGER NOT NULL DEFAULT 1,
 created_at INTEGER NOT NULL, last_seen INTEGER
);
CREATE TABLE IF NOT EXISTS courses (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, grade TEXT NOT NULL DEFAULT '',
 quota INTEGER NOT NULL CHECK(quota BETWEEN 1 AND 500), status TEXT NOT NULL DEFAULT 'draft'
 CHECK(status IN ('draft','active','ended')), created_by INTEGER, created_at INTEGER NOT NULL,
 started_at INTEGER, ended_at INTEGER,
 FOREIGN KEY(created_by) REFERENCES admin_users(id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_course ON courses(status) WHERE status='active';
CREATE TABLE IF NOT EXISTS course_students (
 id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
 quota INTEGER NOT NULL CHECK(quota BETWEEN 1 AND 500), used_count INTEGER NOT NULL DEFAULT 0,
 joined_at INTEGER NOT NULL, last_active_at INTEGER,
 UNIQUE(course_id, student_id), FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE,
 FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE
);
-- 每节课加入了哪些班级。名单以班级为单位维护：编辑班级时按这张表同步 course_students。
CREATE TABLE IF NOT EXISTS course_classes (
 course_id INTEGER NOT NULL, class_name TEXT NOT NULL, created_at INTEGER NOT NULL,
 PRIMARY KEY(course_id, class_name),
 FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS course_devices (
 id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL, device_id INTEGER NOT NULL,
 first_seen_at INTEGER NOT NULL, last_seen_at INTEGER,
 UNIQUE(course_id, device_id), FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE,
 FOREIGN KEY(device_id) REFERENCES devices(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS tasks (
 id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL, title TEXT NOT NULL,
 subject TEXT NOT NULL DEFAULT '', learning_objectives TEXT NOT NULL DEFAULT '',
 inquiry_question TEXT NOT NULL DEFAULT '', guidance_json TEXT NOT NULL DEFAULT '[]',
 requirements TEXT NOT NULL DEFAULT '', rubric_json TEXT NOT NULL DEFAULT '{}',
 status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','closed')),
 due_at INTEGER, worksheet_filename TEXT NOT NULL DEFAULT '', worksheet_original_name TEXT NOT NULL DEFAULT '', worksheet_mime TEXT NOT NULL DEFAULT '', worksheet_size INTEGER NOT NULL DEFAULT 0, worksheet_html TEXT NOT NULL DEFAULT '', worksheet_html_source_id INTEGER, created_by INTEGER, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE,
 FOREIGN KEY(created_by) REFERENCES admin_users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_course_status ON tasks(course_id,status);
CREATE TABLE IF NOT EXISTS task_submissions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
 content TEXT NOT NULL DEFAULT '', attachment_json TEXT NOT NULL DEFAULT '[]',
 answers_json TEXT NOT NULL DEFAULT '[]',
 status TEXT NOT NULL DEFAULT 'submitted' CHECK(status IN ('draft','submitted','reviewed')),
 submitted_at INTEGER, updated_at INTEGER NOT NULL,
 UNIQUE(task_id,student_id), FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE,
 FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS conversations (
 id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL, course_id INTEGER,
 task_id INTEGER, mode TEXT NOT NULL DEFAULT 'guided' CHECK(mode IN ('guided','normal')),
 title TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
 FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE,
 FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE SET NULL,
 FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_conversations_student ON conversations(student_id,updated_at);
CREATE TABLE IF NOT EXISTS chat_messages (
 id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('system','user','assistant')),
 content TEXT NOT NULL, contains_image INTEGER NOT NULL DEFAULT 0,
 prompt_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0,
 created_at INTEGER NOT NULL,
 FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON chat_messages(conversation_id,id);
CREATE TABLE IF NOT EXISTS learning_profiles (
 id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL UNIQUE,
 strengths_json TEXT NOT NULL DEFAULT '[]', interests_json TEXT NOT NULL DEFAULT '[]',
 teacher_notes TEXT NOT NULL DEFAULT '', updated_at INTEGER NOT NULL,
 FOREIGN KEY(student_id) REFERENCES students(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS evaluations (
 id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id INTEGER NOT NULL, evaluator_id INTEGER,
 rubric_json TEXT NOT NULL DEFAULT '{}', score REAL, feedback TEXT NOT NULL DEFAULT '',
 created_at INTEGER NOT NULL,
 FOREIGN KEY(submission_id) REFERENCES task_submissions(id) ON DELETE CASCADE,
 FOREIGN KEY(evaluator_id) REFERENCES admin_users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS task_reference_answers (
 id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL UNIQUE,
 stored_name TEXT NOT NULL DEFAULT '', original_name TEXT NOT NULL DEFAULT '',
 mime TEXT NOT NULL DEFAULT '', size INTEGER NOT NULL DEFAULT 0,
 extracted_text TEXT NOT NULL DEFAULT '', page_note TEXT NOT NULL DEFAULT '',
 uploaded_at INTEGER NOT NULL,
 FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS audit_logs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, actor_type TEXT NOT NULL, actor_id INTEGER,
 action TEXT NOT NULL, target_type TEXT NOT NULL DEFAULT '', target_id INTEGER,
 ip TEXT NOT NULL DEFAULT '', detail_json TEXT NOT NULL DEFAULT '{}', created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at);
-- Compatibility tables retained for 2.0 migration/temporary rollback.
CREATE TABLE IF NOT EXISTS admins(session_hash TEXT PRIMARY KEY, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS usage(id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL, device_id INTEGER NOT NULL, requests INTEGER NOT NULL DEFAULT 0, prompt_tokens INTEGER NOT NULL DEFAULT 0, completion_tokens INTEGER NOT NULL DEFAULT 0, last_seen INTEGER, last_preview TEXT DEFAULT '', UNIQUE(course_id,device_id));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER, device_code TEXT, event_type TEXT NOT NULL, created_at INTEGER NOT NULL, detail TEXT DEFAULT '');
'''

def connect(path: str | Path):
    c = sqlite3.connect(str(path), timeout=20)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('PRAGMA busy_timeout=20000')
    return c

def initialize(path: str | Path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as c:
        c.executescript(SCHEMA)
        # Additive migrations for databases created by Gateway 2.0.
        for table, column, declaration in [
            ('devices','last_seen','INTEGER'),
            ('courses','created_by','INTEGER'),
            ('courses','started_at','INTEGER'),
            ('tasks','worksheet_filename',"TEXT NOT NULL DEFAULT ''"),
            ('tasks','worksheet_original_name',"TEXT NOT NULL DEFAULT ''"),
            ('tasks','worksheet_mime',"TEXT NOT NULL DEFAULT ''"),
            ('tasks','worksheet_size','INTEGER NOT NULL DEFAULT 0'),
            # 3.2：交互式 HTML 任务单，以及学生自填的“我的学习目标/兴趣”。
            ('tasks','worksheet_html',"TEXT NOT NULL DEFAULT ''"),
            ('tasks','worksheet_html_source_id','INTEGER'),
            ('task_submissions','answers_json',"TEXT NOT NULL DEFAULT '[]'"),
            ('students','profile_note',"TEXT NOT NULL DEFAULT ''"),
        ]:
            present = {r['name'] for r in c.execute(f'PRAGMA table_info({table})').fetchall()}
            if column not in present:
                c.execute(f'ALTER TABLE {table} ADD COLUMN {column} {declaration}')
        c.execute("INSERT OR IGNORE INTO learning_profiles(student_id,updated_at) SELECT id,? FROM students", (int(time.time()),))

def hash_password(password: str, salt: bytes | None = None) -> str:
    if len(password) < 6:
        raise ValueError('密码至少6位')
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 310_000)
    return 'pbkdf2_sha256$310000$%s$%s' % (salt.hex(), digest.hex())

def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, rounds, salt_hex, digest_hex = encoded.split('$')
        if scheme != 'pbkdf2_sha256': return False
        actual = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt_hex), int(rounds)).hex()
        return hmac.compare_digest(actual, digest_hex)
    except Exception:
        return False

def token_hash(token: str, secret: str) -> str:
    return hashlib.sha256((secret + token).encode()).hexdigest()
