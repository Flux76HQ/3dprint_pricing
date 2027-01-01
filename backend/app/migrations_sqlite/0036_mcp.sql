-- The MCP server and its OAuth 2.1 authorization server (`mcp_oauth.py`, `mcp_http.py`). Everything secret is kept as a SHA-256 only. None of it is in a
-- backup (they are credentials), a factory reset empties it with every other table, and removing a person takes their codes, tokens and upload links.
CREATE TABLE oauth_clients (
    client_id     TEXT PRIMARY KEY,
    client_name   TEXT NOT NULL,
    redirect_uris JSON TEXT NOT NULL,
    auth_method   TEXT NOT NULL DEFAULT 'none' CHECK (auth_method IN ('none', 'client_secret_post', 'client_secret_basic')),
    secret_hash   TEXT NOT NULL DEFAULT '',
    manual        BOOLEAN NOT NULL DEFAULT 0,      -- made by an administrator (Copilot Studio's manual setup), never cleaned up by itself
    consent_at    TIMESTAMP TEXT,
    created_at    TIMESTAMP TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now'))
);
CREATE TABLE oauth_codes (
    code_hash      TEXT PRIMARY KEY,
    user_id        UUID TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    client_id      TEXT NOT NULL REFERENCES oauth_clients (client_id) ON DELETE CASCADE,
    redirect_uri   TEXT NOT NULL,
    code_challenge TEXT NOT NULL,
    resource       TEXT NOT NULL,
    epoch          INTEGER NOT NULL,
    family         TEXT NOT NULL,                  -- the grant the code becomes; a code used twice revokes it
    used           BOOLEAN NOT NULL DEFAULT 0,
    expires_at     TIMESTAMP TEXT NOT NULL
);
CREATE INDEX oauth_codes_client ON oauth_codes (client_id);
CREATE INDEX oauth_codes_user ON oauth_codes (user_id);
CREATE TABLE oauth_tokens (
    access_hash     TEXT PRIMARY KEY,
    refresh_hash    TEXT NOT NULL UNIQUE,
    family          TEXT NOT NULL,
    user_id         UUID TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    client_id       TEXT NOT NULL REFERENCES oauth_clients (client_id) ON DELETE CASCADE,
    resource        TEXT NOT NULL,
    epoch           INTEGER NOT NULL,
    access_expires  TIMESTAMP TEXT NOT NULL,
    refresh_expires TIMESTAMP TEXT NOT NULL,
    rotated         BOOLEAN NOT NULL DEFAULT 0,
    revoked         BOOLEAN NOT NULL DEFAULT 0,
    created_at      TIMESTAMP TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f', 'now')),
    last_used_at    TIMESTAMP TEXT
);
CREATE INDEX oauth_tokens_user ON oauth_tokens (user_id);
CREATE INDEX oauth_tokens_client ON oauth_tokens (client_id);
CREATE INDEX oauth_tokens_family ON oauth_tokens (family);
-- A one-time link through which a file reaches the app when the assistant cannot send its bytes itself.
CREATE TABLE mcp_uploads (
    token_hash TEXT PRIMARY KEY,
    id         TEXT NOT NULL UNIQUE,
    user_id    UUID TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    epoch      INTEGER NOT NULL,
    purpose    TEXT NOT NULL CHECK (purpose IN ('model', 'photo')),
    project_id UUID TEXT REFERENCES projects (id) ON DELETE CASCADE,
    result     JSON TEXT,                          -- what arrived; NULL while the link has not been used
    used       BOOLEAN NOT NULL DEFAULT 0,
    expires_at TIMESTAMP TEXT NOT NULL
);
CREATE INDEX mcp_uploads_user ON mcp_uploads (user_id);
