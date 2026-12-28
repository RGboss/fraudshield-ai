# FraudShield AI

FraudShield AI is a privacy-preserving, offline-first Android app with a FastAPI backend for statement parsing, transaction reconciliation, and anomaly detection. Sensitive notification and statement data is redacted on-device before it ever leaves the phone, and cloud sync is disabled by default.

## Architecture

```
+-------------------------------- Android (offline-first) --------------------------------+
|                                                                                          |
|  NotificationListenerService -> PrivacyRedactionEngine -> TransactionExtractor           |
|                                            |                                             |
|                                       (fail-closed)                                      |
|                                            v                                             |
|   Message Notifications              Encrypted Room DB <-> AnomalyDetector                |
|                                            |                                             |
|                                      Compose UI                                          |
|                  (Sync Now / CSV-PDF upload / Delete Cloud Data)                         |
|                                            |                                             |
|                                    Retrofit / OkHttp                                     |
+--------------------------------------------|---------------------------------------------+
                                             |
                        local dev: http://127.0.0.1:8005 (loopback only)
                        cloud:     HTTPS Cloud Run
                                             |
                                             v
+-------------------------------- FastAPI backend ----------------------------------------+
|  Auth middleware (dev | Firebase ID token)                                               |
|  POST /statements/upload -> parse + redact CSV/PDF -> store                              |
|  POST /sync/transactions -> reject unredacted OTP/PIN/CVV -> idempotent upsert           |
|  POST /reconcile, /reconcile/confirm -> match statement <-> ledger                       |
|  GET  /transactions, /analytics/summary -> reporting & insights                          |
|  POST /transactions/{id}/explain -> deterministic/Gemini explanation                     |
|  DELETE /user/data -> per-user deletion                                                  |
|                                                                                          |
|  Storage: SQLite (local) | Firestore (Cloud Run)                                         |
|  Deployment: Docker image -> Cloud Build -> Cloud Run (us-central1, port 8080)           |
+------------------------------------------------------------------------------------------+
```

- **Android offline-first:** Transaction capture, redaction, Room persistence, and anomaly detection all work with no network. Sync and statement upload are explicit user actions.
- **Cloud Run:** The backend is containerized (`backend/Dockerfile`) and deployed via `backend/cloudbuild.yaml` to Cloud Run with `AUTH_MODE=firebase` and `STORAGE_BACKEND=firestore`.
- **Local development:** Android points at `127.0.0.1:8005`; cleartext traffic is restricted to loopback by `network_security_config.xml`.

## Repository layout

- `backend/` - FastAPI service, parsing, privacy redaction, reconciliation, storage, tests
- `android-app/` - Kotlin/Compose Android app, Room DB, redaction/anomaly domain logic
- `.github/workflows/ci.yml` - CI running backend pytest

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness/version check (public) |
| POST | `/statements/upload` | Upload CSV/PDF statement, parse and redact transactions |
| POST | `/sync/transactions` | Sync on-device transactions with idempotency and secret rejection |
| POST | `/reconcile` | Reconcile ledger vs statement transactions |
| POST | `/reconcile/confirm` | Confirm or reject a reconciliation match |
| GET | `/transactions` | List transactions with optional `source`/`status` filters |
| POST | `/transactions/{transaction_id}/explain` | Explain a transaction |
| GET | `/analytics/summary` | Spend analytics summary |
| DELETE | `/user/data` | Delete all data for a user |
| GET | `/` , `/docs`, `/openapi.json` | Service metadata and OpenAPI docs (public) |

All non-public endpoints require `Authorization: Bearer <token>` when `AUTH_MODE=firebase`; dev mode uses `AUTH_MODE=dev`. All data access is scoped to the authenticated `user_id`.

## Security and privacy guarantees

- **Fail-closed redaction:** OTPs, PINs, CVVs, and secrets are redacted on-device and again during parsing; redaction failures block processing.
- **Sync guard:** The backend rejects payloads containing unredacted OTP/PIN/CVV values (`422 sensitive_data_detected`).
- **No secret persistence:** PDF passwords are only held in memory during parsing and are never stored; raw uploads are dropped after parsing.
- **Data minimization:** Notification/statement data stays in a Keystore AES-GCM encrypted Room database on-device.
- **Cloud sync is opt-in:** Disabled by default; explicit consent is stored in DataStore.
- **Transport security:** Cleartext HTTP only permitted for `127.0.0.1`/`localhost`; cloud uses HTTPS.
- **Per-user isolation and deletion:** All stores are keyed by `user_id`, with a dedicated deletion endpoint.
- **Secrets hygiene:** `.env` files and credentials are gitignored; `.env.example` contains placeholders only.

## Configuration

Copy `backend/.env.example` to `backend/.env` and adjust as needed. Local development defaults to SQLite and dev auth; Cloud Run uses Firebase auth and Firestore.

## Testing

```bash
cd backend && .venv/bin/pytest -q
```

Latest backend result: **87 passed** (1 deprecation warning), run on 2026-12-28.

Android unit tests (optional):

```bash
cd android-app && ./gradlew testDebugUnitTest
```

CI: `.github/workflows/ci.yml` installs `backend/requirements.txt` and runs pytest on push/PR.

## Running locally

```bash
# Backend
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8005

# Android debug build (example environment)
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-arm64
export ANDROID_HOME=/root/android-sdk
cd android-app && /opt/gradle/gradle-8.11.1/bin/gradle assembleDebug --no-daemon \
  -Pandroid.aapt2FromMavenOverride=/usr/bin/aapt2
```

## License

MIT - see [LICENSE](LICENSE).
