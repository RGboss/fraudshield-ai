# Architecture

NotificationListenerService -> PrivacyRedactionEngine -> TransactionExtractor -> Room -> AnomalyDetector -> Compose UI (Sync Now / CSV-PDF upload / Delete Cloud Data) -> Retrofit/OkHttp -> local FastAPI 127.0.0.1:8005.
