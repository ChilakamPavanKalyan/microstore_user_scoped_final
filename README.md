# MicroStore - RDS Fixed

This version fixes the service/database mapping and startup sequence.

## Database ownership

- user-service -> `users`
- product-service -> `products`
- order-service -> `orders`
- payment-service -> `payments`

All services use the same RDS PostgreSQL instance but only create the table
they own. Order/payment services can read the related tables required by
their existing application logic.

## RDS SSL

All services use:

- `sslmode=verify-full`
- `/app/certs/global-bundle.pem`
- `DATABASE_URL` from `.env`

The CA bundle is mounted read-only by docker-compose.

## Start

```powershell
docker compose down --remove-orphans
docker compose build --no-cache
docker compose up -d
```

Check:

```powershell
docker compose ps
docker compose logs --tail=100 user-service
```

Health endpoints:

```text
http://localhost:8001/health
http://localhost:8002/health
http://localhost:8003/health
http://localhost:8004/health
```

The user-service database schema initialization is now performed during
FastAPI startup, not during Python module import.


## User registration/login fix

`user-service` pins `bcrypt==4.0.1` for compatibility with Passlib 1.7.4.
Registration and login now log the actual server-side exception and return a
safe error type. Legacy `users.password` data is migrated per user at login.
testing the beta version