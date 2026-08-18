# Test Credentials

## Admin (Dashboard Login)
- URL: /login
- Email: parry@cardr.com
- Password: demo123
- Role: admin

## Auth Endpoints
- POST /api/auth/login  (body: {email, password}) -> returns {access_token, user}
- GET  /api/auth/me     (Bearer token)

## Notes
- Auth is JWT Bearer token stored in localStorage (key: cardr_token).
- Dashboard data is READ-ONLY from MySQL RDS (prod_obdiq_db).
- Protected dashboard endpoints require Authorization: Bearer <token>.
