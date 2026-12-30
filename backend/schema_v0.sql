-- The schema as it was before backend/migrations.py: test_migrations.py starts from it. Never edit.
CREATE TABLE exchange_cycles (
    id INTEGER NOT NULL,
    status VARCHAR(10) NOT NULL,
    created_at DATETIME NOT NULL,
    expires_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (status IN ('proposed', 'active', 'dissolved', 'completed'))
);
CREATE TABLE settings (
    "key" VARCHAR(30) NOT NULL,
    value VARCHAR(30) NOT NULL,
    PRIMARY KEY ("key")
);
CREATE TABLE skills (
    id VARCHAR(50) NOT NULL,
    name VARCHAR(100) NOT NULL,
    domain VARCHAR(50) NOT NULL,
    difficulty FLOAT NOT NULL,
    PRIMARY KEY (id),
    CHECK (difficulty BETWEEN 0 AND 1),
    UNIQUE (name)
);
CREATE TABLE users (
    id INTEGER NOT NULL,
    email VARCHAR(254) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(10) NOT NULL,
    consented_at DATETIME NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (role IN ('student', 'admin')),
    UNIQUE (email)
);
CREATE TABLE account_codes (
    user_id INTEGER NOT NULL,
    purpose VARCHAR(10) NOT NULL,
    code_hash VARCHAR(64) NOT NULL,
    expires_at DATETIME NOT NULL,
    tries INTEGER NOT NULL,
    PRIMARY KEY (user_id, purpose),
    CHECK (purpose IN ('confirm', 'reset')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE availability (
    user_id INTEGER NOT NULL,
    day INTEGER NOT NULL,
    hour INTEGER NOT NULL,
    PRIMARY KEY (user_id, day, hour),
    CHECK (day BETWEEN 0 AND 6),
    CHECK (hour BETWEEN 0 AND 23),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE blocks (
    blocker_id INTEGER NOT NULL,
    blocked_id INTEGER NOT NULL,
    PRIMARY KEY (blocker_id, blocked_id),
    FOREIGN KEY(blocker_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(blocked_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE discount_offers (
    user_id INTEGER NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE email_codes (
    user_id INTEGER NOT NULL,
    email VARCHAR(254) NOT NULL,
    code_hash VARCHAR(64) NOT NULL,
    expires_at DATETIME NOT NULL,
    tries INTEGER NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE exchange_cycle_members (
    cycle_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    teaches_user_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    accepted BOOLEAN NOT NULL,
    PRIMARY KEY (cycle_id, user_id),
    FOREIGN KEY(cycle_id) REFERENCES exchange_cycles (id) ON DELETE CASCADE,
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(teaches_user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);
CREATE TABLE group_sessions (
    id INTEGER NOT NULL,
    teacher_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    starts_at DATETIME NOT NULL,
    hours FLOAT NOT NULL,
    mode VARCHAR(10) NOT NULL,
    location VARCHAR(200) NOT NULL,
    seats INTEGER NOT NULL,
    level INTEGER NOT NULL,
    per_hour INTEGER NOT NULL,
    status VARCHAR(10) NOT NULL,
    PRIMARY KEY (id),
    CHECK (status IN ('open', 'running', 'cancelled')),
    FOREIGN KEY(teacher_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);
CREATE TABLE id_requests (
    user_id INTEGER NOT NULL,
    id_number VARCHAR(50) NOT NULL,
    at DATETIME NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE learning_goals (
    user_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    target_level INTEGER NOT NULL,
    PRIMARY KEY (user_id, skill_id),
    CHECK (target_level BETWEEN 3 AND 5),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);
CREATE TABLE mastery (
    user_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    p_known FLOAT NOT NULL,
    updated_at DATETIME NOT NULL,
    PRIMARY KEY (user_id, skill_id),
    CHECK (p_known BETWEEN 0 AND 1),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);
CREATE TABLE match_requests (
    id INTEGER NOT NULL,
    learner_id INTEGER NOT NULL,
    teacher_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    status VARCHAR(10) NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (status IN ('pending', 'accepted', 'declined', 'cancelled')),
    CHECK (learner_id <> teacher_id),
    FOREIGN KEY(learner_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(teacher_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);
CREATE TABLE notifications (
    id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    kind VARCHAR(30) NOT NULL,
    payload JSON NOT NULL,
    read BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE payouts (
    id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    credits INTEGER NOT NULL,
    rupees INTEGER NOT NULL,
    status VARCHAR(10) NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (status IN ('pending', 'paid', 'rejected')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE price_changes (
    id INTEGER NOT NULL,
    at DATETIME NOT NULL,
    admin_id INTEGER,
    settings JSON NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(admin_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE TABLE question_bank (
    id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    difficulty VARCHAR(10) NOT NULL,
    prompt TEXT NOT NULL,
    options JSON NOT NULL,
    answer_index INTEGER NOT NULL,
    explanation TEXT NOT NULL,
    status VARCHAR(10) NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (difficulty IN ('easy', 'medium', 'hard')),
    CHECK (status IN ('pending', 'approved', 'rejected')),
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);
CREATE TABLE shared_streaks (
    user_id INTEGER NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE skill_prerequisites (
    skill_id VARCHAR(50) NOT NULL,
    prereq_id VARCHAR(50) NOT NULL,
    PRIMARY KEY (skill_id, prereq_id),
    CHECK (skill_id <> prereq_id),
    FOREIGN KEY(skill_id) REFERENCES skills (id) ON DELETE CASCADE,
    FOREIGN KEY(prereq_id) REFERENCES skills (id) ON DELETE CASCADE
);
CREATE TABLE skills_offered (
    user_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    reported_level INTEGER NOT NULL,
    PRIMARY KEY (user_id, skill_id),
    CHECK (reported_level BETWEEN 1 AND 5),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);
CREATE TABLE student_profiles (
    user_id INTEGER NOT NULL,
    name VARCHAR(100) NOT NULL,
    education_level VARCHAR(100) NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE study_plans (
    id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    goal_skill_id VARCHAR(50) NOT NULL,
    hours_per_week FLOAT NOT NULL,
    target_date DATE NOT NULL,
    "plan" JSON NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(goal_skill_id) REFERENCES skills (id)
);
CREATE TABLE suspensions (
    user_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    admin_id INTEGER,
    at DATETIME NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(admin_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE TABLE teacher_levels (
    user_id INTEGER NOT NULL,
    level INTEGER NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE teachers (
    user_id INTEGER NOT NULL,
    qualification VARCHAR(100) NOT NULL,
    institution VARCHAR(100) NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE topic_decisions (
    learner_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    blocked BOOLEAN NOT NULL,
    at DATETIME NOT NULL,
    PRIMARY KEY (learner_id, skill_id),
    FOREIGN KEY(learner_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);
CREATE TABLE unconfirmed_emails (
    user_id INTEGER NOT NULL,
    PRIMARY KEY (user_id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE user_languages (
    user_id INTEGER NOT NULL,
    language VARCHAR(20) NOT NULL,
    preferred BOOLEAN NOT NULL,
    PRIMARY KEY (user_id, language),
    CHECK (language IN ('hindi', 'english', 'tamil')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE verifications (
    user_id INTEGER NOT NULL,
    method VARCHAR(10) NOT NULL,
    proof VARCHAR(254) NOT NULL,
    at DATETIME NOT NULL,
    PRIMARY KEY (user_id),
    CHECK (method IN ('email', 'id_card')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    UNIQUE (proof)
);
CREATE TABLE question_subtopics (
    question_id INTEGER NOT NULL,
    subtopic VARCHAR(30) NOT NULL,
    PRIMARY KEY (question_id),
    FOREIGN KEY(question_id) REFERENCES question_bank (id) ON DELETE CASCADE
);
CREATE TABLE sessions (
    id INTEGER NOT NULL,
    match_request_id INTEGER,
    cycle_id INTEGER,
    learner_id INTEGER NOT NULL,
    teacher_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    starts_at DATETIME NOT NULL,
    hours FLOAT NOT NULL,
    mode VARCHAR(10) NOT NULL,
    location VARCHAR(200) NOT NULL,
    status VARCHAR(20) NOT NULL,
    learner_confirmed BOOLEAN NOT NULL,
    teacher_confirmed BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    CHECK (mode IN ('online', 'in_person')),
    CHECK (status IN ('scheduled', 'completed', 'no_show_learner', 'no_show_teacher', 'no_show_both', 'cancelled')),
    CHECK (hours > 0),
    CHECK (learner_id <> teacher_id),
    FOREIGN KEY(match_request_id) REFERENCES match_requests (id),
    FOREIGN KEY(cycle_id) REFERENCES exchange_cycles (id),
    FOREIGN KEY(learner_id) REFERENCES users (id),
    FOREIGN KEY(teacher_id) REFERENCES users (id),
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);
CREATE TABLE credit_ledger (
    id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    amount FLOAT NOT NULL,
    reason VARCHAR(10) NOT NULL,
    session_id INTEGER,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (reason IN ('starter', 'learn', 'teach', 'no_show', 'refund', 'purchase', 'redeem', 'bonus')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(session_id) REFERENCES sessions (id)
);
CREATE TABLE group_seats (
    session_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    PRIMARY KEY (session_id),
    FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE,
    FOREIGN KEY(group_id) REFERENCES group_sessions (id) ON DELETE CASCADE
);
CREATE TABLE quiz_attempts (
    id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    question_id INTEGER NOT NULL,
    session_id INTEGER,
    kind VARCHAR(10) NOT NULL,
    correct BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (kind IN ('placement', 'pre', 'post', 'practice')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skills (id),
    FOREIGN KEY(question_id) REFERENCES question_bank (id),
    FOREIGN KEY(session_id) REFERENCES sessions (id)
);
CREATE TABLE quizzes (
    id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    session_id INTEGER,
    kind VARCHAR(10) NOT NULL,
    question_ids JSON NOT NULL,
    created_at DATETIME NOT NULL,
    submitted_at DATETIME,
    PRIMARY KEY (id),
    CHECK (kind IN ('placement', 'pre', 'post', 'practice')),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(skill_id) REFERENCES skills (id),
    FOREIGN KEY(session_id) REFERENCES sessions (id)
);
CREATE TABLE reviews (
    session_id INTEGER NOT NULL,
    rating INTEGER NOT NULL,
    comment TEXT NOT NULL,
    PRIMARY KEY (session_id),
    CHECK (rating BETWEEN 1 AND 5),
    FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE
);
CREATE TABLE session_answers (
    session_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    outcome VARCHAR(20) NOT NULL,
    PRIMARY KEY (session_id, user_id),
    FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE,
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE session_exams (
    session_id INTEGER NOT NULL,
    PRIMARY KEY (session_id),
    FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE
);
CREATE TABLE session_mastery (
    session_id INTEGER NOT NULL,
    "before" FLOAT NOT NULL,
    "after" FLOAT,
    PRIMARY KEY (session_id),
    FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE
);
CREATE TABLE session_prices (
    session_id INTEGER NOT NULL,
    level INTEGER NOT NULL,
    per_hour INTEGER NOT NULL,
    total INTEGER NOT NULL,
    discount INTEGER NOT NULL,
    PRIMARY KEY (session_id),
    FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE
);
CREATE TABLE tickets (
    id INTEGER NOT NULL,
    reporter_id INTEGER NOT NULL,
    reported_id INTEGER,
    session_id INTEGER,
    category VARCHAR(20) NOT NULL,
    priority VARCHAR(10) NOT NULL,
    reason TEXT NOT NULL,
    status VARCHAR(10) NOT NULL,
    reply TEXT,
    block_advised BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CHECK (status IN ('open', 'resolved')),
    CHECK (priority IN ('urgent', 'high', 'medium', 'low')),
    FOREIGN KEY(reporter_id) REFERENCES users (id),
    FOREIGN KEY(reported_id) REFERENCES users (id),
    FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE SET NULL
);
CREATE TABLE quiz_strikes (
    quiz_id INTEGER NOT NULL,
    strikes INTEGER NOT NULL,
    away BOOLEAN NOT NULL,
    PRIMARY KEY (quiz_id),
    FOREIGN KEY(quiz_id) REFERENCES quizzes (id) ON DELETE CASCADE
);
CREATE TABLE teaching_quizzes (
    quiz_id INTEGER NOT NULL,
    passed BOOLEAN,
    PRIMARY KEY (quiz_id),
    FOREIGN KEY(quiz_id) REFERENCES quizzes (id) ON DELETE CASCADE
);
CREATE TABLE unified_quizzes (
    quiz_id INTEGER NOT NULL,
    subtopics JSON NOT NULL,
    PRIMARY KEY (quiz_id),
    FOREIGN KEY(quiz_id) REFERENCES quizzes (id) ON DELETE CASCADE
);
