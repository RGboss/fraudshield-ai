from __future__ import annotations

from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ValidationError

from . import __version__
from .auth import (
    SESSION_COOKIE_NAME,
    AuthenticationError,
    AuthService,
    authenticate_request,
)
from .config import Settings, settings
from .parsing.models import (
    FileTooLargeError,
    PDFPageLimitError,
    PDFPasswordRequiredError,
    PDFWrongPasswordError,
    StatementParseError,
    UnsupportedFileTypeError,
    XLSXPasswordRequiredError,
    XLSXWrongPasswordError,
)
from .analytics import summarize_analytics
from .anomalies import analyze_transaction, compute_outlier_scores
from .privacy import redact_text
from .schemas import ConfirmRequest, InternalTransactionInput, ReconcileRequest
from .service import (
    ReconciliationError,
    confirm_reconciliation,
    explain_transaction_record,
    parse_statement_upload,
    reconcile_user,
    resolve_options,
)
from .storage import build_store
from .store import InMemoryStore

_PUBLIC_PATHS = {
    "/",
    "/dashboard",
    "/health",
    "/docs",
    "/docs/oauth2-redirect",
    "/openapi.json",
    "/redoc",
    "/auth/register",
    "/auth/login",
    "/auth/logout",
}


class _AuthCredentials(BaseModel):
    email: str
    password: str

_DASHBOARD_HTML = Path(__file__).resolve().parent / "static" / "dashboard.html"


_SYNC_SECRET_KINDS = {"otp", "pin", "cvv"}
_SYNC_IDEMPOTENCY_KEYS = (
    "idempotency_key",
    "idempotencyKey",
    "client_id",
    "client_transaction_id",
    "device_transaction_id",
)


def _find_unredacted_secret(value: object, path: str = "") -> tuple[str, dict[str, int]] | None:
    """Return the first field containing an unredacted OTP/PIN/CVV."""
    if isinstance(value, str):
        counts = redact_text(value).counts
        leaks = {
            kind: count
            for kind, count in counts.items()
            if kind in _SYNC_SECRET_KINDS and count > 0
        }
        if leaks:
            return path or "value", leaks
        return None
    if isinstance(value, dict):
        for key, item in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            normalized_key = "".join(ch for ch in str(key).lower() if ch.isalnum())
            sensitive_key_kinds = {
                "otp": "otp",
                "onetimepassword": "otp",
                "onetimepin": "otp",
                "verificationcode": "otp",
                "pin": "pin",
                "upipin": "pin",
                "atmpin": "pin",
                "debitcardpin": "pin",
                "creditcardpin": "pin",
                "cvv": "cvv",
                "cvv2": "cvv",
                "cvc": "cvv",
                "cvc2": "cvv",
                "cardsecuritycode": "cvv",
            }
            key_kind = sensitive_key_kinds.get(normalized_key)
            if key_kind is not None and item not in (None, ""):
                if not isinstance(item, str) or "[REDACTED" not in item.upper():
                    return child_path, {key_kind: 1}
            leak = _find_unredacted_secret(item, child_path)
            if leak:
                return leak
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            child_path = f"{path}[{index}]" if path else f"[{index}]"
            leak = _find_unredacted_secret(item, child_path)
            if leak:
                return leak
    return None


def create_app(
    app_settings: Settings | None = None,
    store: InMemoryStore | None = None,
    *,
    token_verifier: object | None = None,
    firestore_client: object | None = None,
) -> FastAPI:
    active_settings = app_settings or Settings.from_env()
    active_store = (
        store
        if store is not None
        else build_store(active_settings, firestore_client=firestore_client)
    )

    app = FastAPI(
        title="FraudShield AI Backend",
        version=__version__,
        description="Local privacy-preserving statement parsing and reconciliation API.",
    )
    auth_service = AuthService(active_settings)
    app.state.settings = active_settings
    app.state.store = active_store
    app.state.token_verifier = token_verifier
    app.state.auth_service = auth_service

    def _auth_uid(request: Request) -> str | None:
        return getattr(request.state, "auth_uid", None)

    def _resolve_user_id(form_user_id: str | None, request: Request) -> str:
        authenticated = _auth_uid(request)
        if authenticated:
            return authenticated
        if form_user_id and form_user_id.strip():
            return form_user_id.strip()
        query_user_id = request.query_params.get("user_id")
        if query_user_id and query_user_id.strip():
            return query_user_id.strip()
        return "default"

    def _resolve_body_user_id(requested: str | None, request: Request) -> str:
        authenticated = _auth_uid(request)
        if authenticated:
            return authenticated
        return (requested or "").strip() or "default"

    @app.middleware("http")
    async def _auth_middleware(request: Request, call_next):
        if request.method == "OPTIONS" or request.url.path in _PUBLIC_PATHS:
            return await call_next(request)
        authorization = request.headers.get("authorization")
        session_token = request.cookies.get(SESSION_COOKIE_NAME)
        uid: str | None = None
        email: str | None = None
        try:
            if authorization and active_settings.normalized_auth_mode == "firebase":
                uid = authenticate_request(
                    authorization,
                    active_settings,
                    verifier=getattr(app.state, "token_verifier", token_verifier),
                )
            if uid is None and session_token:
                claims = auth_service.verify_session_token(session_token)
                uid = str(claims["sub"])
                email = claims.get("email")
            if uid is None and active_settings.normalized_auth_mode == "firebase":
                authenticate_request(
                    authorization,
                    active_settings,
                    verifier=getattr(app.state, "token_verifier", token_verifier),
                )
        except AuthenticationError as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content={
                    "detail": {
                        "code": exc.code,
                        "message": exc.message,
                    }
                },
                headers={"WWW-Authenticate": "Bearer"},
            )
        request.state.auth_uid = uid
        request.state.auth_email = email
        return await call_next(request)

    @app.exception_handler(FileTooLargeError)
    async def _file_too_large(_: Request, exc: FileTooLargeError) -> JSONResponse:
        return JSONResponse(
            status_code=413,
            content={"detail": {"code": "file_too_large", "message": str(exc)}},
        )

    @app.exception_handler(UnsupportedFileTypeError)
    async def _unsupported(_: Request, exc: UnsupportedFileTypeError) -> JSONResponse:
        return JSONResponse(
            status_code=415,
            content={"detail": {"code": "unsupported_file_type", "message": str(exc)}},
        )

    @app.exception_handler(PDFPasswordRequiredError)
    async def _pdf_password_required(
        _: Request, exc: PDFPasswordRequiredError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": {"code": "pdf_password_required", "message": str(exc)}},
        )

    @app.exception_handler(PDFWrongPasswordError)
    async def _pdf_wrong_password(
        _: Request, exc: PDFWrongPasswordError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": {"code": "pdf_wrong_password", "message": str(exc)}},
        )

    @app.exception_handler(PDFPageLimitError)
    async def _pdf_page_limit(_: Request, exc: PDFPageLimitError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": {"code": "pdf_page_limit_exceeded", "message": str(exc)}},
        )

    @app.exception_handler(XLSXPasswordRequiredError)
    async def _xlsx_password_required(
        _: Request, exc: XLSXPasswordRequiredError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": {"code": "xlsx_password_required", "message": str(exc)}},
        )

    @app.exception_handler(XLSXWrongPasswordError)
    async def _xlsx_wrong_password(
        _: Request, exc: XLSXWrongPasswordError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": {"code": "xlsx_wrong_password", "message": str(exc)}},
        )

    @app.exception_handler(StatementParseError)
    async def _parse_error(_: Request, exc: StatementParseError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": "statement_parse_error", "message": str(exc)}},
        )

    @app.exception_handler(ReconciliationError)
    async def _recon_error(_: Request, exc: ReconciliationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": {"code": exc.code, "message": exc.message}},
        )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "service": "fraudshield-ai-backend",
            "version": __version__,
        }

    def _set_session_cookie(response: JSONResponse, token: str) -> None:
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=active_settings.session_ttl_seconds,
            httponly=True,
            secure=active_settings.session_cookie_secure,
            samesite="lax",
            path="/",
        )

    @app.post("/auth/register")
    async def auth_register(payload: _AuthCredentials) -> JSONResponse:
        try:
            user = auth_service.register(payload.email, payload.password)
        except AuthenticationError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from exc
        token = auth_service.create_session_token(user)
        response = JSONResponse({**user, "user": user})
        _set_session_cookie(response, token)
        return response

    @app.post("/auth/login")
    async def auth_login(payload: _AuthCredentials) -> JSONResponse:
        try:
            user = auth_service.authenticate(payload.email, payload.password)
        except AuthenticationError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from exc
        token = auth_service.create_session_token(user)
        response = JSONResponse({**user, "user": user})
        _set_session_cookie(response, token)
        return response

    @app.post("/auth/logout")
    async def auth_logout() -> JSONResponse:
        response = JSONResponse({"status": "logged_out"})
        response.delete_cookie(
            key=SESSION_COOKIE_NAME,
            path="/",
            httponly=True,
            secure=active_settings.session_cookie_secure,
            samesite="lax",
        )
        return response

    @app.get("/auth/me")
    async def auth_me(request: Request) -> dict:
        uid = _auth_uid(request)
        if not uid:
            raise HTTPException(
                status_code=401,
                detail={"code": "unauthorized", "message": "not authenticated"},
            )
        user = auth_service.get_user(uid)
        if user is not None:
            return user
        return {
            "id": uid,
            "user_id": uid,
            "email": getattr(request.state, "auth_email", None),
        }

    @app.post("/statements/upload")
    async def upload_statement(
        request: Request,
        file: UploadFile = File(...),
        password: str | None = Form(default=None),
        user_id: str | None = Form(default=None),
    ) -> dict:
        resolved_user = _resolve_user_id(user_id, request)
        # Read with a hard ceiling; UploadFile is closed promptly afterwards.
        chunks: list[bytes] = []
        total = 0
        limit = active_settings.max_upload_bytes
        try:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise FileTooLargeError(
                        f"file exceeds maximum upload size of {limit} bytes"
                    )
                chunks.append(chunk)
        finally:
            try:
                await file.close()
            except Exception:
                pass
        if total == 0:
            raise StatementParseError("uploaded file is empty")
        data = b"".join(chunks)
        del chunks
        try:
            parsed = parse_statement_upload(
                filename=file.filename or "",
                content_type=file.content_type,
                data=data,
                password=password,
                settings=active_settings,
            )
        finally:
            # Drop the in-memory/raw upload reference as soon as parsing ends.
            del data
            password = None

        filename = redact_text(file.filename or "statement").text
        upload_id, records = active_store.add_parsed_statement(
            resolved_user,
            parsed,
            filename=filename,
        )
        privacy_filename_counts = redact_text(file.filename or "").counts
        redaction_counts = dict(parsed.redaction_counts)
        for key, value in privacy_filename_counts.items():
            redaction_counts[key] = max(redaction_counts.get(key, 0), value)
        return {
            "user_id": resolved_user,
            "upload_id": upload_id,
            "filename": filename,
            "file_type": parsed.file_type,
            "page_count": parsed.page_count,
            "transaction_count": len(records),
            "transactions": records,
            "redaction_summary": {
                "counts": redaction_counts,
                "total": sum(redaction_counts.values()),
            },
        }

    @app.post("/sync/transactions")
    async def sync_transactions(
        request: Request, payload: dict = Body(...)
    ) -> dict:
        raw_user_id = payload.get("user_id")
        authenticated_uid = _auth_uid(request)
        if authenticated_uid:
            user_id = authenticated_uid
        else:
            if not isinstance(raw_user_id, str) or not raw_user_id.strip():
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "invalid_user_id",
                        "message": "user_id is required and must be a non-empty string",
                    },
                )
            user_id = raw_user_id.strip()

        raw_transactions = payload.get("transactions")
        if raw_transactions is None:
            raw_transactions = payload.get("items")
        if not isinstance(raw_transactions, list):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "invalid_transactions",
                    "message": "transactions must be a list",
                },
            )

        validated: list[tuple[InternalTransactionInput, object]] = []
        for index, item in enumerate(raw_transactions):
            if not isinstance(item, dict):
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "invalid_transaction",
                        "message": f"transaction[{index}] must be an object",
                    },
                )
            leak = _find_unredacted_secret(item)
            if leak is not None:
                field_path, kinds = leak
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "sensitive_data_detected",
                        "message": (
                            f"transaction[{index}].{field_path} contains unredacted "
                            f"{', '.join(sorted(kinds))}; redact sensitive data before sync"
                        ),
                        "transaction_index": index,
                        "field": field_path,
                        "kinds": sorted(kinds),
                    },
                )
            try:
                model = InternalTransactionInput.model_validate(item)
            except ValidationError as exc:
                first = exc.errors()[0] if exc.errors() else {}
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "invalid_transaction",
                        "message": (
                            f"transaction[{index}]: "
                            f"{first.get('msg', 'invalid transaction')}"
                        ),
                        "transaction_index": index,
                    },
                ) from exc
            idem = next(
                (
                    item[key]
                    for key in _SYNC_IDEMPOTENCY_KEYS
                    if key in item and item[key] not in (None, "")
                ),
                None,
            )
            validated.append((model, idem))

        inserted = 0
        duplicates = 0
        synced: list[dict] = []
        for model, idem in validated:
            data = model.model_dump()
            if idem is not None:
                data["id"] = str(idem)
            record, created = active_store.add_internal_transaction_with_status(
                user_id, data
            )
            if created:
                inserted += 1
            else:
                duplicates += 1
            synced.append(record)

        return {
            "status": "ok",
            "user_id": user_id,
            "received": len(validated),
            "inserted": inserted,
            "duplicates": duplicates,
            "transactions": synced,
        }

    @app.post("/reconcile")
    async def reconcile(request: Request, payload: ReconcileRequest) -> dict:
        user_id = _resolve_body_user_id(payload.user_id, request)
        for txn in payload.internal_transactions:
            active_store.add_internal_transaction(
                user_id, txn.model_dump()
            )
        for txn in payload.statement_transactions:
            active_store.add_statement_input(user_id, txn.model_dump())
        options = resolve_options(
            settings=active_settings,
            date_tolerance_days=payload.date_tolerance_days,
            amount_tolerance_paise=payload.amount_tolerance_paise,
            merchant_threshold=payload.merchant_threshold,
            reversal_window_days=payload.reversal_window_days,
        )
        report = reconcile_user(active_store, user_id, options=options)
        report["transactions"] = active_store.get_transactions(user_id)
        return report

    @app.post("/reconcile/confirm")
    async def confirm(request: Request, payload: ConfirmRequest) -> dict:
        user_id = _resolve_body_user_id(payload.user_id, request)
        options = resolve_options(settings=active_settings)
        return confirm_reconciliation(
            active_store,
            user_id,
            statement_transaction_id=payload.statement_transaction_id,
            ledger_transaction_id=payload.ledger_transaction_id,
            decision=payload.decision,
            options=options,
        )

    @app.get("/transactions")
    async def transactions(
        request: Request,
        user_id: str = Query(default="default"),
        source: str | None = Query(default=None),
        status: str | None = Query(default=None),
    ) -> dict:
        user_id = _resolve_user_id(user_id, request)
        if source is not None and source not in {"statement", "ledger"}:
            raise HTTPException(
                status_code=422, detail="source must be 'statement' or 'ledger'"
            )
        all_items = active_store.get_transactions(user_id)
        items = active_store.get_transactions(user_id, source=source, status=status)
        outlier_map, outlier_method = compute_outlier_scores(all_items)
        for item in items:
            analysis = analyze_transaction(
                item,
                all_items,
                outlier_scores=outlier_map,
                outlier_method=outlier_method,
            )
            item["anomaly_flags"] = analysis["flags"]
            item["anomaly_status"] = analysis["status"]
            item["anomaly_flag_details"] = analysis["details"]
            item["risk_level"] = analysis["risk_level"]
            item["anomaly_score"] = analysis["anomaly_score"]
            item["outlier_score"] = analysis["outlier_score"]
            item["outlier_method"] = analysis["outlier_method"]
        report = active_store.get_report(user_id)
        return {
            "user_id": user_id,
            "count": len(items),
            "transactions": items,
            "report_summary": report.get("summary") if report else None,
        }

    @app.post("/transactions/{transaction_id}/explain")
    async def explain_transaction(
        transaction_id: str,
        request: Request,
        payload: dict | None = Body(default=None),
        user_id: str | None = Query(default=None),
    ) -> dict:
        requested_user = payload.get("user_id") if isinstance(payload, dict) else None
        resolved_user = _resolve_user_id(requested_user or user_id, request)
        transaction = active_store.get_transaction(resolved_user, transaction_id)
        if transaction is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "transaction_not_found",
                    "message": f"transaction not found: {transaction_id}",
                },
            )
        all_transactions = active_store.get_transactions(resolved_user)
        return explain_transaction_record(
            transaction=transaction,
            all_transactions=all_transactions,
            user_id=resolved_user,
        )

    @app.get("/analytics/summary")
    async def analytics_summary(
        request: Request,
        user_id: str = Query(default="default"),
        limit: int = Query(default=5, ge=1, le=50),
    ) -> dict:
        resolved_user = _resolve_user_id(user_id, request)
        transactions = active_store.get_transactions(resolved_user)
        summary = summarize_analytics(transactions, top_limit=limit)
        return {"user_id": resolved_user, **summary}

    @app.delete("/user/data")
    async def delete_user_data(
        request: Request, user_id: str | None = Query(default=None)
    ) -> dict:
        resolved_user = _resolve_user_id(user_id, request)
        deleted = active_store.delete_user_data(resolved_user)
        return {"status": "deleted", "user_id": resolved_user, **deleted}

    @app.get("/dashboard", include_in_schema=False)
    async def dashboard() -> FileResponse:
        if not _DASHBOARD_HTML.is_file():
            raise HTTPException(status_code=404, detail="dashboard not found")
        return FileResponse(_DASHBOARD_HTML, media_type="text/html")

    @app.get("/")
    async def root() -> dict:
        return {
            "service": "fraudshield-ai-backend",
            "version": __version__,
            "docs": "/docs",
            "health": "/health",
            "dashboard": "/dashboard",
        }

    return app


app = create_app()
