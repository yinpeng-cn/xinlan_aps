# SQL script conventions

The application automatically loads only this directory:

```text
backend/sql/{DATABASE_TYPE}/*.sql
```

For the current PostgreSQL configuration, the automatic directory is:

```text
backend/sql/postgres/
```

The scripts in `backend/sql/manual/` are intentionally not loaded at startup.
They contain destructive development operations such as `DROP SCHEMA` or
`TRUNCATE`, so run them manually only against a disposable local database.

Before adding an automatic script, make it idempotent and do not include
commands that erase development or production data.
