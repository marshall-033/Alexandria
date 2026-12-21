"""Генерация сметы из расчётов объекта."""

from sqlalchemy.orm import Session

from app.models.models import EstimateItem, Material, Project, ProjectConsumable, Tier
from app.services.electrical import TIER_COEF, build_cable_journal, build_panel, calc_load_kw


def _tier_price(mat: Material, tier: Tier) -> float:
    if tier == Tier.budget:
        return mat.price_budget
    if tier == Tier.premium:
        return mat.price_premium
    return mat.price_standard


def auto_junction_box_count(rooms) -> int:
    """Коробки по плану (уникальные «РК-n» точек плана) + прежняя оценка для точек,
    заведённых в «Комнатах» вручную (по одной на 3 точки)."""
    plan_boxes: set[str] = set()
    manual_points = 0
    for r in rooms:
        for c in r.consumers:
            if c.type.value in ("switch", "breaker"):
                if c.junction_box:
                    plan_boxes.add(c.junction_box)
                continue
            if c.junction_box:
                plan_boxes.add(c.junction_box)
            elif not c.plan_id:
                manual_points += c.quantity
    if not plan_boxes:
        # объект без плана — как раньше, чтобы у существующих смет ничего не сдвинулось
        return max(manual_points // 3, 5)
    return len(plan_boxes) + ((manual_points + 2) // 3 if manual_points else 0)


def sync_default_consumables(db: Session, project: Project) -> None:
    """Заполняет вкладку «Расходники» гофрой и коробками. Только при consumables_auto=True."""
    if not getattr(project, "consumables_auto", False):
        return

    db.query(ProjectConsumable).filter(
        ProjectConsumable.project_id == project.id,
        ProjectConsumable.item_group == "consumable",
    ).delete(synchronize_session=False)
    db.flush()

    rooms = project.rooms or []
    total_points = sum(
        c.quantity
        for r in rooms
        for c in r.consumers
        if c.type.value not in ("switch", "breaker")
    )
    cable_m = sum(l.length_m for l in (project.cable_lines or []))
    if cable_m <= 0:
        cable_m = sum(
            (c.cable_length_m or 0) * max(c.quantity, 1)
            for r in rooms
            for c in r.consumers
            if c.type.value not in ("switch", "breaker")
        )

    corrugation = (
        db.query(Material)
        .filter(Material.product_type == "conduit", Material.name.ilike("%d20%"))
        .order_by(Material.id)
        .first()
    )
    if not corrugation:
        corrugation = (
            db.query(Material).filter(Material.product_type == "conduit").order_by(Material.id).first()
        )
    boxes = (
        db.query(Material)
        .filter(Material.product_type == "junction_box")
        .order_by(Material.id)
        .first()
    )

    coef = TIER_COEF.get(project.tier, 1.4)
    box_qty = (
        project.junction_box_count
        if project.junction_box_count is not None
        else auto_junction_box_count(rooms)
    )
    corrugation_qty = round(max(cable_m, 0) * 1.1, 1)

    if corrugation:
        db.add(
            ProjectConsumable(
                project_id=project.id,
                material_id=corrugation.id,
                name=corrugation.name,
                unit=corrugation.unit or "м",
                quantity=corrugation_qty,
                unit_price=_tier_price(corrugation, project.tier),
                item_group="consumable",
            )
        )
    else:
        db.add(
            ProjectConsumable(
                project_id=project.id,
                name="Гофра ПВХ d20",
                unit="м",
                quantity=corrugation_qty,
                unit_price=round(25 * coef, 2),
                item_group="consumable",
            )
        )

    if boxes:
        db.add(
            ProjectConsumable(
                project_id=project.id,
                material_id=boxes.id,
                name=boxes.name,
                unit=boxes.unit or "шт",
                quantity=box_qty,
                unit_price=_tier_price(boxes, project.tier),
                item_group="consumable",
            )
        )
    else:
        db.add(
            ProjectConsumable(
                project_id=project.id,
                name="Распредкоробки",
                unit="шт",
                quantity=box_qty,
                unit_price=round(35 * coef, 2),
                item_group="consumable",
            )
        )

    db.flush()
    project.consumables = (
        db.query(ProjectConsumable).filter(ProjectConsumable.project_id == project.id).all()
    )


def rebuild_estimate(db: Session, project: Project) -> list[EstimateItem]:
    # Расходники НЕ подставляем сами здесь — только если consumables_auto при полном пересчёте
    db.query(EstimateItem).filter(
        EstimateItem.project_id == project.id, EstimateItem.is_auto == True
    ).delete(synchronize_session=False)
    db.flush()

    rooms = project.rooms
    coef = TIER_COEF.get(project.tier, 1.4)
    items: list[EstimateItem] = []
    is_net = (getattr(project, "discipline", None) or "power") == "network"

    total_points = sum(
        c.quantity
        for r in rooms
        for c in r.consumers
        if c.type.value not in ("switch", "breaker")
    )

    works_auto = getattr(project, "works_auto", True)
    if works_auto:
        # полный автопересчёт работ — убираем и ручные строки работ
        db.query(EstimateItem).filter(
            EstimateItem.project_id == project.id,
            EstimateItem.category == "work",
        ).delete(synchronize_session=False)
        db.flush()

    if is_net:
        from app.services.network_estimate import network_estimate_items

        items.extend(network_estimate_items(db, project, include_works=works_auto))
    elif works_auto:
        work_rate = 800 * coef
        items.append(
            EstimateItem(
                project_id=project.id,
                category="work",
                name="Монтаж электроточек",
                unit="точка",
                quantity=total_points,
                unit_price=round(work_rate, 2),
                is_auto=True,
            )
        )
        items.append(
            EstimateItem(
                project_id=project.id,
                category="work",
                name="Сборка и монтаж щита",
                unit="компл",
                quantity=1,
                unit_price=round(8000 * coef, 2),
                is_auto=True,
            )
        )
        items.append(
            EstimateItem(
                project_id=project.id,
                category="work",
                name="Прокладка кабельных линий",
                unit="м",
                quantity=sum(l.length_m for l in project.cable_lines),
                unit_price=round(120 * coef, 2),
                is_auto=True,
            )
        )

    # Материалы — щит (у сетевого объекта силового щита нет)
    for pi in [] if is_net else project.panel_items:
        items.append(
            EstimateItem(
                project_id=project.id,
                category="material_panel",
                name=pi.name,
                unit="шт",
                quantity=pi.quantity,
                unit_price=pi.unit_price,
                is_auto=True,
            )
        )

    # Материалы — кабель
    cable_totals: dict[str, float] = {}
    for line in [] if is_net else project.cable_lines:
        cable_totals[line.cable_type] = cable_totals.get(line.cable_type, 0) + line.length_m

    cable_prices = {
        "ВВГнг 3×1.5": 45 * coef,
        "ВВГнг 3×2.5": 68 * coef,
        "ВВГнг 3×4": 110 * coef,
        "ВВГнг 3×6": 165 * coef,
        "ВВГнг(А)-LS 3×1.5": 55 * coef,
        "ВВГнг(А)-LS 3×2.5": 78 * coef,
        "ВВГнг(А)-LS 3×4": 120 * coef,
        "ВВГнг(А)-LS 3×6": 175 * coef,
        "ПВС 3×1.5": 48 * coef,
    }
    for cable, length in cable_totals.items():
        items.append(
            EstimateItem(
                project_id=project.id,
                category="material_cable",
                name=cable,
                unit="м",
                quantity=round(length, 1),
                unit_price=cable_prices.get(cable, 80 * coef),
                is_auto=True,
            )
        )

    # Изделия точек из каталога
    def _mat_price(mat) -> float:
        if project.tier == Tier.budget:
            return mat.price_budget
        if project.tier == Tier.premium:
            return mat.price_premium
        return mat.price_standard

    linked = 0
    for r in rooms:
        for c in r.consumers:
            if c.material_id and c.material:
                linked += c.quantity
                items.append(
                    EstimateItem(
                        project_id=project.id,
                        category="material_points",
                        name=c.material.name,
                        unit=c.material.unit or "шт",
                        quantity=c.quantity,
                        unit_price=_mat_price(c.material),
                        is_auto=True,
                    )
                )

    # Расходники объекта (вкладка «Расходники» / «Клеммы»)
    consumables = getattr(project, "consumables", None) or []
    for cons in consumables:
        group = getattr(cons, "item_group", None) or "consumable"
        cat = "material_terminals" if group == "terminal" else "material_consumables"
        items.append(
            EstimateItem(
                project_id=project.id,
                category=cat,
                name=cons.name,
                unit=cons.unit,
                quantity=cons.quantity,
                unit_price=cons.unit_price,
                is_auto=True,
            )
        )

    # Точки без изделия из каталога — общая строка
    unlinked = sum(
        c.quantity
        for r in rooms
        for c in r.consumers
        if c.type.value in ("outlet", "switch", "light") and not c.material_id
    )
    if unlinked > 0:
        items.append(
            EstimateItem(
                project_id=project.id,
                category="material_points",
                name="Изделия точек (без выбора из каталога)",
                unit="шт",
                quantity=unlinked,
                unit_price=round(180 * coef, 2),
                is_auto=True,
            )
        )


    # Амортизация — 5% от суммы работ
    work_sum = sum(i.quantity * i.unit_price for i in items if i.category == "work")
    if not works_auto:
        for w in (
            db.query(EstimateItem)
            .filter(
                EstimateItem.project_id == project.id,
                EstimateItem.category == "work",
            )
            .all()
        ):
            if "Амортизация" in (w.name or ""):
                continue
            work_sum += w.quantity * w.unit_price

    if bool(getattr(project, "include_amortization", False)) and work_sum > 0:
        items.append(
            EstimateItem(
                project_id=project.id,
                category="work",
                name="Амортизация инструмента и оборудования (5%)",
                unit="компл",
                quantity=1,
                unit_price=round(work_sum * 0.05, 2),
                is_auto=True,
            )
        )

    for item in items:
        db.add(item)

    if is_net:
        from app.services.network_estimate import poe_budget_kw

        # слаботочка (PoE, шкаф) плюс силовые точки, если они стоят на плане сетевого объекта
        project.total_load_kw = round(poe_budget_kw(project) + calc_load_kw(rooms), 2)
    else:
        project.total_load_kw = calc_load_kw(rooms)
    db.commit()
    return items


def recalculate_project(db: Session, project: Project, rebuild_panel: bool = True) -> Project:
    from app.models.models import CableLine, Consumer, PanelItem, Room
    from app.services.electrical import DEFAULT_CABLE_LENGTH
    from sqlalchemy.orm import joinedload

    project = (
        db.query(Project)
        .options(
            joinedload(Project.rooms).joinedload(Room.consumers).joinedload(Consumer.material),
            joinedload(Project.cable_lines),
            joinedload(Project.panel_items),
            joinedload(Project.consumables),
        )
        .filter(Project.id == project.id)
        .first()
    )
    rooms = project.rooms

    for room in rooms:
        for c in room.consumers:
            if not c.cable_length_m or c.cable_length_m <= 0:
                c.cable_length_m = DEFAULT_CABLE_LENGTH.get(c.type, 8.0)

    db.query(CableLine).filter(CableLine.project_id == project.id).delete()
    is_net = (getattr(project, "discipline", None) or "power") == "network"
    do_panel = rebuild_panel and getattr(project, "panel_auto", True) and not is_net
    if is_net:
        db.query(PanelItem).filter(PanelItem.project_id == project.id).delete()
    if do_panel:
        db.query(PanelItem).filter(PanelItem.project_id == project.id).delete()
    db.flush()

    lines = build_cable_journal(project, rooms)
    for spec in lines:
        db.add(
            CableLine(
                project_id=project.id,
                room_id=spec.room_id,
                name=spec.name,
                cable_type=spec.cable_type,
                length_m=spec.length_m,
                current_a=spec.current_a,
                breaker_a=spec.breaker_a,
                routing=spec.routing or "ceiling",
                mark_no=spec.mark_no,
                designation=spec.designation,
                line_group=spec.line_group or "power",
                junction_refs=spec.junction_refs,
                terminal=spec.terminal,
                points_count=spec.points_count or 1,
                plan_line=spec.plan_line,
                power_w=spec.power_w or 0,
                point_kind=spec.point_kind,
            )
        )

    db.flush()
    project.cable_lines = db.query(CableLine).filter(CableLine.project_id == project.id).all()

    if do_panel:
        panel = build_panel(project, rooms, lines)
        for spec in panel:
            db.add(
                PanelItem(
                    project_id=project.id,
                    category=spec.category,
                    name=spec.name,
                    brand=spec.brand,
                    modules=spec.modules,
                    quantity=spec.quantity,
                    unit_price=spec.unit_price,
                    designation=spec.designation,
                )
            )
        db.flush()

    project.panel_items = db.query(PanelItem).filter(PanelItem.project_id == project.id).all()

    if not getattr(project, "junction_box_manual", False) or project.junction_box_count is None:
        project.junction_box_count = auto_junction_box_count(rooms)

    # Гофра/коробки — только если явно включено автозаполнение расходников
    if getattr(project, "consumables_auto", False):
        sync_default_consumables(db, project)
    else:
        # подтянуть актуальный список (без автосоздания)
        project.consumables = (
            db.query(ProjectConsumable).filter(ProjectConsumable.project_id == project.id).all()
        )

    rebuild_estimate(db, project)
    db.refresh(project)
    return project
