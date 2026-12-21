"""План объекта: геометрия помещений, проёмов и точек одним JSON-документом.

Документ (формат см. app.schemas.plan) — источник правды для помещений и точек,
созданных на плане: при сохранении он синхронизируется в таблицы rooms/consumers
(колонка plan_id связывает строку с элементом плана).
"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ProjectPlan(Base):
    __tablename__ = "project_plans"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # номер ревизии: клиент присылает свою, при расхождении — 409 (кто-то сохранил раньше)
    rev: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
