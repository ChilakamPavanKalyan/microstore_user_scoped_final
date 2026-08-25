# MicroStore RDS startup fix

## Root cause fixed

`user-service` was doing RDS schema inspection and bcrypt hashing for every
existing legacy user inside the FastAPI startup event. Uvicorn therefore stayed
at:

    Waiting for application startup.

and Docker marked the service unhealthy. The browser then saw an empty response
from `localhost:8001`.

## New behavior

- Uvicorn starts without waiting for RDS schema migration.
- `/health` checks RDS directly.
- User table/schema initialization happens only when an API request needs the DB.
- Existing legacy `password` values are migrated one user at a time during login.
- New registrations use `password_hash`.
- No bulk bcrypt migration occurs during container startup.

## Rebuild

```powershell
docker compose down --remove-orphans
docker compose build --no-cache user-service
docker compose up -d
```

Check:

```powershell
docker compose ps
docker compose logs --tail=100 user-service
```

Then open:

```text
http://localhost:8001/health
```

Expected:

```json
{
  "status": "healthy",
  "database": "connected"
}
```

Then open the frontend at:

```text
http://localhost:3000
```
