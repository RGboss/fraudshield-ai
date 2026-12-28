# Privacy

INTERNET permission is used only for 127.0.0.1:8005 (cleartext restricted to localhost/loopback via network security config). Cloud sync is disabled by default and requires explicit opt-in stored in DataStore. Redaction is fail-closed. The backend rejects unredacted OTPs/PINs/CVVs on sync and scopes all data and deletion by user_id.
