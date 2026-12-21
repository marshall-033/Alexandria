from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://prorabot:prorabot@postgres:5432/prorabot"
    upload_dir: str = "/uploads"
    secret_key: str = "change-me-in-production"
    require_secure_secret: bool = True  # падать при дефолтном SECRET_KEY
    # CORS: "*" — без credentials; иначе список через запятую (с credentials)
    cors_origins: str = "*"

    # Каталог регионов (пакеты карт): JSON-манифест в самом репозитории Alexandria
    # на GitHub (raw.githubusercontent.com/.../region-catalog/catalog.json), файлы
    # регионов — в GitHub Releases того же репозитория. Без своего сервера и лицензий.
    maps_catalog_url: str = ""

    # Обновления: канал version.json + pull образов (клиент) или git (издатель)
    update_channel_url: str = ""  # raw version.json
    update_git_url: str = ""  # только publisher / legacy
    update_git_token: str = ""
    update_git_ref: str = "main"
    update_registry_user: str = ""
    update_registry_token: str = ""
    enable_self_update: bool = False
    install_root: str = "/install"  # путь внутри контейнера
    install_host_path: str = ""  # путь на хосте (compose+.env у клиента)

    # pricebot: браузерный рендер страниц поставщиков (fetch_mode="browser")
    pricebot_url: str = "http://pricebot:8090"
    pricebot_token: str = ""

    class Config:
        env_file = ".env"


settings = Settings()
