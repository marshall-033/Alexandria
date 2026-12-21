"""Задачи самообслуживания по загрузке регионов покрытия из каталога сервера карт."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

# pending — в очереди, downloading — качается, importing — распаковка/импорт в БД,
# done — готово, failed — ошибка (см. error)
JOB_STATUSES = ("pending", "downloading", "importing", "done", "failed")


class RegionImportJob(Base):
    __tablename__ = "region_import_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    catalog_region_id: Mapped[int] = mapped_column(Integer, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    bytes_downloaded: Mapped[int] = mapped_column(Integer, default=0)
    bytes_total: Mapped[int | None] = mapped_column(Integer)
    message: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    region_id: Mapped[int | None] = mapped_column(ForeignKey("coverage_regions.id", ondelete="SET NULL"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


def migrate_region_catalog(engine) -> None:
    """На случай, если таблица уже существовала без новых колонок — тот же идиом, что у migrate_coverage."""
    from sqlalchemy import text

    stmts = [
        "ALTER TABLE region_import_jobs ADD COLUMN IF NOT EXISTS bytes_total INTEGER",
    ]
    with engine.begin() as conn:
        for s in stmts:
            conn.execute(text(s))
