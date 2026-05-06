# Memory SQLite Spec

## 1. Overview

This document defines the SQLite data model for a personal memory system.

The system stores long-term, time-aware memories for one app owner and multiple people related to that owner. Each person can have memories across categories such as personal profile, projects, habits, goals, relationships, health, interests, and career planning.

The core idea is that a memory is not a static field. A memory is modeled as a **Memory Stream** whose state can evolve over time through multiple **Memory Versions**.

```text
App User
  └── Person
        └── Memory Stream
              └── Memory Version
```

---

## 2. Goals

The database should support:

1. Storing memories for one app owner.
2. Storing memories for multiple people, such as the owner, partner, friends, family, colleagues, and other important contacts.
3. Giving each person a full memory structure across all major memory categories.
4. Representing memory as a time-aware stream.
5. Tracking how a memory changes over time.
6. Querying the current state of a memory.
7. Querying a memory at a specific point in time.
8. Querying the full history of a memory.
9. Supporting flexible JSON payloads for different memory types.
10. Allowing future extension for search, tags, embeddings, and provenance.

---

## 3. Non-goals

This spec does not attempt to solve the following in the initial version:

1. Cross-device synchronization.
2. Conflict resolution across multiple writers.
3. End-to-end encryption.
4. Vector search storage.
5. Access control among multiple app users.
6. Full audit logging of every SQL operation.
7. Automatic memory extraction from chat transcripts.

These can be added later without invalidating the core schema.

---

## 4. Key Concepts

### 4.1 App User

An `app_user` is the owner of a memory database.

In most local-first use cases, there may only be one app user. However, the model allows multiple app users for future flexibility.

Example:

```text
app_user: myself
```

---

### 4.2 Person

A `person` is a memory subject.

A person can be:

* The app owner.
* A romantic partner.
* A friend.
* A family member.
* A colleague.
* Any person the owner wants to remember information about.

Each app user should have exactly one primary person representing themselves.

Example:

```text
owner_user: myself
  person: myself, is_primary = true
  person: girlfriend, is_primary = false
  person: friend_a, is_primary = false
```

---

### 4.3 Memory Category

A `memory_category` defines the high-level type of a memory.

Initial categories:

1. Personal basic information.
2. Project.
3. Habit.
4. Goal.
5. Relationship.
6. Health.
7. Interest.
8. Career planning.

Categories are stored in a table instead of being hard-coded, so the system can support additional categories later.

---

### 4.4 Memory Stream

A `memory_stream` represents a stable, long-lived memory topic.

Examples:

```text
My name
My birthday
My height
My career direction
My relationship with my girlfriend
My sleep habit
Project: Personal Memory System
Girlfriend's favorite food
Girlfriend's birthday
Friend A's current job
```

A memory stream should usually represent one coherent topic that may change over time.

---

### 4.5 Memory Version

A `memory_version` is one state of a memory stream at a point or interval in time.

Example memory stream:

```text
Career direction
```

Versions:

```text
2023-01-01: Wants to become a backend engineer.
2025-06-01: Wants to transition into AI product work.
2026-05-06: Wants to build a personal AI memory system.
```

A memory version has two important time dimensions:

1. **Validity time**: when the memory was true in the real world.
2. **Recorded time**: when the system learned or recorded it.

For example, if the user tells the system in 2026 that they started working out in 2024:

```text
valid_from = 2024-01-01
recorded_at = 2026-05-06
```

---

## 5. Memory Categories

The initial category set is:

| Code             | Name                       | Description                                            |
| ---------------- | -------------------------- | ------------------------------------------------------ |
| `personal_basic` | Personal Basic Information | Name, birthday, height, basic profile information.     |
| `project`        | Project                    | Personal, work, side, or long-term projects.           |
| `habit`          | Habit                      | Recurring behavior patterns.                           |
| `goal`           | Goal                       | Desired future outcomes.                               |
| `relationship`   | Relationship               | Relationships with other people.                       |
| `health`         | Health                     | Physical and mental health information.                |
| `interest`       | Interest                   | Hobbies, preferences, and interests.                   |
| `career`         | Career Planning            | Career direction, job preferences, professional goals. |

Future examples:

| Code              | Name            |
| ----------------- | --------------- |
| `finance`         | Finance         |
| `travel`          | Travel          |
| `education`       | Education       |
| `family`          | Family          |
| `preference`      | Preference      |
| `belief`          | Belief          |
| `important_event` | Important Event |

---

## 6. SQLite Requirements

The database should enable foreign keys:

```sql
PRAGMA foreign_keys = ON;
```

Recommended journal mode:

```sql
PRAGMA journal_mode = WAL;
```

Recommended busy timeout:

```sql
PRAGMA busy_timeout = 5000;
```

Recommended encoding:

```sql
PRAGMA encoding = 'UTF-8';
```

SQLite version should support:

1. Partial indexes.
2. JSON functions.
3. FTS5, if full-text search is enabled later.

---

## 7. Schema

### 7.1 `app_users`

Stores app-level users.

```sql
CREATE TABLE app_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    username TEXT NOT NULL,
    display_name TEXT,
    timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',

    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

Indexes:

```sql
CREATE INDEX idx_app_users_username
ON app_users(username);
```

---

### 7.2 `persons`

Stores people whose memories are being tracked.

```sql
CREATE TABLE persons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    owner_user_id INTEGER NOT NULL,

    display_name TEXT NOT NULL,
    nickname TEXT,
    avatar_uri TEXT,

    is_primary INTEGER NOT NULL DEFAULT 0,

    notes TEXT,

    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,

    CHECK (is_primary IN (0, 1))
);
```

Each app user can have only one primary person:

```sql
CREATE UNIQUE INDEX ux_primary_person_per_owner
ON persons(owner_user_id)
WHERE is_primary = 1;
```

Common query index:

```sql
CREATE INDEX idx_persons_owner_user_id
ON persons(owner_user_id);
```

---

### 7.3 `memory_categories`

Stores memory categories and optional category hierarchy.

```sql
CREATE TABLE memory_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    parent_id INTEGER,
    description TEXT,

    sort_order INTEGER NOT NULL DEFAULT 0,
    is_system INTEGER NOT NULL DEFAULT 1,

    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (parent_id) REFERENCES memory_categories(id),

    CHECK (is_system IN (0, 1))
);
```

Seed data:

```sql
INSERT INTO memory_categories (code, name, description, sort_order) VALUES
('personal_basic', 'Personal Basic Information', 'Name, birthday, height, and basic personal information.', 10),
('project', 'Project', 'Personal, work, side, or long-term projects.', 20),
('habit', 'Habit', 'Recurring behavior patterns.', 30),
('goal', 'Goal', 'Desired future outcomes.', 40),
('relationship', 'Relationship', 'Relationships with partners, friends, family, and others.', 50),
('health', 'Health', 'Physical and mental health information.', 60),
('interest', 'Interest', 'Hobbies, preferences, and interests.', 70),
('career', 'Career Planning', 'Career direction, professional goals, and job preferences.', 80);
```

---

### 7.4 `memory_streams`

Stores long-lived memory topics.

```sql
CREATE TABLE memory_streams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    owner_user_id INTEGER NOT NULL,
    subject_person_id INTEGER NOT NULL,
    related_person_id INTEGER,
    category_id INTEGER NOT NULL,

    stream_key TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,

    status TEXT NOT NULL DEFAULT 'active',
    importance INTEGER NOT NULL DEFAULT 0,
    sensitivity TEXT NOT NULL DEFAULT 'normal',

    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_person_id) REFERENCES persons(id) ON DELETE CASCADE,
    FOREIGN KEY (related_person_id) REFERENCES persons(id) ON DELETE SET NULL,
    FOREIGN KEY (category_id) REFERENCES memory_categories(id),

    CHECK (status IN ('active', 'archived', 'deleted')),
    CHECK (importance >= 0 AND importance <= 100),
    CHECK (sensitivity IN ('low', 'normal', 'high', 'private'))
);
```

Unique identity index:

```sql
CREATE UNIQUE INDEX ux_memory_stream_identity
ON memory_streams (
    owner_user_id,
    subject_person_id,
    category_id,
    stream_key,
    COALESCE(related_person_id, -1)
);
```

Common indexes:

```sql
CREATE INDEX idx_memory_streams_owner_subject
ON memory_streams(owner_user_id, subject_person_id);

CREATE INDEX idx_memory_streams_category
ON memory_streams(category_id);

CREATE INDEX idx_memory_streams_related_person
ON memory_streams(related_person_id);

CREATE INDEX idx_memory_streams_status
ON memory_streams(status);
```

---

### 7.5 `memory_versions`

Stores time-aware states of a memory stream.

```sql
CREATE TABLE memory_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    stream_id INTEGER NOT NULL,
    version_no INTEGER NOT NULL,

    valid_from TEXT NOT NULL,
    valid_to TEXT,

    recorded_at TEXT NOT NULL DEFAULT (datetime('now')),
    observed_at TEXT,

    operation TEXT NOT NULL DEFAULT 'set',

    summary TEXT NOT NULL,
    value_json TEXT NOT NULL,

    confidence REAL NOT NULL DEFAULT 1.0,

    source_type TEXT,
    source_ref TEXT,

    created_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (stream_id) REFERENCES memory_streams(id) ON DELETE CASCADE,

    UNIQUE (stream_id, version_no),

    CHECK (operation IN ('set', 'update', 'correct', 'delete', 'note')),
    CHECK (confidence >= 0 AND confidence <= 1),
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    CHECK (json_valid(value_json))
);
```

Indexes:

```sql
CREATE INDEX idx_memory_versions_stream_id
ON memory_versions(stream_id);

CREATE INDEX idx_memory_versions_valid_range
ON memory_versions(stream_id, valid_from, valid_to);

CREATE INDEX idx_memory_versions_recorded_at
ON memory_versions(recorded_at);

CREATE INDEX idx_memory_versions_observed_at
ON memory_versions(observed_at);
```

Current version partial index:

```sql
CREATE INDEX idx_memory_versions_current
ON memory_versions(stream_id)
WHERE valid_to IS NULL AND operation != 'delete';
```

---

## 8. Views

### 8.1 `current_memory_versions`

Returns the current active state of all active memory streams.

```sql
CREATE VIEW current_memory_versions AS
SELECT
    s.id AS stream_id,
    s.owner_user_id,
    s.subject_person_id,
    s.related_person_id,
    s.category_id,
    s.stream_key,
    s.title,
    s.description,
    s.status AS stream_status,
    s.importance,
    s.sensitivity,

    v.id AS version_id,
    v.version_no,
    v.valid_from,
    v.valid_to,
    v.recorded_at,
    v.observed_at,
    v.operation,
    v.summary,
    v.value_json,
    v.confidence,
    v.source_type,
    v.source_ref
FROM memory_streams s
JOIN memory_versions v ON v.stream_id = s.id
WHERE
    s.status = 'active'
    AND v.valid_to IS NULL
    AND v.operation != 'delete';
```

---

### 8.2 `memory_stream_overview`

Returns memory streams with category and person names.

```sql
CREATE VIEW memory_stream_overview AS
SELECT
    s.id AS stream_id,
    s.owner_user_id,
    s.subject_person_id,
    p.display_name AS subject_display_name,
    s.related_person_id,
    rp.display_name AS related_display_name,
    c.code AS category_code,
    c.name AS category_name,
    s.stream_key,
    s.title,
    s.status,
    s.importance,
    s.sensitivity,
    s.created_at,
    s.updated_at
FROM memory_streams s
JOIN persons p ON p.id = s.subject_person_id
LEFT JOIN persons rp ON rp.id = s.related_person_id
JOIN memory_categories c ON c.id = s.category_id;
```

---

## 9. Triggers

### 9.1 Update `persons.updated_at`

```sql
CREATE TRIGGER trg_persons_updated_at
AFTER UPDATE ON persons
FOR EACH ROW
BEGIN
    UPDATE persons
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;
```

### 9.2 Update `memory_streams.updated_at`

```sql
CREATE TRIGGER trg_memory_streams_updated_at
AFTER UPDATE ON memory_streams
FOR EACH ROW
BEGIN
    UPDATE memory_streams
    SET updated_at = datetime('now')
    WHERE id = OLD.id;
END;
```

### 9.3 Touch stream when a version is inserted

```sql
CREATE TRIGGER trg_memory_versions_insert_touch_stream
AFTER INSERT ON memory_versions
FOR EACH ROW
BEGIN
    UPDATE memory_streams
    SET updated_at = datetime('now')
    WHERE id = NEW.stream_id;
END;
```

---

## 10. Data Invariants

The application layer should maintain the following invariants:

1. Each `app_user` should have exactly one primary `person`.
2. A `memory_stream` belongs to one `subject_person`.
3. `related_person_id` is optional and should mainly be used for relationship memories.
4. A stream should have at most one current version where `valid_to IS NULL` and `operation != 'delete'`.
5. New updates should close the previous current version before inserting the new version.
6. `valid_from` and `valid_to` describe real-world validity, not database insertion time.
7. `recorded_at` describes when the system recorded the memory.
8. `observed_at` describes when the information was observed, heard, or inferred.
9. `value_json` must always be valid JSON.
10. `summary` should be human-readable and suitable for display.

SQLite cannot easily enforce all temporal overlap constraints without complex triggers. The application should enforce them during writes.

---

## 11. Memory Stream Granularity

A memory stream should be neither too broad nor too narrow.

Recommended rule:

```text
One stable long-term topic = one memory stream.
```

Good examples:

```text
My name
My height
My birthday
My current career direction
My sleep habit
My relationship with my girlfriend
Girlfriend's birthday
Girlfriend's favorite food
Project: Personal Memory System
```

Bad examples:

```text
All personal information in one stream
Every sentence as one memory stream
Every daily exercise record as a separate long-term stream
All information about girlfriend in one stream
```

---

## 12. JSON Payload Guidelines

The system uses flexible JSON payloads because different memory categories need different shapes.

However, each category should still follow a recommended structure.

### 12.1 Personal Basic Information

#### Name

```json
{
  "name": "Zhang San",
  "name_type": "legal",
  "language": "zh-CN"
}
```

#### Birthday

```json
{
  "birthday": "1998-04-12",
  "calendar": "solar",
  "timezone": "Asia/Shanghai"
}
```

#### Height

```json
{
  "height_cm": 175
}
```

---

### 12.2 Project

```json
{
  "project_name": "Personal Memory System",
  "status": "active",
  "role": "creator",
  "description": "A local-first memory database and assistant.",
  "goals": [
    "Store personal memories",
    "Track memory changes over time",
    "Support multiple memory subjects"
  ],
  "start_date": "2026-05-06"
}
```

Recommended `status` values:

```text
idea
active
paused
completed
abandoned
```

---

### 12.3 Habit

```json
{
  "habit": "Sleep late",
  "frequency": "most_workdays",
  "pattern": "Usually sleeps after 1 AM",
  "impact": "Lower energy the next day"
}
```

---

### 12.4 Goal

```json
{
  "goal": "Build a personal memory system",
  "status": "in_progress",
  "priority": "high",
  "target_date": "2026-12-31",
  "success_criteria": [
    "Can store multiple people",
    "Can show memory history",
    "Can query current memory state"
  ]
}
```

Recommended `status` values:

```text
not_started
in_progress
paused
achieved
abandoned
```

---

### 12.5 Relationship

For relationship memories, use both `subject_person_id` and `related_person_id`.

```json
{
  "relation_type": "romantic_partner",
  "status": "together",
  "since": "2023-08-01",
  "closeness": 0.95,
  "notes": "Long-term stable relationship"
}
```

Recommended `relation_type` values:

```text
self
romantic_partner
friend
family
colleague
mentor
mentee
acquaintance
other
```

---

### 12.6 Health

```json
{
  "aspect": "sleep",
  "quality": "unstable",
  "average_hours": 6.5,
  "notes": "Recently sleeps less than desired"
}
```

Possible health aspects:

```text
sleep
exercise
diet
mental_health
medical_condition
medication
allergy
body_metric
```

---

### 12.7 Interest

```json
{
  "interest": "photography",
  "level": "beginner",
  "topics": ["street photography", "portrait", "travel photography"]
}
```

---

### 12.8 Career Planning

```json
{
  "current_direction": "AI product and AI application development",
  "previous_direction": "backend development",
  "motivation": "Wants to combine technical skills with product creation",
  "preferred_roles": ["AI product manager", "AI application developer", "founder"]
}
```

---

## 13. Write Flows

### 13.1 Create an App User and Primary Person

```sql
BEGIN;

INSERT INTO app_users (username, display_name, timezone)
VALUES ('myself', 'Myself', 'Asia/Shanghai');

INSERT INTO persons (owner_user_id, display_name, nickname, is_primary)
VALUES (last_insert_rowid(), 'Myself', 'me', 1);

COMMIT;
```

In application code, store the inserted `app_users.id` before inserting the person if additional operations are needed.

---

### 13.2 Create a Memory Stream With First Version

Example: create a height memory.

```sql
BEGIN;

INSERT INTO memory_streams (
    owner_user_id,
    subject_person_id,
    category_id,
    stream_key,
    title,
    description,
    importance,
    sensitivity
) VALUES (
    :owner_user_id,
    :subject_person_id,
    :category_id,
    'profile.height',
    'Height',
    'The person\'s height.',
    30,
    'normal'
);

INSERT INTO memory_versions (
    stream_id,
    version_no,
    valid_from,
    operation,
    summary,
    value_json,
    confidence,
    source_type
) VALUES (
    last_insert_rowid(),
    1,
    :valid_from,
    'set',
    'Height is 175 cm.',
    '{"height_cm":175}',
    0.95,
    'user_input'
);

COMMIT;
```

---

### 13.3 Update a Memory Stream

When a memory changes, close the current version and insert a new one.

```sql
BEGIN;

UPDATE memory_versions
SET valid_to = :new_valid_from
WHERE stream_id = :stream_id
  AND valid_to IS NULL
  AND operation != 'delete';

INSERT INTO memory_versions (
    stream_id,
    version_no,
    valid_from,
    valid_to,
    operation,
    summary,
    value_json,
    confidence,
    source_type,
    source_ref
) VALUES (
    :stream_id,
    :next_version_no,
    :new_valid_from,
    NULL,
    'update',
    :summary,
    :value_json,
    :confidence,
    :source_type,
    :source_ref
);

COMMIT;
```

The application should calculate `next_version_no` as:

```sql
SELECT COALESCE(MAX(version_no), 0) + 1
FROM memory_versions
WHERE stream_id = :stream_id;
```

---

### 13.4 Correct a Previous Memory

Use `operation = 'correct'` when the previous memory was wrong, rather than naturally changed.

Example:

```text
Wrong: birthday recorded as 1998-04-13.
Correct: birthday is actually 1998-04-12.
```

Recommended flow:

1. Close the current version.
2. Insert a correction version.
3. Use `source_ref` to optionally reference the reason or source.

```sql
BEGIN;

UPDATE memory_versions
SET valid_to = :correction_valid_from
WHERE stream_id = :stream_id
  AND valid_to IS NULL
  AND operation != 'delete';

INSERT INTO memory_versions (
    stream_id,
    version_no,
    valid_from,
    operation,
    summary,
    value_json,
    confidence,
    source_type,
    source_ref
) VALUES (
    :stream_id,
    :next_version_no,
    :correction_valid_from,
    'correct',
    :summary,
    :value_json,
    :confidence,
    :source_type,
    :source_ref
);

COMMIT;
```

---

### 13.5 Delete a Memory Semantically

The preferred deletion model is soft deletion.

To delete the current memory state while preserving history:

```sql
BEGIN;

UPDATE memory_versions
SET valid_to = :deleted_at
WHERE stream_id = :stream_id
  AND valid_to IS NULL
  AND operation != 'delete';

INSERT INTO memory_versions (
    stream_id,
    version_no,
    valid_from,
    operation,
    summary,
    value_json,
    confidence
) VALUES (
    :stream_id,
    :next_version_no,
    :deleted_at,
    'delete',
    'This memory was deleted.',
    '{}',
    1.0
);

UPDATE memory_streams
SET status = 'deleted'
WHERE id = :stream_id;

COMMIT;
```

---

## 14. Read Queries

### 14.1 Get Current Memories for a Person

```sql
SELECT
    c.name AS category_name,
    m.title,
    m.summary,
    m.value_json,
    m.confidence,
    m.valid_from,
    m.recorded_at
FROM current_memory_versions m
JOIN memory_categories c ON c.id = m.category_id
WHERE m.owner_user_id = :owner_user_id
  AND m.subject_person_id = :person_id
ORDER BY c.sort_order, m.importance DESC, m.title;
```

---

### 14.2 Get Current Memories for a Person by Category

```sql
SELECT
    m.title,
    m.summary,
    m.value_json,
    m.confidence,
    m.valid_from
FROM current_memory_versions m
JOIN memory_categories c ON c.id = m.category_id
WHERE m.owner_user_id = :owner_user_id
  AND m.subject_person_id = :person_id
  AND c.code = :category_code
ORDER BY m.importance DESC, m.title;
```

---

### 14.3 Get a Memory at a Specific Time

```sql
SELECT
    s.title,
    v.summary,
    v.value_json,
    v.confidence,
    v.valid_from,
    v.valid_to
FROM memory_streams s
JOIN memory_versions v ON v.stream_id = s.id
WHERE s.owner_user_id = :owner_user_id
  AND s.subject_person_id = :person_id
  AND s.status = 'active'
  AND v.valid_from <= :target_time
  AND (v.valid_to IS NULL OR v.valid_to > :target_time)
  AND v.operation != 'delete'
ORDER BY s.importance DESC, s.title;
```

---

### 14.4 Get Full History of One Memory Stream

```sql
SELECT
    version_no,
    valid_from,
    valid_to,
    operation,
    summary,
    value_json,
    confidence,
    recorded_at,
    observed_at,
    source_type,
    source_ref
FROM memory_versions
WHERE stream_id = :stream_id
ORDER BY valid_from ASC, version_no ASC;
```

---

### 14.5 Find Relationship Memories Between Two People

```sql
SELECT
    m.title,
    m.summary,
    m.value_json,
    m.valid_from,
    m.confidence
FROM current_memory_versions m
JOIN memory_categories c ON c.id = m.category_id
WHERE m.owner_user_id = :owner_user_id
  AND c.code = 'relationship'
  AND (
      (m.subject_person_id = :person_a AND m.related_person_id = :person_b)
      OR
      (m.subject_person_id = :person_b AND m.related_person_id = :person_a)
  );
```

---

### 14.6 Get Important Memories

```sql
SELECT
    p.display_name AS person_name,
    c.name AS category_name,
    m.title,
    m.summary,
    m.importance,
    m.sensitivity
FROM current_memory_versions m
JOIN persons p ON p.id = m.subject_person_id
JOIN memory_categories c ON c.id = m.category_id
WHERE m.owner_user_id = :owner_user_id
  AND m.importance >= :min_importance
ORDER BY m.importance DESC, p.display_name, c.sort_order;
```

---

## 15. Example Data

### 15.1 Create Owner and Two People

```sql
INSERT INTO app_users (username, display_name, timezone)
VALUES ('owner', 'Owner', 'Asia/Shanghai');

INSERT INTO persons (owner_user_id, display_name, nickname, is_primary)
VALUES (1, 'Owner', 'me', 1);

INSERT INTO persons (owner_user_id, display_name, nickname, is_primary)
VALUES (1, 'Girlfriend', 'gf', 0);
```

---

### 15.2 Create a Career Direction Memory

```sql
INSERT INTO memory_streams (
    owner_user_id,
    subject_person_id,
    category_id,
    stream_key,
    title,
    description,
    importance,
    sensitivity
) VALUES (
    1,
    1,
    (SELECT id FROM memory_categories WHERE code = 'career'),
    'career.direction',
    'Career Direction',
    'Current long-term career direction.',
    90,
    'normal'
);

INSERT INTO memory_versions (
    stream_id,
    version_no,
    valid_from,
    operation,
    summary,
    value_json,
    confidence,
    source_type
) VALUES (
    last_insert_rowid(),
    1,
    '2026-05-06T00:00:00+08:00',
    'set',
    'Wants to build AI products and personal AI applications.',
    '{"current_direction":"AI product and AI application development","motivation":"Wants to combine technical skills with product creation"}',
    0.9,
    'user_input'
);
```

---

### 15.3 Create a Relationship Memory

```sql
INSERT INTO memory_streams (
    owner_user_id,
    subject_person_id,
    related_person_id,
    category_id,
    stream_key,
    title,
    description,
    importance,
    sensitivity
) VALUES (
    1,
    1,
    2,
    (SELECT id FROM memory_categories WHERE code = 'relationship'),
    'relationship.romantic_partner',
    'Relationship with Girlfriend',
    'Romantic relationship between owner and girlfriend.',
    100,
    'private'
);

INSERT INTO memory_versions (
    stream_id,
    version_no,
    valid_from,
    operation,
    summary,
    value_json,
    confidence,
    source_type
) VALUES (
    last_insert_rowid(),
    1,
    '2023-08-01T00:00:00+08:00',
    'set',
    'Owner and girlfriend are in a romantic relationship since 2023-08-01.',
    '{"relation_type":"romantic_partner","status":"together","since":"2023-08-01","closeness":0.95}',
    0.95,
    'user_input'
);
```

---

## 16. Optional Extension: Tags

Tags can be used to group memory streams across categories.

```sql
CREATE TABLE tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE,

    UNIQUE (owner_user_id, name)
);
```

```sql
CREATE TABLE memory_stream_tags (
    stream_id INTEGER NOT NULL,
    tag_id INTEGER NOT NULL,

    PRIMARY KEY (stream_id, tag_id),

    FOREIGN KEY (stream_id) REFERENCES memory_streams(id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
);
```

Example tags:

```text
important
private
relationship
career
health
long_term
```

---

## 17. Optional Extension: Full-text Search

SQLite FTS5 can be used for keyword search.

```sql
CREATE VIRTUAL TABLE memory_search
USING fts5(
    title,
    summary,
    content,
    stream_id UNINDEXED,
    version_id UNINDEXED
);
```

When inserting a new memory version, the application can also insert into `memory_search`:

```sql
INSERT INTO memory_search (
    title,
    summary,
    content,
    stream_id,
    version_id
) VALUES (
    :title,
    :summary,
    :content,
    :stream_id,
    :version_id
);
```

Example search:

```sql
SELECT
    stream_id,
    version_id,
    title,
    summary
FROM memory_search
WHERE memory_search MATCH 'girlfriend photography';
```

---

## 18. Optional Extension: Source Records

If the system later needs better provenance, add a `memory_sources` table.

```sql
CREATE TABLE memory_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    owner_user_id INTEGER NOT NULL,
    source_type TEXT NOT NULL,
    source_uri TEXT,
    source_title TEXT,
    source_text TEXT,

    occurred_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (owner_user_id) REFERENCES app_users(id) ON DELETE CASCADE
);
```

Then replace `source_ref` in `memory_versions` with a foreign key or keep both.

Possible `source_type` values:

```text
user_input
chat
note
imported_file
calendar
email
manual_correction
inference
```

---

## 19. Optional Extension: Embeddings

For semantic search, keep embeddings outside the initial schema or store them in a separate table.

```sql
CREATE TABLE memory_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    version_id INTEGER NOT NULL,
    model TEXT NOT NULL,
    embedding BLOB NOT NULL,
    dimensions INTEGER NOT NULL,

    created_at TEXT NOT NULL DEFAULT (datetime('now')),

    FOREIGN KEY (version_id) REFERENCES memory_versions(id) ON DELETE CASCADE,

    UNIQUE (version_id, model)
);
```

For a serious vector search system, it may be better to use a dedicated vector extension or external vector index.

---

## 20. Application-layer API Suggestions

The database can be wrapped by a small repository layer.

Recommended functions:

```text
createAppUser(input)
createPerson(ownerUserId, input)
getPrimaryPerson(ownerUserId)
listPersons(ownerUserId)

createMemoryStream(ownerUserId, subjectPersonId, input)
addMemoryVersion(streamId, input)
updateMemoryStream(streamId, input)
deleteMemoryStream(streamId)

getCurrentMemories(ownerUserId, personId)
getCurrentMemoriesByCategory(ownerUserId, personId, categoryCode)
getMemoryAtTime(ownerUserId, personId, targetTime)
getMemoryHistory(streamId)
searchMemories(ownerUserId, query)
```

The application should handle:

1. Calculating `next_version_no`.
2. Closing previous current versions.
3. Validating JSON payload shape by category.
4. Preventing overlapping validity intervals.
5. Mapping user-friendly category names to category IDs.
6. Normalizing timestamps.

---

## 21. Timestamp Format

Recommended timestamp format:

```text
YYYY-MM-DDTHH:MM:SS±HH:MM
```

Example:

```text
2026-05-06T15:30:00+08:00
```

SQLite's `datetime('now')` returns UTC-like text without timezone offset. For consistency, the application may choose to write all timestamps itself in ISO 8601 format.

Recommended policy:

1. Store absolute timestamps with timezone offset when possible.
2. Use UTC internally if the app needs cross-timezone sync.
3. Store the user's preferred timezone on `app_users.timezone`.
4. For approximate dates, store a date string in JSON and use `valid_from` as the best known lower bound.

---

## 22. Privacy and Sensitivity

The `sensitivity` field on `memory_streams` should be used to mark how private a memory is.

Recommended values:

| Value     | Meaning                      |
| --------- | ---------------------------- |
| `low`     | Low-risk information.        |
| `normal`  | Normal personal information. |
| `high`    | Sensitive information.       |
| `private` | Highly private information.  |

Examples:

| Memory                        | Sensitivity |
| ----------------------------- | ----------- |
| Favorite color                | `low`       |
| Birthday                      | `normal`    |
| Health condition              | `high`      |
| Romantic relationship details | `private`   |

The initial schema does not implement encryption. If encryption is needed later, encrypt `value_json`, `summary`, and possibly `source_ref` at the application layer.

---

## 23. Versioning Semantics

Use `operation` to describe why a version was created.

| Operation | Meaning                                                 |
| --------- | ------------------------------------------------------- |
| `set`     | Initial value or explicit setting.                      |
| `update`  | Natural change over time.                               |
| `correct` | Previous value was inaccurate.                          |
| `delete`  | Memory was deleted or invalidated.                      |
| `note`    | Additional note that may not replace the current state. |

Important distinction:

```text
update = the real world changed
correct = the previous record was wrong
```

Example:

```text
update:
The user changed career direction from backend engineering to AI product.

correct:
The system recorded the birthday as April 13, but it was actually April 12.
```

---

## 24. Handling Notes

There are two possible ways to handle small notes:

### Option A: Notes as versions

Use `operation = 'note'` in `memory_versions`.

Pros:

* Simpler schema.
* Notes appear in the stream history.

Cons:

* Notes can complicate the meaning of current version.

### Option B: Separate notes table

```sql
CREATE TABLE memory_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    stream_id INTEGER NOT NULL,
    note TEXT NOT NULL,
    noted_at TEXT NOT NULL DEFAULT (datetime('now')),
    source_type TEXT,
    source_ref TEXT,

    FOREIGN KEY (stream_id) REFERENCES memory_streams(id) ON DELETE CASCADE
);
```

Recommendation:

Use Option A for MVP. Move to Option B if notes become frequent and need separate display.

---

## 25. MVP Scope

The minimum viable database should include:

```text
app_users
persons
memory_categories
memory_streams
memory_versions
current_memory_versions view
```

This MVP supports:

1. Multiple memory subjects.
2. Full memory categories for each subject.
3. Time-aware memory streams.
4. Current state queries.
5. Historical state queries.
6. Flexible JSON payloads.

Do not include tags, FTS, embeddings, or source tables in the first migration unless immediately needed.

---

## 26. First Migration File

Recommended file name:

```text
001_init_memory_schema.sql
```

Recommended migration order:

1. Enable foreign keys in application connection setup.
2. Create `app_users`.
3. Create `persons`.
4. Create `memory_categories`.
5. Seed `memory_categories`.
6. Create `memory_streams`.
7. Create `memory_versions`.
8. Create indexes.
9. Create views.
10. Create triggers.

---

## 27. Future Design Questions

The following questions should be answered as the product evolves:

1. Should the database be one local file per app user or one shared database with multiple app users?
2. Should sensitive memories be encrypted field-by-field?
3. Should memory extraction from conversations be automatic, manual, or semi-automatic?
4. Should inferred memories have lower default confidence?
5. How should conflicting memories be presented to the user?
6. Should relationship memories be symmetric or directional?
7. Should some categories have stricter JSON schemas?
8. Should old versions be hidden by default or visible in a timeline?
9. Should deleted memories be recoverable?
10. Should search operate on current memories only or all historical versions?

---

## 28. Summary

The core schema is built around this model:

```text
An app user owns multiple people.
Each person has many memory streams.
Each memory stream belongs to a category.
Each memory stream evolves through memory versions over time.
```

The two most important tables are:

```text
memory_streams   -- what the memory is
memory_versions  -- how the memory changes over time
```

This design keeps the system flexible, time-aware, and extensible while still being simple enough for an SQLite MVP.
