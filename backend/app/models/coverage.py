"""Покрытие клиентов: офлайн-карта региона, города на ней и дома.

Дома живут отдельно от основного списка объектов (projects).
"""
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

# none — не подключён, potential — потенциальный, in_work — в работе, connected — подключён
HOUSE_STATUSES = ("none", "potential", "in_work", "connected")
# private — частный дом, apartment — многоквартирный, commercial — коммерческое здание
HOUSE_KINDS = ("private", "apartment", "commercial")


class CoverageRegion(Base):
    """Регион с одной офлайн-картой (например, Ставропольский край)."""

    __tablename__ = "coverage_regions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    # Границы карты: west, south, east, north
    min_lng: Mapped[float] = mapped_column(Float, nullable=False)
    min_lat: Mapped[float] = mapped_column(Float, nullable=False)
    max_lng: Mapped[float] = mapped_column(Float, nullable=False)
    max_lat: Mapped[float] = mapped_column(Float, nullable=False)
    center_lng: Mapped[float] = mapped_column(Float, nullable=False)
    center_lat: Mapped[float] = mapped_column(Float, nullable=False)
    zoom: Mapped[int] = mapped_column(Integer, default=8)
    max_zoom: Mapped[int] = mapped_column(Integer, default=15)
    tiles_file: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Регион получен из каталога сервера карт (самообслуживание) — не из ручной загрузки
    catalog_region_id: Mapped[int | None] = mapped_column(Integer)
    catalog_package_version: Mapped[int | None] = mapped_column(Integer)

    cities: Mapped[list["CoverageCity"]] = relationship(
        back_populates="region",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CoverageCity.sort_order",
    )


class CoverageCity(Base):
    """Город — точка на карте региона, куда переходит карта по клику."""

    __tablename__ = "coverage_cities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    region_id: Mapped[int] = mapped_column(
        ForeignKey("coverage_regions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    place: Mapped[str | None] = mapped_column(String(20))  # city / town
    population: Mapped[int] = mapped_column(Integer, default=0)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    zoom: Mapped[int] = mapped_column(Integer, default=13)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    region: Mapped["CoverageRegion"] = relationship(back_populates="cities")


class CoverageHouse(Base):
    __tablename__ = "coverage_houses"
    __table_args__ = (Index("ix_coverage_houses_region_lat_lng", "region_id", "lat", "lng"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    region_id: Mapped[int] = mapped_column(
        ForeignKey("coverage_regions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    osm_id: Mapped[str | None] = mapped_column(String(50), index=True)  # way/123, пусто — добавлен вручную
    locality: Mapped[str | None] = mapped_column(String(255))  # addr:city из OSM
    street: Mapped[str | None] = mapped_column(String(255))
    housenumber: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255))  # название объекта: «ТЦ Галерея», «Дом Иванова»
    kind: Mapped[str | None] = mapped_column(String(20), index=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    geometry: Mapped[str | None] = mapped_column(Text)  # координаты контура (GeoJSON Polygon)
    building: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="none", index=True)
    floors: Mapped[int | None] = mapped_column(Integer)
    entrances: Mapped[int | None] = mapped_column(Integer)
    flats: Mapped[int | None] = mapped_column(Integer)
    contact_name: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(50))
    notes: Mapped[str | None] = mapped_column(Text)
    work_date: Mapped[date | None] = mapped_column(Date)  # дата выполнения работ
    # объект в основном списке Александрии, из которого прикреплены сметы и схемы
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    region: Mapped["CoverageRegion"] = relationship()
    project: Mapped["Project | None"] = relationship("Project")
    documents: Mapped[list["CoverageDocument"]] = relationship(
        back_populates="house", cascade="all, delete-orphan", passive_deletes=True
    )
    estimate_items: Mapped[list["CoverageEstimateItem"]] = relationship(
        back_populates="house",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CoverageEstimateItem.sort_order",
    )


class CoverageDocument(Base):
    __tablename__ = "coverage_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    house_id: Mapped[int] = mapped_column(
        ForeignKey("coverage_houses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), default="other")  # contract, act, scheme, photo, other
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_name: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    house: Mapped["CoverageHouse"] = relationship(back_populates="documents")
    uploader: Mapped["User | None"] = relationship("User", lazy="joined")


class CoverageEstimateItem(Base):
    __tablename__ = "coverage_estimate_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    house_id: Mapped[int] = mapped_column(
        ForeignKey("coverage_houses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), default="шт")
    quantity: Mapped[float] = mapped_column(Float, default=1)
    price: Mapped[float] = mapped_column(Float, default=0)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    house: Mapped["CoverageHouse"] = relationship(back_populates="estimate_items")
