-- Runs on a new volume, and again from start.sh on a volume created before the alert service existed.
\getenv a ALERT_PASSWORD
SELECT 'CREATE ROLE alert_app LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'alert_app') \gexec
ALTER ROLE alert_app PASSWORD :'a';
CREATE SCHEMA IF NOT EXISTS alerts AUTHORIZATION alert_app;
GRANT CREATE ON DATABASE urbanflow TO alert_app;
