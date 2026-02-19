# Database Configuration Guide

This project uses **PostgreSQL** (production-ready) for all environments. SQLite is no longer supported.

## Database Drivers

The application uses async database drivers:
- **PostgreSQL**: `asyncpg` (async PostgreSQL driver)

## Configuration

Database configuration is managed through environment variables in the `.env` file:

### PostgreSQL (Required)

```env
# For application runtime (uses connection pooling)
POSTGRES_URI=postgresql+asyncpg://user:password@host:port/database

# For Alembic migrations (direct connection, no pooling)
DIRECT_URL=postgresql://user:password@host:port/database
```

**Note**: 
- `POSTGRES_URI` has highest precedence when present
- `DATABASE_URL` remains supported as a fallback for the async URI
- `DIRECT_URL` uses `postgresql://` (sync) for Alembic migrations

## Database Migrations with Alembic

Alembic is used for database schema migrations and version control.

### Common Commands

#### Create a new migration
```bash
cd backend
python -m alembic revision --autogenerate -m "Description of changes"
```

#### Apply migrations (upgrade to latest)
```bash
cd backend
python -m alembic upgrade head
```

#### Rollback one migration
```bash
cd backend
python -m alembic downgrade -1
```

#### View migration history
```bash
cd backend
python -m alembic history
```

#### View current migration version
```bash
cd backend
python -m alembic current
```

## Database Tables

The application creates the following tables:

- **channels**: Telegram channels being monitored
- **accounts**: Broker accounts (cTrader, MT4, MT5)
- **routing_rules**: Channel to Account mapping
- **signals**: Raw and parsed signal messages
- **trades**: Trade execution records
- **system_config**: Runtime configuration key-value store
- **alembic_version**: Migration version tracking (created by Alembic)

## Initial Setup

1. Install dependencies:
   ```bash
   cd backend
   pip install -r requirements.txt
   ```

2. Configure your database in `.env`

3. Run migrations to create tables:
   ```bash
   python -m alembic upgrade head
   ```

### For existing databases:

If you already have tables created manually, you can stamp the current migration:
```bash
cd backend
python -m alembic stamp head
```

## DB Setup Quick-Check

Run these commands from the project root to confirm DB wiring is correct.

### 1) Verify resolved backend + URLs

```bash
python - <<'PY'
from backend.core.config import settings
print("backend:", settings.database_backend)
print("runtime:", settings.resolved_database_url)
print("migrations:", settings.resolved_direct_url)
PY
```

Expected:
- `backend` should be `postgresql`.

### 2) Verify DB connectivity and core table counts

```bash
python - <<'PY'
import asyncio
from sqlalchemy import text
from backend.models.session import engine

async def main():
   async with engine.connect() as conn:
      for table in ["channels", "accounts", "signals", "trades"]:
         result = await conn.execute(text(f"SELECT COUNT(*) FROM {table}"))
         print(f"{table}:", result.scalar())

asyncio.run(main())
PY
```

### 3) Verify Alembic sees current revision

```bash
cd backend
python -m alembic current
```

## Supabase PostgreSQL Notes

When using Supabase:

- **Pooled Connection** (port 6543): Use for `POSTGRES_URI` - the application automatically disables prepared statement caching for PgBouncer compatibility
- **Direct Connection** (port 5432): Use for `DIRECT_URL` for migrations

Example:
```env
POSTGRES_URI=postgresql+asyncpg://postgres.xxx:password@region.pooler.supabase.com:6543/postgres
DIRECT_URL=postgresql://postgres.xxx:password@region.pooler.supabase.com:5432/postgres
```

**Important**: The application automatically sets `statement_cache_size=0` for PostgreSQL connections to ensure compatibility with PgBouncer's transaction pooling mode used by Supabase.

## Troubleshooting

### "No module named 'asyncpg'" error
Install the PostgreSQL driver:
```bash
pip install asyncpg psycopg2-binary
```

### "MissingGreenlet" error during migrations
This means Alembic is trying to use an async driver. The `env.py` file automatically converts async URLs to sync for migrations.

### Tables not created
Make sure to run migrations:
```bash
cd backend
python -m alembic upgrade head
```
