from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.auth import hash_password
from app.core.database import Base, SessionLocal, engine
from app.models.models import CompanySettings, Material, MaterialCategory, User, UserRole
from app.services.catalog_seed import seed_etm_catalog
from app.services.works_seed import seed_works_catalog
from app.models import coverage as coverage_models  # noqa: F401 — регистрирует таблицы покрытия
from app.models import region_catalog as region_catalog_models  # noqa: F401 — регистрирует region_import_jobs
from app.models import plan as plan_models  # noqa: F401 — регистрирует project_plans
from app.routers import (
    suppliers,
    auth,
    chats,
    clients,
    coverage,
    maintenance,
    misc,
    onboarding,
    plan,
    projects,
    realtime,
    region_catalog,
    report,
    tasks,
)
from app.version import APP_VERSION
import asyncio
from app.services import coverage_import


def migrate_schema():
    """Добавляет недостающие колонки/enum для уже существующей БД."""
    alters = [
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS include_amortization BOOLEAN DEFAULT FALSE",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS panel_auto BOOLEAN DEFAULT TRUE",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS works_auto BOOLEAN DEFAULT TRUE",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS consumables_auto BOOLEAN DEFAULT FALSE",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS panel_modules INTEGER DEFAULT 18",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS main_breaker_a INTEGER DEFAULT 40",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS breaker_count INTEGER DEFAULT 0",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS rcd_count INTEGER DEFAULT 1",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS relay_count INTEGER DEFAULT 1",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS junction_box_count INTEGER",
        "ALTER TABLE consumers ADD COLUMN IF NOT EXISTS cable_length_m FLOAT DEFAULT 0",
        "ALTER TABLE consumers ADD COLUMN IF NOT EXISTS material_id INTEGER",
        "ALTER TABLE rooms ADD COLUMN IF NOT EXISTS plan_id VARCHAR(40)",
        "ALTER TABLE consumers ADD COLUMN IF NOT EXISTS plan_id VARCHAR(40)",
        "ALTER TABLE consumers ADD COLUMN IF NOT EXISTS cable_length_auto BOOLEAN DEFAULT TRUE",
        "ALTER TABLE consumers ADD COLUMN IF NOT EXISTS junction_box VARCHAR(20)",
        "ALTER TABLE consumers ADD COLUMN IF NOT EXISTS plan_line VARCHAR(80)",
        "ALTER TABLE cable_lines ADD COLUMN IF NOT EXISTS plan_line VARCHAR(80)",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS doc_code VARCHAR(60)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS legal_name VARCHAR(500)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS kpp VARCHAR(20)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS ogrn VARCHAR(20)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS bank_corr_account VARCHAR(50)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS signer_name VARCHAR(255)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS signer_title VARCHAR(120)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS signer_basis VARCHAR(255)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS advance_pct INTEGER",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS warranty_months INTEGER",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS work_days INTEGER",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS offer_valid_days INTEGER",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS kind VARCHAR(20) DEFAULT 'person'",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS inn VARCHAR(20)",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS kpp VARCHAR(20)",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS signer VARCHAR(255)",
        "ALTER TABLE cable_lines ADD COLUMN IF NOT EXISTS point_kind VARCHAR(20)",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS racks_doc JSONB",
        "ALTER TABLE photos ADD COLUMN IF NOT EXISTS target VARCHAR(80)",
        "ALTER TABLE photos ADD COLUMN IF NOT EXISTS uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL",
        "CREATE INDEX IF NOT EXISTS ix_photos_target ON photos (project_id, target) WHERE target IS NOT NULL",
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_report_marks ON report_marks (project_id, target)",
        "ALTER TABLE cable_lines ADD COLUMN IF NOT EXISTS power_w FLOAT DEFAULT 0",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS junction_box_manual BOOLEAN DEFAULT FALSE",
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_rooms_project_plan ON rooms (project_id, plan_id) WHERE plan_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS ix_consumers_plan ON consumers (plan_id) WHERE plan_id IS NOT NULL",
        "ALTER TABLE panel_items ADD COLUMN IF NOT EXISTS material_id INTEGER",
        "ALTER TABLE panel_items ADD COLUMN IF NOT EXISTS designation VARCHAR(20)",
        "ALTER TABLE cable_lines ADD COLUMN IF NOT EXISTS mark_no INTEGER",
        "ALTER TABLE cable_lines ADD COLUMN IF NOT EXISTS designation VARCHAR(20)",
        "ALTER TABLE cable_lines ADD COLUMN IF NOT EXISTS line_group VARCHAR(20) DEFAULT 'power'",
        "ALTER TABLE cable_lines ADD COLUMN IF NOT EXISTS junction_refs VARCHAR(255)",
        "ALTER TABLE cable_lines ADD COLUMN IF NOT EXISTS terminal VARCHAR(50)",
        "ALTER TABLE cable_lines ADD COLUMN IF NOT EXISTS points_count INTEGER DEFAULT 1",
        # длинные имена из каталога (UTP/опт) не должны обрезаться на 50 символах
        "ALTER TABLE cable_lines ALTER COLUMN cable_type TYPE VARCHAR(120)",
        "ALTER TABLE consumers ALTER COLUMN cable_type TYPE VARCHAR(120)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS language VARCHAR(10) DEFAULT 'ru'",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS logo_url VARCHAR(500)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS currency VARCHAR(10) DEFAULT 'RUB'",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS sla_estimate_days INTEGER DEFAULT 3",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS sla_docs_days INTEGER DEFAULT 5",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS sla_waiting_days INTEGER DEFAULT 30",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS sla_install_days INTEGER DEFAULT 14",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS sla_review_days INTEGER DEFAULT 3",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS docs_signed_at TIMESTAMP",
        # статусы: подготовка документов / ожидание старта
        """
        DO $$ BEGIN
          ALTER TYPE projectstatus ADD VALUE IF NOT EXISTS 'docs_prep';
        EXCEPTION WHEN duplicate_object THEN NULL; WHEN undefined_object THEN NULL;
        END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TYPE projectstatus ADD VALUE IF NOT EXISTS 'waiting';
        EXCEPTION WHEN duplicate_object THEN NULL; WHEN undefined_object THEN NULL;
        END $$;
        """,
        # роли из галочек
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS role_id INTEGER REFERENCES roles(id) ON DELETE SET NULL",
        # направление работ и сетевые типы точек
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS discipline VARCHAR(20) DEFAULT 'power'",
        "UPDATE projects SET discipline = 'power' WHERE discipline IS NULL",
        """
        DO $$ BEGIN
          ALTER TYPE consumertype ADD VALUE IF NOT EXISTS 'camera';
        EXCEPTION WHEN duplicate_object THEN NULL; WHEN undefined_object THEN NULL;
        END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TYPE consumertype ADD VALUE IF NOT EXISTS 'wifi';
        EXCEPTION WHEN duplicate_object THEN NULL; WHEN undefined_object THEN NULL;
        END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TYPE consumertype ADD VALUE IF NOT EXISTS 'access';
        EXCEPTION WHEN duplicate_object THEN NULL; WHEN undefined_object THEN NULL;
        END $$;
        """,
        # 152-ФЗ / согласия ПДн
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS pdn_consent BOOLEAN DEFAULT FALSE",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS pdn_consent_at TIMESTAMP",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS marketing_consent BOOLEAN DEFAULT FALSE",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS marketing_consent_at TIMESTAMP",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS pdn_consent BOOLEAN DEFAULT FALSE",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS pdn_consent_at TIMESTAMP",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS marketing_consent BOOLEAN DEFAULT FALSE",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS marketing_consent_at TIMESTAMP",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS publish_consent BOOLEAN DEFAULT FALSE",
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS publish_consent_at TIMESTAMP",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS pdn_operator_name VARCHAR(255)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS pdn_operator_address TEXT",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS privacy_policy_url VARCHAR(500)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS privacy_policy_text TEXT",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS data_location_note TEXT",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS checklist_rkn_notified BOOLEAN DEFAULT FALSE",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS checklist_policy_published BOOLEAN DEFAULT FALSE",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS checklist_breach_procedure BOOLEAN DEFAULT FALSE",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS checklist_purpose_limitation BOOLEAN DEFAULT FALSE",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS checklist_no_foreign_trackers BOOLEAN DEFAULT FALSE",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS maintenance_mode BOOLEAN DEFAULT FALSE",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS maintenance_enabled_at TIMESTAMP",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS maintenance_enabled_by_id INTEGER REFERENCES users(id)",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS onboarding_step VARCHAR(20) DEFAULT 'language'",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS onboarding_completed_at TIMESTAMP",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN DEFAULT FALSE",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMP DEFAULT NOW()",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS password_max_age_days INTEGER DEFAULT 90",
        # Мастер первичной настройки. Эти два шага выполняются при КАЖДОМ старте, поэтому
        # «настоящая» установка определяется не по числу пользователей (стартовый admin
        # создаётся сам и раньше ошибочно считался признаком апгрейда — после любого
        # перезапуска до окончания мастера тот пропускался навсегда и оставался вход
        # admin / ChangeMe1!), а по наличию объектов или пользователя, отличного от
        # нетронутого стартового admin (must_change_password = true).
        """
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM projects)
             OR EXISTS (SELECT 1 FROM users
                        WHERE NOT (username = 'admin' AND COALESCE(must_change_password, FALSE))) THEN
            UPDATE company_settings
            SET onboarding_completed_at = COALESCE(onboarding_completed_at, now()),
                onboarding_step = 'done'
            WHERE onboarding_completed_at IS NULL;
          END IF;
        END $$;
        """,
        # Лечение установок, которые уже попали в эту ловушку: мастер отмечен пройденным,
        # но в системе нет ни объектов, ни пользователей, кроме нетронутого стартового
        # admin, — открываем мастер заново (он удалит admin и создаст директора).
        """
        UPDATE company_settings
        SET onboarding_completed_at = NULL, onboarding_step = 'language'
        WHERE onboarding_completed_at IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM projects)
          AND NOT EXISTS (SELECT 1 FROM users
                          WHERE NOT (username = 'admin' AND COALESCE(must_change_password, FALSE)));
        """,
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone VARCHAR(50)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(255)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_filename VARCHAR(255)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret VARCHAR(64)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_enabled BOOLEAN DEFAULT FALSE",
        # CASCADE на дочерних таблицах — безопасное удаление объекта
        """
        DO $$ BEGIN
          ALTER TABLE cable_lines DROP CONSTRAINT IF EXISTS cable_lines_room_id_fkey;
          ALTER TABLE cable_lines ADD CONSTRAINT cable_lines_room_id_fkey
            FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE SET NULL;
        EXCEPTION WHEN others THEN NULL; END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TABLE cable_lines DROP CONSTRAINT IF EXISTS cable_lines_project_id_fkey;
          ALTER TABLE cable_lines ADD CONSTRAINT cable_lines_project_id_fkey
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE;
        EXCEPTION WHEN others THEN NULL; END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TABLE rooms DROP CONSTRAINT IF EXISTS rooms_project_id_fkey;
          ALTER TABLE rooms ADD CONSTRAINT rooms_project_id_fkey
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE;
        EXCEPTION WHEN others THEN NULL; END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TABLE consumers DROP CONSTRAINT IF EXISTS consumers_room_id_fkey;
          ALTER TABLE consumers ADD CONSTRAINT consumers_room_id_fkey
            FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE CASCADE;
        EXCEPTION WHEN others THEN NULL; END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TABLE panel_items DROP CONSTRAINT IF EXISTS panel_items_project_id_fkey;
          ALTER TABLE panel_items ADD CONSTRAINT panel_items_project_id_fkey
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE;
        EXCEPTION WHEN others THEN NULL; END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TABLE project_consumables DROP CONSTRAINT IF EXISTS project_consumables_project_id_fkey;
          ALTER TABLE project_consumables ADD CONSTRAINT project_consumables_project_id_fkey
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE;
        EXCEPTION WHEN others THEN NULL; END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TABLE estimate_items DROP CONSTRAINT IF EXISTS estimate_items_project_id_fkey;
          ALTER TABLE estimate_items ADD CONSTRAINT estimate_items_project_id_fkey
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE;
        EXCEPTION WHEN others THEN NULL; END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TABLE documents DROP CONSTRAINT IF EXISTS documents_project_id_fkey;
          ALTER TABLE documents ADD CONSTRAINT documents_project_id_fkey
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE;
        EXCEPTION WHEN others THEN NULL; END $$;
        """,
        """
        DO $$ BEGIN
          ALTER TABLE photos DROP CONSTRAINT IF EXISTS photos_project_id_fkey;
          ALTER TABLE photos ADD CONSTRAINT photos_project_id_fkey
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE;
        EXCEPTION WHEN others THEN NULL; END $$;
        """,
        "UPDATE company_settings SET language = 'ru' WHERE language IS NULL OR language = '' OR language = 'en'",
        "UPDATE company_settings SET currency = 'RUB' WHERE currency IS NULL OR currency = '' OR currency = 'USD'",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS lat DOUBLE PRECISION",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS lng DOUBLE PRECISION",
        "ALTER TABLE projects ADD COLUMN IF NOT EXISTS manager_id INTEGER REFERENCES users(id) ON DELETE SET NULL",
        """
        CREATE TABLE IF NOT EXISTS crm_tasks (
          id SERIAL PRIMARY KEY,
          project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
          assignee_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
          created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
          title VARCHAR(500) NOT NULL,
          kind VARCHAR(30) DEFAULT 'custom',
          status VARCHAR(20) DEFAULT 'open',
          due_at TIMESTAMP,
          created_at TIMESTAMP DEFAULT NOW()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS chats (
          id SERIAL PRIMARY KEY,
          title VARCHAR(255),
          created_at TIMESTAMP DEFAULT NOW()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS chat_members (
          id SERIAL PRIMARY KEY,
          chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          joined_at TIMESTAMP DEFAULT NOW(),
          UNIQUE(chat_id, user_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS chat_messages (
          id SERIAL PRIMARY KEY,
          chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
          author_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          body TEXT NOT NULL,
          project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
          created_at TIMESTAMP DEFAULT NOW()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS project_access (
          id SERIAL PRIMARY KEY,
          project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          granted_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
          created_at TIMESTAMP DEFAULT NOW(),
          UNIQUE(project_id, user_id)
        )
        """,
        "ALTER TABLE materials ADD COLUMN IF NOT EXISTS product_type VARCHAR(50) DEFAULT 'other'",
        "ALTER TABLE chat_members ADD COLUMN IF NOT EXISTS last_read_message_id INTEGER",
        "ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS reply_to_id INTEGER",
        "ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS edited_at TIMESTAMP",
        "ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP",
        "ALTER TABLE project_consumables ADD COLUMN IF NOT EXISTS item_group VARCHAR(30) DEFAULT 'consumable'",
        "UPDATE project_consumables SET item_group = 'consumable' WHERE item_group IS NULL",
        # клиент можно удалять — объекты остаются без привязки
        """
        DO $$ BEGIN
          ALTER TABLE projects DROP CONSTRAINT IF EXISTS projects_client_id_fkey;
          ALTER TABLE projects
            ADD CONSTRAINT projects_client_id_fkey
            FOREIGN KEY (client_id) REFERENCES clients(id) ON DELETE SET NULL;
        EXCEPTION WHEN others THEN NULL;
        END $$;
        """,
        # пошаговый тур по разделам — флаг на пользователе, переживает переустановку устройства
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS tour_completed_at TIMESTAMP",
        # привязка сметной позиции к конкретной комнате (для ручных материалов/работ)
        "ALTER TABLE estimate_items ADD COLUMN IF NOT EXISTS room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL",
        # синхронизация цен поставщиков
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS price_auto_update BOOLEAN DEFAULT TRUE",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS price_update_days INTEGER DEFAULT 7",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS price_policy VARCHAR(20) DEFAULT 'min'",
        "ALTER TABLE company_settings ADD COLUMN IF NOT EXISTS price_last_run_at TIMESTAMP",
        "ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS brands VARCHAR(500)",
        "ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS catalog_urls TEXT",
        "ALTER TABLE material_offers ADD COLUMN IF NOT EXISTS pack_qty DOUBLE PRECISION DEFAULT 1.0",
    ]
    with engine.connect() as conn:
        for sql in alters:
            try:
                conn.execute(text(sql))
                conn.commit()
            except Exception:
                conn.rollback()
        for enum_sql in [
            "ALTER TYPE consumertype ADD VALUE IF NOT EXISTS 'breaker'",
            "ALTER TYPE documenttype ADD VALUE IF NOT EXISTS 'proposal'",
            "ALTER TYPE documenttype ADD VALUE IF NOT EXISTS 'panel_scheme'",
            "ALTER TYPE documenttype ADD VALUE IF NOT EXISTS 'junction_scheme'",
            "ALTER TYPE documenttype ADD VALUE IF NOT EXISTS 'cable_journal'",
            "ALTER TYPE documenttype ADD VALUE IF NOT EXISTS 'panel_scheme_weak'",
            "ALTER TYPE documenttype ADD VALUE IF NOT EXISTS 'gost_set'",
            "ALTER TYPE documenttype ADD VALUE IF NOT EXISTS 'photo_report'",
            "ALTER TYPE documenttype ADD VALUE IF NOT EXISTS 'gost_set_ss'",
            "ALTER TYPE consumertype ADD VALUE IF NOT EXISTS 'lan'",
            "ALTER TYPE projectstatus ADD VALUE IF NOT EXISTS 'review'",
            "ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'employee'",
            "DO $$ BEGIN CREATE TYPE userrole AS ENUM ('admin','manager','employee'); EXCEPTION WHEN duplicate_object THEN null; END $$;",
            "DO $$ BEGIN CREATE TYPE producttype AS ENUM ('outlet','switch','light','lamp_holder','cable','conduit','junction_box','breaker','rcd','panel','relay','terminal','ferrule','consumable','other'); EXCEPTION WHEN duplicate_object THEN null; END $$;",
            "ALTER TYPE producttype ADD VALUE IF NOT EXISTS 'terminal'",
            "ALTER TYPE producttype ADD VALUE IF NOT EXISTS 'ferrule'",
            "ALTER TYPE producttype ADD VALUE IF NOT EXISTS 'lan_cable'",
            "ALTER TYPE producttype ADD VALUE IF NOT EXISTS 'fiber'",
            "ALTER TYPE producttype ADD VALUE IF NOT EXISTS 'connector'",
            "ALTER TYPE producttype ADD VALUE IF NOT EXISTS 'patch_panel'",
            "ALTER TYPE producttype ADD VALUE IF NOT EXISTS 'keystone'",
            "ALTER TYPE producttype ADD VALUE IF NOT EXISTS 'rack'",
        ]:
            try:
                conn.execute(text(enum_sql))
                conn.commit()
            except Exception:
                conn.rollback()


def seed_data():
    db = SessionLocal()
    # Только директор. Известный стартовый пароль + обязательная смена на сервере.
    # manager/employee не создаём автоматически (меньше поверхность атаки).
    bootstrap_pw = "ChangeMe1!"
    try:
        onboarding_done = db.query(CompanySettings).filter(
            CompanySettings.onboarding_completed_at.isnot(None)
        ).first() is not None

        admin = db.query(User).filter(User.username == "admin").first()
        if not admin and not onboarding_done:
            db.add(
                User(
                    username="admin",
                    password_hash=hash_password(bootstrap_pw),
                    full_name="Директор",
                    role=UserRole.admin,
                    must_change_password=True,
                    password_changed_at=datetime.utcnow(),
                    pdn_consent=True,
                )
            )
        elif admin and admin.full_name in (None, "", "Администратор"):
            admin.full_name = "Директор"

        if not db.query(CompanySettings).first():
            db.add(CompanySettings(company_name="Alexandria", language="ru", currency="RUB"))

        seed_etm_catalog(db)
        seed_works_catalog(db)
        from app.services.roles_seed import seed_roles

        seed_roles(db)
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.core.config import settings

    if (
        settings.require_secure_secret
        and settings.secret_key in ("", "change-me-in-production")
    ):
        raise RuntimeError(
            "SECRET_KEY не задан или использует значение по умолчанию. "
            "Укажите длинный случайный SECRET_KEY в окружении."
        )
    Base.metadata.create_all(bind=engine)
    migrate_schema()
    coverage_import.migrate_coverage(engine)
    region_catalog_models.migrate_region_catalog(engine)
    seed_data()
    from app.services.price_sync import link_seed_offers, seed_suppliers, start_scheduler

    _db = SessionLocal()
    try:
        seed_suppliers(_db)
        link_seed_offers(_db)
    finally:
        _db.close()
    start_scheduler()
    from app.services import region_catalog_client
    region_catalog_client.resume_interrupted_jobs()
    realtime.set_main_loop(asyncio.get_running_loop())
    yield


app = FastAPI(
    title="Alexandria API",
    version=APP_VERSION,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


def _configure_cors(application: FastAPI) -> None:
    from app.core.config import settings

    origins = [o.strip() for o in (settings.cors_origins or "*").split(",") if o.strip()]
    if origins == ["*"]:
        # Нельзя сочетать allow_origins=["*"] с credentials
        application.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    else:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )


_configure_cors(app)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "geolocation=(self), camera=(), microphone=(), payment=()",
    )
    # Базовый CSP для API/статических ответов (без внешних трекеров)
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; "
        "connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'self'",
    )
    return response


_ONBOARDING_ALLOW = (
    "/api/health",
    "/api/auth/login",
    "/api/auth/qr-login",
    "/api/auth/me",
    "/api/auth/set-password",
    "/api/auth/change-password",
    "/api/branding",
    "/api/files/branding",
    "/api/onboarding",
    "/api/region-catalog",
)


@app.middleware("http")
async def onboarding_gate(request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)
    path = request.url.path
    if path.startswith("/api/") and not any(path == p or path.startswith(p + "/") for p in _ONBOARDING_ALLOW):
        db = SessionLocal()
        try:
            company = db.query(CompanySettings).first()
        finally:
            db.close()
        if not company or not company.onboarding_completed_at:
            from fastapi.responses import JSONResponse

            return JSONResponse(
                status_code=409,
                content={
                    "detail": "Нужно пройти первичную настройку",
                    "code": "onboarding_required",
                },
            )
    return await call_next(request)


app.include_router(auth.router, prefix="/api")
app.include_router(clients.router, prefix="/api")
app.include_router(projects.router, prefix="/api")
app.include_router(misc.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(chats.router, prefix="/api")
app.include_router(realtime.router, prefix="/api")
app.include_router(coverage.router, prefix="/api")
app.include_router(maintenance.router, prefix="/api")
app.include_router(region_catalog.router, prefix="/api")
app.include_router(onboarding.router, prefix="/api")
app.include_router(plan.router, prefix="/api")
app.include_router(report.router, prefix="/api")
app.include_router(suppliers.router, prefix="/api")


@app.get("/api/health")
def health():
    from app.version import ANDROID_APK_URL, ANDROID_VERSION, ANDROID_VERSION_CODE

    return {
        "status": "ok",
        "realtime": True,
        "version": APP_VERSION,
        # Для мобильного клиента: сравнение с versionName APK и скачивание с канала.
        "android": {
            "version": ANDROID_VERSION or APP_VERSION,
            "versionCode": ANDROID_VERSION_CODE,
            "apk_url": ANDROID_APK_URL,
        },
    }
