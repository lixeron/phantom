package storage

import (
	"database/sql"
	"fmt"
	"log"

	_ "modernc.org/sqlite"
)

// DB wraps the SQLite database connection
type DB struct {
	conn *sql.DB
	path string
}

// NewDB opens (or creates) a SQLite database at the given path
func NewDB(dbPath string) (*DB, error) {
	conn, err := sql.Open("sqlite", dbPath+"?_journal_mode=WAL")
	if err != nil {
		return nil, fmt.Errorf("failed to open database: %w", err)
	}

	db := &DB{
		conn: conn,
		path: dbPath,
	}

	if err := db.migrate(); err != nil {
		conn.Close()
		return nil, fmt.Errorf("failed to run migrations: %w", err)
	}

	log.Printf("[DB] Opened database at %s", dbPath)
	return db, nil
}

// Close closes the database connection
func (db *DB) Close() error {
	return db.conn.Close()
}

// migrate creates tables if they don't exist
func (db *DB) migrate() error {
	migrations := []string{
		`CREATE TABLE IF NOT EXISTS profiles (
			id INTEGER PRIMARY KEY AUTOINCREMENT,
			name TEXT UNIQUE NOT NULL,
			voice_guide TEXT NOT NULL DEFAULT '',
			raw_data TEXT NOT NULL DEFAULT '{}',
			created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
			updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
		)`,
		`CREATE TABLE IF NOT EXISTS sessions (
			id INTEGER PRIMARY KEY AUTOINCREMENT,
			profile_name TEXT NOT NULL,
			started_at DATETIME DEFAULT CURRENT_TIMESTAMP,
			ended_at DATETIME,
			transcript TEXT NOT NULL DEFAULT '',
			suggestions_count INTEGER DEFAULT 0,
			metadata TEXT NOT NULL DEFAULT '{}'
		)`,
		`CREATE TABLE IF NOT EXISTS session_logs (
			id INTEGER PRIMARY KEY AUTOINCREMENT,
			session_id INTEGER NOT NULL,
			timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
			event_type TEXT NOT NULL,
			data TEXT NOT NULL DEFAULT '{}',
			FOREIGN KEY (session_id) REFERENCES sessions(id)
		)`,
		// Insert a default profile if none exists
		`INSERT OR IGNORE INTO profiles (name, voice_guide, raw_data)
		 VALUES ('default', 'Respond naturally. No specific personality profile has been trained yet.', '{}')`,
	}

	for _, m := range migrations {
		if _, err := db.conn.Exec(m); err != nil {
			return fmt.Errorf("migration failed: %w\nSQL: %s", err, m)
		}
	}

	return nil
}

// --- Profile operations ---

// GetProfile retrieves a personality profile by name
func (db *DB) GetProfile(name string) (id int64, voiceGuide string, rawData string, err error) {
	err = db.conn.QueryRow(
		"SELECT id, voice_guide, raw_data FROM profiles WHERE name = ?", name,
	).Scan(&id, &voiceGuide, &rawData)
	return
}

// ListProfiles returns all profile names
func (db *DB) ListProfiles() ([]string, error) {
	rows, err := db.conn.Query("SELECT name FROM profiles ORDER BY name")
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var names []string
	for rows.Next() {
		var name string
		if err := rows.Scan(&name); err != nil {
			return nil, err
		}
		names = append(names, name)
	}
	return names, nil
}

// SaveProfile creates or updates a personality profile
func (db *DB) SaveProfile(name, voiceGuide, rawData string) error {
	_, err := db.conn.Exec(`
		INSERT INTO profiles (name, voice_guide, raw_data)
		VALUES (?, ?, ?)
		ON CONFLICT(name) DO UPDATE SET
			voice_guide = excluded.voice_guide,
			raw_data = excluded.raw_data,
			updated_at = CURRENT_TIMESTAMP
	`, name, voiceGuide, rawData)
	return err
}

// --- Session operations ---

// CreateSession starts a new session record
func (db *DB) CreateSession(profileName string) (int64, error) {
	result, err := db.conn.Exec(
		"INSERT INTO sessions (profile_name) VALUES (?)", profileName,
	)
	if err != nil {
		return 0, err
	}
	return result.LastInsertId()
}

// EndSession marks a session as complete
func (db *DB) EndSession(sessionID int64) error {
	_, err := db.conn.Exec(
		"UPDATE sessions SET ended_at = CURRENT_TIMESTAMP WHERE id = ?", sessionID,
	)
	return err
}

// LogEvent records an event within a session
func (db *DB) LogEvent(sessionID int64, eventType string, data string) error {
	_, err := db.conn.Exec(
		"INSERT INTO session_logs (session_id, event_type, data) VALUES (?, ?, ?)",
		sessionID, eventType, data,
	)
	return err
}
