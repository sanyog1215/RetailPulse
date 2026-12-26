-- ============================================================================
-- RetailPulse — PostgreSQL 17 Provisioning Reference Script
-- ============================================================================
-- IMPORTANT:
-- 1. Never store real administrator or application passwords in this file.
-- 2. Part A contains cluster-level statements (CREATE DATABASE), which
--    PostgreSQL forbids inside a transaction block (BEGIN ... COMMIT).
--    Execute Part A in autocommit mode (or via scripts/provision_postgres.py).
-- 3. Part B must run while connected to the `retailpulse` database.
--
-- Privilege Boundaries for `retailpulse_user`:
--   - Cluster level : LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE,
--                     NOREPLICATION, NOBYPASSRLS
--   - Database level: Owns database `retailpulse` ONLY (no access to `postgres`
--                     or other databases unless separately granted).
--   - Schema level  : Owns schemas `raw`, `core`, and `analytics` inside
--                     `retailpulse`; PUBLIC access is revoked on database
--                     `retailpulse` and schema `public`.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- PART A: Run connected to `postgres` with AUTOCOMMIT enabled (no BEGIN/COMMIT)
-- ----------------------------------------------------------------------------
-- Replace <SET_STRONG_LOCAL_PASSWORD> locally; never commit real passwords.
CREATE ROLE retailpulse_user WITH
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOINHERIT
    NOREPLICATION
    NOBYPASSRLS
    PASSWORD '<SET_STRONG_LOCAL_PASSWORD>';

-- Must execute outside a transaction block:
CREATE DATABASE retailpulse
    WITH OWNER = retailpulse_user
    ENCODING = 'UTF8'
    TEMPLATE = template0;

-- ----------------------------------------------------------------------------
-- PART B: Reconnect to database `retailpulse` (transactional DDL)
-- ----------------------------------------------------------------------------
BEGIN;

REVOKE ALL ON DATABASE retailpulse FROM PUBLIC;
GRANT CONNECT, TEMP ON DATABASE retailpulse TO retailpulse_user;

-- Harden default public schema
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- Create architectural schemas owned by retailpulse_user
CREATE SCHEMA IF NOT EXISTS raw AUTHORIZATION retailpulse_user;
CREATE SCHEMA IF NOT EXISTS core AUTHORIZATION retailpulse_user;
CREATE SCHEMA IF NOT EXISTS analytics AUTHORIZATION retailpulse_user;

-- Restrict search_path for predictable object resolution
ALTER ROLE retailpulse_user IN DATABASE retailpulse
    SET search_path TO analytics, core, raw, public;

COMMIT;
