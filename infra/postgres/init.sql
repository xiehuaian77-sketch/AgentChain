-- AgentChain PostgreSQL initialization script
-- Runs automatically on first container startup via /docker-entrypoint-initdb.d/

CREATE EXTENSION IF NOT EXISTS pgcrypto;
