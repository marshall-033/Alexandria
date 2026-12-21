import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, absoluteUrl } from '../api'
import type { GostExtra } from '../api'
import AuthImage from '../components/AuthImage'
import { useAuth } from '../auth'
import { isNativeApp } from '../config'
import { useLocale } from '../locale'
import { useSyncReload } from '../realtime'
import { cableLoadHint } from '../cableAmpacity'
import {
  CONSUMER_DEFAULTS, CONSUMER_LABELS, CONSUMER_TO_PRODUCT, ConsumerType,
  ESTIMATE_SECTION_LABELS, EstimateItem, Material, Photo, Project,
  PRODUCT_TYPE_LABELS, STATUS_LABELS, TIER_LABELS, WorkPrice, fmtMoney, fmtNum, fmtPower, lineTotal,
} from '../types'
import { t } from '../i18n'

type MainTab = 'calc' | 'estimate' | 'photos' | 'report' | 'docs' | 'schemes'
type CalcSection = 'plan' | 'rooms' | 'materials' | 'works'
type DocSection = 'proposal' | 'estimate' | 'contract' | 'act' | 'panel_scheme' | 'panel_scheme_weak' | 'junction_scheme' | 'cable_journal' | 'gost_set' | 'gost_set_ss' | 'racks'

const POINT_TYPES: ConsumerType[] = ['outlet', 'light', 'switch', 'appliance', 'lan']
// направление «Сетевая инфраструктура»: СКС, Wi-Fi, видеонаблюдение, СКУД
const NET_POINT_TYPES: ConsumerType[] = ['lan', 'camera', 'wifi', 'access']
const CONSUMABLE_TYPES = new Set(['conduit', 'junction_box', 'consumable'])
const PANEL_TYPES = new Set(['breaker', 'rcd', 'panel', 'relay'])
const TERMINAL_TYPES = new Set(['terminal', 'ferrule'])

const CALC_SECTIONS: { id: CalcSection; label: string; short: string }[] = [
  { id: 'plan', label: t('План'), short: t('План') },
  { id: 'rooms', label: t('Комнаты'), short: t('Комнаты') },
  { id: 'materials', label: t('Материалы'), short: t('Материалы') },
  { id: 'works', label: t('Работы'), short: t('Работы') },
]

const DOC_COMMERCIAL: { id: DocSection; label: string; short: string }[] = [
  { id: 'proposal', label: t('Предварительное КП'), short: t('ПредКП') },
  { id: 'estimate', label: t('Смета (детальная)'), short: t('Смета') },
  { id: 'contract', label: t('Договор'), short: t('Договор') },
  { id: 'act', label: t('Акт'), short: t('Акт') },
]

const DOC_SCHEMES: { id: DocSection; label: string; short: string }[] = [
  { id: 'gost_set', label: t('РД электрика (ГОСТ)'), short: t('РД ЭОМ') },
  { id: 'gost_set_ss', label: t('РД сети связи (ГОСТ)'), short: t('РД СС') },
  { id: 'racks', label: t('Шкафы и кроссировка'), short: t('Шкафы') },
  { id: 'panel_scheme', label: t('Схема щита'), short: t('Щит') },
  { id: 'panel_scheme_weak', label: t('Схема слаботочного щита'), short: t('Слаботочка') },
  { id: 'junction_scheme', label: t('Расключение коробок'), short: t('Расключ.') },
  { id: 'cable_journal', label: t('Кабельный журнал'), short: t('Каб.жур.') },
]

/** 1 точка, 2 точки, 5 точек */
function pointsWord(n: number): string {
  const m10 = n % 10, m100 = n % 100
  const w = m10 === 1 && m100 !== 11 ? t('точка') : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? t('точки') : t('точек')
  return `${n} ${w}`
}

const EMPLOYEE_SCHEME_IDS = new Set<DocSection>(['gost_set', 'gost_set_ss', 'racks', 'panel_scheme', 'panel_scheme_weak', 'junction_scheme', 'cable_journal'])

const InAppPdfViewer = lazy(() => import('../components/InAppPdfViewer'))
const PlanEditor = lazy(() => import('../components/plan/PlanEditor'))
const PhotoReport = lazy(() => import('../components/report/PhotoReport'))
const RacksView = lazy(() => import('../components/racks/RacksView'))

function NativePdfView({ blob }: { blob: Blob }) {
  return (
    <Suspense fallback={<div className="empty" style={{ border: 'none' }}>{t('Загрузка просмотрщика…')}</div>}>
      <InAppPdfViewer blob={blob} />
    </Suspense>
  )
}

export default function ProjectDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const projectId = Number(id)
  const { canEdit, isManager, isEmployee, user } = useAuth()
  const { tk } = useLocale()
  const native = isNativeApp()
  const [project, setProject] = useState<Project | null>(null)
  const [accessOpen, setAccessOpen] = useState(false)
  const [employees, setEmployees] = useState<import('../auth').AuthUser[]>([])
  const [managers, setManagers] = useState<import('../auth').AuthUser[]>([])
  const [accessIds, setAccessIds] = useState<number[]>([])
  const [accessSaving, setAccessSaving] = useState(false)
  const [submitBusy, setSubmitBusy] = useState(false)
  const [mainTab, setMainTab] = useState<MainTab>('calc')
  const [calcSection, setCalcSection] = useState<CalcSection>('rooms')
  const [selectedRoomId, setSelectedRoomId] = useState<number | null>(null)
  const [docSection, setDocSection] = useState<DocSection>('proposal')
  const [gostInfo, setGostInfo] = useState<GostExtra | null>(null)
  const [docsMenuOpen, setDocsMenuOpen] = useState(false)
  const [schemesMenuOpen, setSchemesMenuOpen] = useState(false)
  const [docPreviewUrl, setDocPreviewUrl] = useState<string | null>(null)
  const [docPreviewBlob, setDocPreviewBlob] = useState<Blob | null>(null)
  const [docPreviewTitle, setDocPreviewTitle] = useState('')
  const [docBusy, setDocBusy] = useState(false)
  const [docError, setDocError] = useState('')
  const [quickPdf, setQuickPdf] = useState<{ blob: Blob; title: string } | null>(null)
  const [photos, setPhotos] = useState<Photo[]>([])
  const [photoCaption, setPhotoCaption] = useState('')
  const [catalog, setCatalog] = useState<Material[]>([])
  const [clients, setClients] = useState<import('../types').Client[]>([])
  const [loading, setLoading] = useState(false)
  const [paramsOpen, setParamsOpen] = useState<boolean>(() => {
    try { return localStorage.getItem('alx_project_params_open') === '1' } catch { return false }
  })
  const [moreOpen, setMoreOpen] = useState(false)
  const toggleParams = () => {
    setParamsOpen(v => {
      try { localStorage.setItem('alx_project_params_open', v ? '0' : '1') } catch { /* ignore */ }
      return !v
    })
  }

  const [showAddRoom, setShowAddRoom] = useState(false)
  const [roomEdit, setRoomEdit] = useState<{ id: number; name: string; area: string } | null>(null)
  const [roomEditErr, setRoomEditErr] = useState('')
  const [newRoomName, setNewRoomName] = useState('')
  const [showAddPoint, setShowAddPoint] = useState(false)
  const [pointRoomId, setPointRoomId] = useState<number | null>(null)
  const [pointForm, setPointForm] = useState({
    type: 'outlet' as ConsumerType,
    name: 'Розетка',
    power_w: 350,
    quantity: 1,
    material_id: '',
    cable_type: '',
    cable_length_m: 8,
  })

  const [showAddPanel, setShowAddPanel] = useState(false)
  const [panelForm, setPanelForm] = useState({ material_id: '', quantity: 1 })
  const [showAddCons, setShowAddCons] = useState(false)
  const [consForm, setConsForm] = useState({ material_id: '', quantity: 1, item_group: 'consumable' })
  const [showAddWork, setShowAddWork] = useState(false)
  const [workForm, setWorkForm] = useState({ name: '', unit: 'шт', quantity: 1, unit_price: 0 })
  const [workCatalog, setWorkCatalog] = useState<WorkPrice[]>([])
  const [workCatalogId, setWorkCatalogId] = useState<number | ''>('')
  const [workCatalogQ, setWorkCatalogQ] = useState('')
  const [workRoomId, setWorkRoomId] = useState<number | null>(null)
  const [showAddMaterial, setShowAddMaterial] = useState(false)
  const [materialRoomId, setMaterialRoomId] = useState<number | null>(null)
  const [materialForm, setMaterialForm] = useState({ name: '', unit: 'шт', quantity: 1, unit_price: 0 })
  const [materialCatalogId, setMaterialCatalogId] = useState<number | ''>('')
  const [materialCatalogQ, setMaterialCatalogQ] = useState('')
  const [vatRate, setVatRate] = useState(0)

  const load = useCallback(async () => {
    if (!projectId) return
    try {
      const [p, ph] = await Promise.all([
        api.projects.get(projectId),
        api.photos.list(projectId).catch(() => [] as typeof photos),
      ])
      setProject(p)
      setPhotos(ph)
    } catch (e) {
      console.error(e)
      alert(e instanceof Error ? e.message : t('Не удалось открыть объект'))
    }
  }, [projectId])

  useEffect(() => { load() }, [load])
  useSyncReload(load, ['projects', 'tasks', 'chats', 'clients'])
  useEffect(() => {
    const closeMenus = () => {
      setDocsMenuOpen(false)
      setSchemesMenuOpen(false)
    }
    window.addEventListener('proworks:drawer-open', closeMenus)
    return () => window.removeEventListener('proworks:drawer-open', closeMenus)
  }, [])
  useEffect(() => {
    api.materials.list().then(setCatalog)
    api.clients.list().then(setClients)
    api.settings.get().then(s => {
      const v = Number(s.vat_rate || 0)
      setVatRate(v > 1 ? v / 100 : v)
    }).catch(() => setVatRate(0))
    if (canEdit || isManager) {
      api.auth.managers().then(setManagers).catch(() => setManagers([]))
    }
  }, [canEdit, isManager])

  useEffect(() => {
    if (!project?.rooms?.length) {
      setSelectedRoomId(null)
      return
    }
    if (selectedRoomId == null || !project.rooms.some(r => r.id === selectedRoomId)) {
      setSelectedRoomId(project.rooms[0].id)
    }
  }, [project, selectedRoomId])

  const cables = useMemo(
    () => catalog.filter(m => ['cable', 'lan_cable', 'fiber'].includes(m.product_type || '')),
    [catalog],
  )
  const cableTypeOptions = useMemo(() => {
    const presets = ['ВВГнг 3×1.5', 'ВВГнг 3×2.5', 'ВВГнг 3×4', 'ВВГнг 3×6', 'UTP cat.5e', 'UTP cat.6']
    return [...new Set([...cables.map(c => c.name).filter(Boolean), ...presets])]
  }, [cables])
  const panelMats = useMemo(() => catalog.filter(m => PANEL_TYPES.has(m.product_type || '')), [catalog])
  const consMats = useMemo(() => catalog.filter(m => CONSUMABLE_TYPES.has(m.product_type || '')), [catalog])
  const terminalMats = useMemo(() => catalog.filter(m => TERMINAL_TYPES.has(m.product_type || '')), [catalog])

  const isNet = project?.discipline === 'network'
  const pointTypes = isNet ? NET_POINT_TYPES : POINT_TYPES
  const calcSections = CALC_SECTIONS
  const equipmentItems = (project?.estimate_items || []).filter(i => i.category === 'material_network' || i.category === 'material_security')
  const estimate = project?.estimate_items || []
  const sections = useMemo(() => {
    const order = ['material_points', 'material_cable', 'material_panel', 'material_network', 'material_security', 'material_consumables', 'material_terminals', 'material', 'work']
    const map = new Map<string, EstimateItem[]>()
    for (const item of estimate) {
      const list = map.get(item.category) || []
      list.push(item)
      map.set(item.category, list)
    }
    return order.filter(k => map.has(k)).map(k => ({ key: k, items: map.get(k)! }))
  }, [estimate])

  const materialsForType = (type: ConsumerType) => {
    const allowed = CONSUMER_TO_PRODUCT[type] || []
    return catalog.filter(m => allowed.includes(m.product_type || ''))
  }

  const workTotal = estimate.filter(i => i.category === 'work').reduce((s, i) => s + lineTotal(i), 0)
  const matTotal = estimate.filter(i => i.category.startsWith('material')).reduce((s, i) => s + lineTotal(i), 0)
  const grandTotal = workTotal + matTotal
  const vatAmount = Math.round(grandTotal * vatRate * 100) / 100
  const totalWithVat = Math.round((grandTotal + vatAmount) * 100) / 100
  const vatPctLabel = vatRate > 0
    ? (Math.abs(vatRate * 100 - Math.round(vatRate * 100)) < 1e-6
      ? String(Math.round(vatRate * 100))
      : String(Math.round(vatRate * 1000) / 10))
    : ''
  const displayTotal = vatRate > 0 ? totalWithVat : grandTotal
  const totalCable = (project?.cable_lines || []).reduce((s, l) => s + l.length_m, 0)
  const consumables = project?.consumables || []
  const generalCons = consumables.filter(c => (c.item_group || 'consumable') !== 'terminal')
  const terminalCons = consumables.filter(c => c.item_group === 'terminal')

  const recalc = async () => {
    setLoading(true)
    try {
      const p = await api.projects.recalculate(projectId)
      setProject(p)
    } finally {
      setLoading(false)
    }
  }

  const openAddPoint = (roomId: number, type: ConsumerType = 'outlet') => {
    const def = CONSUMER_DEFAULTS[type]
    const mats = materialsForType(type)
    setPointRoomId(roomId)
    setPointForm({
      type,
      name: def.name,
      power_w: def.power_w,
      quantity: 1,
      material_id: mats[0] ? String(mats[0].id) : '',
      cable_type: cables[0]?.name || '',
      cable_length_m: def.cable_length_m,
    })
    setShowAddPoint(true)
  }

  const submitPoint = async () => {
    if (!pointRoomId) return
    const mat = catalog.find(m => m.id === Number(pointForm.material_id))
    await api.projects.addConsumer(projectId, pointRoomId, {
      type: pointForm.type,
      name: mat ? mat.name : pointForm.name,
      power_w: pointForm.power_w,
      quantity: pointForm.quantity,
      material_id: pointForm.material_id ? Number(pointForm.material_id) : null,
      cable_type: pointForm.cable_type || null,
      cable_length_m: pointForm.cable_length_m,
    })
    setShowAddPoint(false)
    load()
  }

  const submitRoom = async () => {
    if (!newRoomName.trim()) return
    const p = await api.projects.addRoom(projectId, { name: newRoomName.trim() })
    setProject(p)
    const created = p.rooms.find(r => r.name === newRoomName.trim())
    if (created) setSelectedRoomId(created.id)
    else if (p.rooms.length) setSelectedRoomId(p.rooms[p.rooms.length - 1].id)
    setShowAddRoom(false)
    setNewRoomName('')
  }

  const deleteRoom = async (roomId: number, name: string) => {
    const fromPlan = project?.rooms.find(r => r.id === roomId)?.plan_id
    if (!confirm(fromPlan
      ? t('Удалить комнату «{v0}» и все её точки? Она удалится и с плана.', { v0: name })
      : t('Удалить комнату «{v0}» и все точки?', { v0: name }))) return
    const p = await api.projects.deleteRoom(projectId, roomId)
    setProject(p)
    if (selectedRoomId === roomId) {
      setSelectedRoomId(p.rooms[0]?.id ?? null)
    }
  }

  const roomLoadKw = (room: Project['rooms'][number]) =>
    room.consumers.reduce((s, c) => s + (c.power_w * c.quantity) / 1000, 0)

  const roomPointsCount = (room: Project['rooms'][number]) =>
    room.consumers.reduce((s, c) => s + c.quantity, 0)

  const patchConsumer = async (consumerId: number, data: Record<string, unknown>) => {
    const p = await api.projects.updateConsumer(projectId, consumerId, data)
    setProject(p)
  }

  const submitPanel = async () => {
    await api.projects.addPanelItem(projectId, {
      material_id: Number(panelForm.material_id),
      quantity: panelForm.quantity,
    })
    setShowAddPanel(false)
    load()
  }

  const submitCons = async () => {
    await api.projects.addConsumable(projectId, {
      material_id: Number(consForm.material_id),
      quantity: consForm.quantity,
      item_group: consForm.item_group || 'consumable',
    })
    setShowAddCons(false)
    load()
  }

  const openAddWork = (roomId: number | null = null) => {
    setWorkForm({ name: '', unit: 'шт', quantity: 1, unit_price: 0 })
    setWorkCatalogId('')
    setWorkCatalogQ('')
    setWorkRoomId(roomId)
    setShowAddWork(true)
    api.works.list().then(setWorkCatalog).catch(() => setWorkCatalog([]))
  }

  const pickWorkFromCatalog = (id: number | '') => {
    setWorkCatalogId(id)
    if (id === '') return
    const w = workCatalog.find(x => x.id === id)
    if (!w) return
    setWorkForm(f => ({
      ...f,
      name: w.name,
      unit: w.unit || 'шт',
      unit_price: w.price,
    }))
  }

  const filteredWorkCatalog = useMemo(() => {
    const q = workCatalogQ.trim().toLowerCase()
    if (!q) return workCatalog
    return workCatalog.filter(w =>
      `${w.section} ${w.name}`.toLowerCase().includes(q)
    )
  }, [workCatalog, workCatalogQ])

  const submitWork = async () => {
    if (!workForm.name.trim()) return
    await api.projects.addEstimateItem(projectId, {
      category: 'work',
      name: workForm.name.trim(),
      unit: workForm.unit || 'шт',
      quantity: workForm.quantity,
      unit_price: workForm.unit_price,
      room_id: workRoomId,
    })
    setShowAddWork(false)
    setWorkForm({ name: '', unit: 'шт', quantity: 1, unit_price: 0 })
    setWorkCatalogId('')
    setWorkRoomId(null)
    load()
  }

  const openAddRoomMaterial = (roomId: number) => {
    setMaterialForm({ name: '', unit: 'шт', quantity: 1, unit_price: 0 })
    setMaterialCatalogId('')
    setMaterialCatalogQ('')
    setMaterialRoomId(roomId)
    setShowAddMaterial(true)
  }

  const pickMaterialFromCatalog = (id: number | '') => {
    setMaterialCatalogId(id)
    if (id === '') return
    const m = catalog.find(x => x.id === id)
    if (!m) return
    const price = project?.tier === 'premium' ? m.price_premium : project?.tier === 'budget' ? m.price_budget : m.price_standard
    setMaterialForm(f => ({ ...f, name: m.name, unit: m.unit || 'шт', unit_price: price }))
  }

  const filteredMaterialCatalog = useMemo(() => {
    const q = materialCatalogQ.trim().toLowerCase()
    if (!q) return catalog
    return catalog.filter(m => m.name.toLowerCase().includes(q))
  }, [catalog, materialCatalogQ])

  const submitRoomMaterial = async () => {
    if (!materialForm.name.trim()) return
    await api.projects.addEstimateItem(projectId, {
      category: 'material',
      name: materialForm.name.trim(),
      unit: materialForm.unit || 'шт',
      quantity: materialForm.quantity,
      unit_price: materialForm.unit_price,
      room_id: materialRoomId,
    })
    setShowAddMaterial(false)
    setMaterialForm({ name: '', unit: 'шт', quantity: 1, unit_price: 0 })
    setMaterialCatalogId('')
    setMaterialRoomId(null)
    load()
  }

  const resetWorksAuto = async () => {
    if (!confirm(t('Вернуть автоматический расчёт работ по точкам и кабелю? Ручные правки будут заменены.'))) return
    await api.projects.update(projectId, { works_auto: true })
    await api.projects.recalculate(projectId)
    load()
  }

  const genDoc = async (type: string) => {
    if (isNativeApp()) {
      setDocBusy(true)
      setDocError('')
      try {
        const doc = await api.projects.previewDoc(projectId, type)
        setQuickPdf({ blob: doc.blob, title: doc.title })
        URL.revokeObjectURL(doc.blobUrl)
      } catch (e) {
        const msg = e instanceof Error ? e.message : t('Не удалось открыть документ')
        setDocError(msg)
        alert(msg)
      } finally {
        setDocBusy(false)
      }
      return
    }
    const doc = await api.projects.generateDoc(projectId, type)
    await api.projects.downloadDoc(doc.url, `${type}_${projectId}.pdf`)
  }

  const loadDocPreview = useCallback(async (type: DocSection) => {
    if (!projectId) return
    setDocBusy(true)
    setDocError('')
    try {
      setDocPreviewUrl(prev => {
        if (prev) URL.revokeObjectURL(prev)
        return null
      })
      setDocPreviewBlob(null)
      const doc = await api.projects.previewDoc(projectId, type)
      setDocPreviewTitle(doc.title)
      setGostInfo(type === 'gost_set' || type === 'gost_set_ss' ? doc : null)
      if (isNativeApp()) {
        setDocPreviewBlob(doc.blob)
        return
      }
      setDocPreviewUrl(doc.blobUrl)
    } catch (e) {
      setDocError(e instanceof Error ? e.message : t('Не удалось сформировать документ'))
    } finally {
      setDocBusy(false)
    }
  }, [projectId])

  useEffect(() => {
    if (mainTab !== 'docs' && mainTab !== 'schemes') return
    if (docSection === 'racks') return
    if (isNativeApp()) {
      setDocPreviewUrl(prev => {
        if (prev) URL.revokeObjectURL(prev)
        return null
      })
      setDocPreviewBlob(null)
      setDocError('')
      loadDocPreview(docSection)
      return
    }
    loadDocPreview(docSection)
  }, [mainTab, docSection, loadDocPreview])

  useEffect(() => () => {
    if (docPreviewUrl) URL.revokeObjectURL(docPreviewUrl)
  }, [docPreviewUrl])

  if (!project) return <div className="empty">{t('Загрузка...')}</div>

  const printPreview = () => {
    if (!docPreviewUrl) return
    const w = window.open(docPreviewUrl)
    w?.addEventListener('load', () => w.print())
  }

  const downloadPreview = async () => {
    await genDoc(docSection)
  }

  const downloadGostDxf = async () => {
    if (!gostInfo?.dxf_url) return
    const name = decodeURIComponent(gostInfo.dxf_url.split('/').pop() || `gost_${projectId}.dxf`)
    await api.projects.downloadDoc(gostInfo.dxf_url, name)
  }

  const workItems = estimate.filter(i => i.category === 'work' && !(i.name || '').includes('Амортизация'))
  const visibleDocs = isEmployee ? [] : DOC_COMMERCIAL
  // Слаботочный объект: всё (шкафы, кроссировка, кабельный журнал, спецификация) уже есть в РД сетей связи —
  // отдельные схема щита / кабельный журнал / РД ЭОМ там лишние; в электрике они остаются дополнением
  const NET_SCHEMES = new Set<DocSection>(['gost_set_ss', 'racks'])
  const docSchemesAll = isNet ? DOC_SCHEMES.filter(d => NET_SCHEMES.has(d.id)) : DOC_SCHEMES
  const visibleSchemes = isEmployee
    ? docSchemesAll.filter(d => EMPLOYEE_SCHEME_IDS.has(d.id))
    : docSchemesAll
  const allDocMeta = [...DOC_COMMERCIAL, ...DOC_SCHEMES]
  const docMeta = allDocMeta.find(s => s.id === docSection)
  const docLabel = docMeta?.label || t('Документ')
  const docTabLabel = native ? (docMeta?.short || docLabel) : docLabel
  const schemeMeta = visibleSchemes.find(s => s.id === docSection)
  const schemeTabLabel = native
    ? (schemeMeta?.short || t('Схемы'))
    : (schemeMeta?.label || t('Схемы'))

  const openAccess = async () => {
    const [emps, acc] = await Promise.all([
      api.auth.employees(),
      api.projects.listAccess(projectId),
    ])
    setEmployees(emps)
    setAccessIds(acc.map(a => a.user_id))
    setAccessOpen(true)
  }

  const saveAccess = async () => {
    setAccessSaving(true)
    try {
      await api.projects.setAccess(projectId, accessIds)
      setAccessOpen(false)
    } finally {
      setAccessSaving(false)
    }
  }

  const submitReview = async () => {
    if (!confirm(t('Сдать объект на проверку менеджеру? После этого статус станет «На проверке».'))) return
    setSubmitBusy(true)
    try {
      const p = await api.projects.submitReview(projectId)
      setProject(p)
      alert(t('Отправлено. Менеджер получил сообщение о проверке.'))
    } catch (e) {
      const msg = e instanceof Error ? e.message : t('Не удалось сдать на проверку')
      alert(msg)
      if (msg.startsWith('Фотоотчёт')) setMainTab('report')
    } finally {
      setSubmitBusy(false)
    }
  }

  const deleteProject = async () => {
    if (!project || !confirm(t('Удалить объект «{v0}»?', { v0: project.name }))) return
    try {
      await api.projects.delete(projectId)
      navigate('/projects')
    } catch (e) {
      alert(e instanceof Error ? e.message : t('Не удалось удалить'))
    }
  }

  const markSigned = async () => {
    try {
      setProject(await api.projects.markDocsSigned(projectId))
    } catch (err) {
      alert(err instanceof Error ? err.message : t('Не удалось отметить'))
    }
  }

  const changeStatus = async (next: string, el?: HTMLSelectElement) => {
    if (!project) return
    try {
      setProject(await api.projects.update(projectId, { status: next }))
    } catch (err) {
      alert(err instanceof Error ? err.message : t('Не удалось сменить статус'))
      if (el) el.value = project.status
    }
  }

  const goCalc = (section: CalcSection) => {
    setMainTab('calc')
    setCalcSection(section)
    setDocsMenuOpen(false)
    setSchemesMenuOpen(false)
  }

  const goDoc = (section: DocSection) => {
    setMainTab('docs')
    setDocSection(section)
    setDocsMenuOpen(false)
    setSchemesMenuOpen(false)
  }

  const goScheme = (section: DocSection) => {
    setMainTab('schemes')
    setDocSection(section)
    setDocsMenuOpen(false)
    setSchemesMenuOpen(false)
  }

  return (
    <div>
      <div className="project-header">
        <div className="project-header-top">
          <Link to="/projects" className="project-back">{t('← Объекты')}</Link>
        </div>

        <div className="project-header-main">
          <div className="project-header-info">
            <h1 className="page-title" style={{ margin: 0 }}>{project.name}</h1>
            <div className="project-meta">
              <span>{project.address || t('Адрес не указан')}</span>
              <span>{fmtPower(project.total_load_kw)}</span>
              {project.client && <span>{project.client.name}</span>}
              {project.client?.phone && <span>{project.client.phone}</span>}
              {isEmployee && project.client?.address && <span>{project.client.address}</span>}
              {project.manager_name && <span>{t('менеджер:')} {project.manager_name}</span>}
              {project.include_amortization && canEdit && <span>{t('амортизация 5%')}</span>}
              {isEmployee && <span>{tk('readOnly')}</span>}
            </div>
            {project.lat != null && project.lng != null && (
              <div className="project-geo">
                <span className="project-geo-coords">{project.lat}, {project.lng}</span>
                <a
                  href={`https://yandex.ru/maps/?pt=${project.lng},${project.lat}&z=17&l=map`}
                  target="_blank"
                  rel="noreferrer"
                >{t('Яндекс.Карты')}</a>
                <a
                  href={`https://www.google.com/maps?q=${project.lat},${project.lng}`}
                  target="_blank"
                  rel="noreferrer"
                >Google Maps</a>
              </div>
            )}
          </div>

          <div className="project-header-actions">
            {isEmployee && project.status !== 'review' && project.status !== 'completed' && project.status !== 'archived' && (
              <button type="button" className="btn btn-primary" disabled={submitBusy} onClick={submitReview}>
                {submitBusy ? '…' : t('Сдать на проверку')}
              </button>
            )}
            {isEmployee && project.status === 'review' && (
              <span className="status-badge status-review">{t('На проверке у менеджера')}</span>
            )}
            {native && isManager && (
              <button type="button" className="btn btn-secondary" onClick={openAccess}>{t('Состав бригады')}</button>
            )}
            {!canEdit && (
              <span className={`status-badge status-${project.status}`}>{STATUS_LABELS[project.status]} · {TIER_LABELS[project.tier]}</span>
            )}
            {!native && canEdit && (
              <>
                <select
                  className="project-status-select"
                  aria-label={t('Статус')}
                  value={project.status}
                  onChange={e => changeStatus(e.target.value, e.target)}
                >
                  {Object.entries(STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
                <button className="btn btn-secondary" onClick={recalc} disabled={loading}>
                  {loading ? '…' : t('↻ Пересчитать')}
                </button>
                <button
                  type="button"
                  className={`btn btn-secondary${paramsOpen ? ' is-active' : ''}`}
                  aria-expanded={paramsOpen}
                  onClick={toggleParams}
                >
                  {t('Параметры')} {paramsOpen ? '▴' : '▾'}
                </button>
                <div className="more-menu">
                  <button
                    type="button"
                    className="btn btn-secondary btn-icon-only"
                    aria-label={t('Ещё')}
                    aria-expanded={moreOpen}
                    onClick={() => setMoreOpen(v => !v)}
                  >⋯</button>
                  {moreOpen && (
                    <>
                      <button type="button" className="more-menu-backdrop" aria-label={t('Закрыть')} onClick={() => setMoreOpen(false)} />
                      <div className="more-menu-list" role="menu">
                        {isManager && (
                          <button type="button" role="menuitem" onClick={() => { setMoreOpen(false); openAccess() }}>{t('Состав бригады')}</button>
                        )}
                        {!project.docs_signed_at && (
                          <button type="button" role="menuitem" title={t('Временно до мобильной подписи')} onClick={() => { setMoreOpen(false); markSigned() }}>
                            {t('Отметить документы подписанными')}
                          </button>
                        )}
                        <button type="button" role="menuitem" className="danger" onClick={() => { setMoreOpen(false); deleteProject() }}>
                          {t('Удалить объект')}
                        </button>
                      </div>
                    </>
                  )}
                </div>
              </>
            )}
          </div>
        </div>

        {canEdit && (native || paramsOpen) && (
          <div className="project-header-controls">
            <div className="project-control">
              <label>{t('Клиент')}</label>
              <select
                value={project.client_id ?? ''}
                onChange={async e => {
                  const v = e.target.value
                  const p = await api.projects.update(projectId, { client_id: v ? Number(v) : null })
                  setProject(p)
                }}
              >
                <option value="">{t('Без клиента')}</option>
                {clients.map(c => (
                  <option key={c.id} value={c.id}>{c.name}{c.phone ? ` · ${c.phone}` : ''}</option>
                ))}
              </select>
            </div>
            <div className="project-control">
              <label>{t('Менеджер')}</label>
              <select
                value={project.manager_id ?? ''}
                onChange={async e => {
                  const v = e.target.value
                  const p = await api.projects.update(projectId, { manager_id: v ? Number(v) : null })
                  setProject(p)
                }}
              >
                <option value="">{t('Без менеджера')}</option>
                {managers.map(m => (
                  <option key={m.id} value={m.id}>{m.full_name || m.username}</option>
                ))}
              </select>
            </div>
            <div className="project-control">
              <label>{t('Уровень')}</label>
              <select value={project.tier} onChange={async e => setProject(await api.projects.update(projectId, { tier: e.target.value }))}>
                {Object.entries(TIER_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </div>
            {native && (
            <div className="project-control">
              <label>{t('Статус')}</label>
              <select
                value={project.status}
                onChange={async e => {
                  const next = e.target.value
                  try {
                    setProject(await api.projects.update(projectId, { status: next }))
                  } catch (err) {
                    alert(err instanceof Error ? err.message : t('Не удалось сменить статус'))
                    e.target.value = project.status
                  }
                }}
              >
                {Object.entries(STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </div>
            )}
            {native && !project.docs_signed_at && (
              <div className="project-control" style={{ minWidth: 200 }}>
                <label>{t('Документы')}</label>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  style={{ width: '100%' }}
                  title={t('Временно до мобильной подписи')}
                  onClick={async () => {
                    try {
                      setProject(await api.projects.markDocsSigned(projectId))
                    } catch (err) {
                      alert(err instanceof Error ? err.message : t('Не удалось отметить'))
                    }
                  }}
                >
                  {t('Отметить подписанными')}
                </button>
              </div>
            )}
            {project.docs_signed_at && (
              <div className="project-control">
                <label>{t('Документы')}</label>
                <span style={{ fontSize: 13, color: 'var(--green)' }}>{t('Подписаны')}</span>
              </div>
            )}
            <div className="project-control">
              <label>{t('Амортизация')}</label>
              <select
                value={project.include_amortization ? '1' : '0'}
                onChange={async e => {
                  const p = await api.projects.update(projectId, { include_amortization: e.target.value === '1' })
                  setProject(p)
                }}
              >
                <option value="0">{t('Нет')}</option>
                <option value="1">{t('Да (+5%)')}</option>
              </select>
            </div>
            {native && (
            <div className="project-control-actions">
              <button className="btn btn-secondary" onClick={recalc} disabled={loading}>
                {loading ? '...' : t('↻ Пересчитать')}
              </button>
              <button
                className="btn btn-danger"
                onClick={async () => {
                  if (!confirm(t('Удалить объект «{v0}»?', { v0: project.name }))) return
                  try {
                    await api.projects.delete(projectId)
                    navigate('/projects')
                  } catch (e) {
                    alert(e instanceof Error ? e.message : t('Не удалось удалить'))
                  }
                }}
              >{t('Удалить')}</button>
            </div>
            )}
          </div>
        )}
      </div>

      {!isEmployee && (!native || !(mainTab === 'calc' && calcSection === 'rooms')) && (
      <div className="stats-grid" style={{ marginBottom: 24 }}>
        <div className="stat-card">
          <div className="stat-label">{vatRate > 0 ? t('Итого с НДС') : t('Итого смета')}</div>
          <div className="stat-value">{fmtMoney(displayTotal)}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{t('Работы')}</div>
          <div className="stat-value">{fmtMoney(workTotal)}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{t('Материалы')}</div>
          <div className="stat-value">{fmtMoney(matTotal)}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{vatRate > 0 ? t('НДС {v0}%', { v0: vatPctLabel }) : t('Уровень')}</div>
          <div className={vatRate > 0 ? 'stat-value' : `stat-value tier-${project.tier}`} style={vatRate > 0 ? undefined : { fontSize: '1.2rem' }}>
            {vatRate > 0 ? fmtMoney(vatAmount) : TIER_LABELS[project.tier]}
          </div>
        </div>
      </div>
      )}
      {isEmployee && (!native || !(mainTab === 'calc' && calcSection === 'rooms')) && (
      <div className="stats-grid" style={{ marginBottom: 24 }}>
        <div className="stat-card">
          <div className="stat-label">{t('Комнаты')}</div>
          <div className="stat-value">{project.rooms.length}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{t('Точки')}</div>
          <div className="stat-value">{project.rooms.reduce((s, r) => s + r.consumers.length, 0)}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{t('Кабель')}</div>
          <div className="stat-value">{fmtNum(totalCable)} {t('м')}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">{t('Статус')}</div>
          <div className="stat-value" style={{ fontSize: '1.1rem' }}>{STATUS_LABELS[project.status]}</div>
        </div>
      </div>
      )}

      {native ? (
      <div className="tabs">
        {native ? (
        <button
          type="button"
          className={`tab${mainTab === 'calc' ? ' active' : ''}`}
          onClick={() => {
            setMainTab('calc')
            setCalcSection('rooms')
            setDocsMenuOpen(false)
            setSchemesMenuOpen(false)
          }}
        >
          {t('Комнаты')}
        </button>
        ) : (
          calcSections.map(sec => (
            <button
              key={sec.id}
              type="button"
              className={`tab${mainTab === 'calc' && calcSection === sec.id ? ' active' : ''}`}
              onClick={() => goCalc(sec.id)}
            >
              {sec.label}
              <span className="tab-count">
                {sec.id === 'rooms' ? project.rooms.length : ''}
                {sec.id === 'works' ? workItems.length : ''}
              </span>
            </button>
          ))
        )}
        {!isEmployee && (
          <button
            type="button"
            className={`tab${mainTab === 'estimate' ? ' active' : ''}`}
            onClick={() => {
              setMainTab('estimate')
              setDocsMenuOpen(false)
              setSchemesMenuOpen(false)
            }}
          >
            {t('Смета')}
          </button>
        )}
        <button
          type="button"
          className={`tab${mainTab === 'photos' ? ' active' : ''}`}
          onClick={() => {
            setMainTab('photos')
            setDocsMenuOpen(false)
            setSchemesMenuOpen(false)
          }}
        >
          {native ? t('Фото с объекта ({v0})', { v0: photos.length }) : <>{t('Фото с объекта')}<span className="tab-count">{photos.length}</span></>}
        </button>
        <button
          type="button"
          className={`tab${mainTab === 'report' ? ' active' : ''}`}
          onClick={() => { setMainTab('report'); setDocsMenuOpen(false); setSchemesMenuOpen(false) }}
        >
          {t('Фотоотчёт')}
        </button>
        {!isEmployee && (
          <div className="tab-dropdown">
            <button
              type="button"
              className={`tab${mainTab === 'docs' ? ' active' : ''}`}
              onClick={() => {
                if (mainTab === 'docs') setDocsMenuOpen(o => !o)
                else {
                  setMainTab('docs')
                  if (!DOC_COMMERCIAL.some(d => d.id === docSection)) setDocSection('proposal')
                  setDocsMenuOpen(true)
                }
                setSchemesMenuOpen(false)
              }}
            >
              {native ? t('Док. · {v0} ▾', { v0: docTabLabel }) : t('Документы ▾')}
            </button>
            {docsMenuOpen && mainTab === 'docs' && (
              <div className="tab-menu">
                {visibleDocs.map(s => (
                  <button
                    key={s.id}
                    type="button"
                    className={`tab-menu-item${docSection === s.id ? ' active' : ''}`}
                    onClick={() => goDoc(s.id)}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        <div className="tab-dropdown">
          <button
            type="button"
            className={`tab${mainTab === 'schemes' ? ' active' : ''}`}
            onClick={() => {
              if (mainTab === 'schemes') setSchemesMenuOpen(o => !o)
              else {
                setMainTab('schemes')
                if (!visibleSchemes.some(d => d.id === docSection)) setDocSection(visibleSchemes[0]?.id ?? 'panel_scheme')
                setSchemesMenuOpen(true)
              }
              setDocsMenuOpen(false)
            }}
          >
            {native ? t('Схемы · {v0} ▾', { v0: schemeTabLabel }) : t('Схемы ▾')}
          </button>
          {schemesMenuOpen && mainTab === 'schemes' && (
            <div className="tab-menu">
              {visibleSchemes.map(s => (
                <button
                  key={s.id}
                  type="button"
                  className={`tab-menu-item${docSection === s.id ? ' active' : ''}`}
                  onClick={() => goScheme(s.id)}
                >
                  {s.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
      ) : (
      <div className="tabs">
        <button type="button" className={`tab${mainTab === 'calc' && calcSection === 'plan' ? ' active' : ''}`} onClick={() => goCalc('plan')}>
          {t('План')}
        </button>
        <button type="button" className={`tab${mainTab === 'calc' && calcSection === 'rooms' ? ' active' : ''}`} onClick={() => goCalc('rooms')}>
          {t('Комнаты')}<span className="tab-count">{project.rooms.length}</span>
        </button>
        <button type="button" className={`tab${mainTab === 'calc' && calcSection === 'materials' ? ' active' : ''}`} onClick={() => goCalc('materials')}>
          {t('Материалы')}
        </button>
        <button type="button" className={`tab${mainTab === 'calc' && calcSection === 'works' ? ' active' : ''}`} onClick={() => goCalc('works')}>
          {t('Работы')}<span className="tab-count">{workItems.length}</span>
        </button>
        <button type="button" className={`tab${mainTab === 'report' ? ' active' : ''}`}
          onClick={() => { setMainTab('report'); setDocsMenuOpen(false); setSchemesMenuOpen(false) }}>
          {t('Фотоотчёт')}
        </button>
        <div className="tab-dropdown">
          <button
            type="button"
            className={`tab${mainTab === 'docs' || mainTab === 'photos' ? ' active' : ''}`}
            onClick={() => {
              if (mainTab === 'docs' || mainTab === 'photos') setDocsMenuOpen(o => !o)
              else {
                setMainTab('docs')
                if (!DOC_COMMERCIAL.some(d => d.id === docSection)) setDocSection('proposal')
                setDocsMenuOpen(true)
              }
              setSchemesMenuOpen(false)
            }}
          >
            {t('Документы ▾')}
          </button>
          {docsMenuOpen && (mainTab === 'docs' || mainTab === 'photos') && (
            <div className="tab-menu">
              {visibleDocs.map(s => (
                <button
                  key={s.id}
                  type="button"
                  className={`tab-menu-item${mainTab === 'docs' && docSection === s.id ? ' active' : ''}`}
                  onClick={() => goDoc(s.id)}
                >
                  {s.label}
                </button>
              ))}
              <div className="tab-menu-sep" />
              <button
                type="button"
                className={`tab-menu-item${mainTab === 'photos' ? ' active' : ''}`}
                onClick={() => { setMainTab('photos'); setDocsMenuOpen(false) }}
              >
                {t('Фото с объекта')}<span className="tab-count">{photos.length}</span>
              </button>
            </div>
          )}
        </div>
        <button
          type="button"
          className={`tab${mainTab === 'estimate' ? ' active' : ''}`}
          onClick={() => { setMainTab('estimate'); setDocsMenuOpen(false); setSchemesMenuOpen(false) }}
        >
          {t('Смета')}
        </button>
        <div className="tab-dropdown">
          <button
            type="button"
            className={`tab${mainTab === 'schemes' ? ' active' : ''}`}
            onClick={() => {
              if (mainTab === 'schemes') setSchemesMenuOpen(o => !o)
              else {
                setMainTab('schemes')
                if (!visibleSchemes.some(d => d.id === docSection)) setDocSection('panel_scheme')
                setSchemesMenuOpen(true)
              }
              setDocsMenuOpen(false)
            }}
          >
            {t('Схемы ▾')}
          </button>
          {schemesMenuOpen && mainTab === 'schemes' && (
            <div className="tab-menu">
              {visibleSchemes.map(s => (
                <button
                  key={s.id}
                  type="button"
                  className={`tab-menu-item${docSection === s.id ? ' active' : ''}`}
                  onClick={() => goScheme(s.id)}
                >
                  {s.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
      )}

      {native && mainTab === 'calc' && (
        <div className="project-subtabs">
          {calcSections.map(s => (
            <button
              key={s.id}
              type="button"
              className={`btn btn-sm ${calcSection === s.id ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => goCalc(s.id)}
            >
              {s.label}
              {s.id === 'rooms' ? ` (${project.rooms.length})` : ''}
              {s.id === 'works' ? ` (${workItems.length})` : ''}
            </button>
          ))}
        </div>
      )}

      {mainTab === 'calc' && calcSection === 'plan' && (
        <Suspense fallback={<div className="empty" style={{ border: 'none' }}>{t('Загрузка редактора плана…')}</div>}>
          <PlanEditor projectId={projectId} canEdit={canEdit} discipline={project.discipline} onSynced={() => { void load() }} />
        </Suspense>
      )}

      {mainTab === 'report' && (
        <Suspense fallback={<div className="empty" style={{ border: 'none' }}>{t('Загрузка фотоотчёта…')}</div>}>
          <PhotoReport projectId={projectId} projectName={project.name} status={project.status}
            canReview={canEdit} userId={user?.id ?? null} discipline={project.discipline}
            onProjectChanged={() => { void load() }} />
        </Suspense>
      )}

      {mainTab === 'calc' && calcSection === 'rooms' && (() => {
        const selectedRoom = project.rooms.find(r => r.id === selectedRoomId) || null
        const totalPoints = project.rooms.reduce((s, r) => s + roomPointsCount(r), 0)
        const totalLoad = project.rooms.reduce((s, r) => s + roomLoadKw(r), 0)
        const selectedLoad = selectedRoom ? roomLoadKw(selectedRoom) : 0
        const cableSnippet = [...(project.cable_lines || [])]
          .sort((a, b) => (a.mark_no ?? 9999) - (b.mark_no ?? 9999))
          .slice(0, 5)
        // Корпус щита — это вместимость, а не занятые модули: в сумму не входит (как и в схеме щита).
        const panelModulesUsed = project.panel_items.reduce((s, p) => (p.category === 'Корпус' ? s : s + (p.modules || 0) * (p.quantity || 1)), 0)

        return (
          <>
            {native && (
            <div className="calc-topbar">
              <div className="calc-topbar-title">{t('Объект —')} {project.name}</div>
              <div className="calc-topbar-meta">
                {fmtPower(project.total_load_kw || totalLoad)} · {pointsWord(totalPoints)} · {project.rooms.length} {t('пом.')}
              </div>
            </div>
            )}
          <div className="calc-workspace">
            <aside className="calc-rooms-rail">
              <div className="calc-rail-head">
                <span>{t('Помещения')}</span>
                {canEdit && (
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowAddRoom(true)}>{t('+ Комната')}</button>
                )}
              </div>
              <div className="calc-rooms-list">
                {project.rooms.length === 0 && (
                  <div className="empty" style={{ margin: 8, padding: 20, border: 'none' }}>{t('Нет комнат')}</div>
                )}
                {project.rooms.map(room => (
                  <button
                    key={room.id}
                    type="button"
                    className={`calc-room-item${selectedRoomId === room.id ? ' active' : ''}`}
                    onClick={() => setSelectedRoomId(room.id)}
                  >
                    <div className="calc-room-item-name">{room.name}</div>
                    <div className="calc-room-item-meta">
                      <span>{pointsWord(roomPointsCount(room))}</span>
                      <span>{fmtPower(roomLoadKw(room))}</span>
                      {room.plan_id && <span className="calc-room-plan-tag" title={t('Помещение нарисовано на плане: форма и расположение точек правятся во вкладке «План»')}>{t('на плане')}</span>}
                    </div>
                  </button>
                ))}
              </div>
              <div className="calc-rooms-footer">
                <div>{t('Всего точек:')} <strong style={{ color: 'var(--text)' }}>{totalPoints}</strong></div>
                <div>{t('Общая нагрузка:')} <strong style={{ color: 'var(--text)' }}>{fmtPower(totalLoad)}</strong></div>
              </div>
            </aside>

            <section className="calc-center-pane">
              <div className="calc-center-toolbar">
                <div className="calc-room-head">
                  <div className="calc-center-toolbar-title">
                    {selectedRoom ? selectedRoom.name : t('Помещение не выбрано')}
                    {selectedRoom?.area_m2 ? <span className="calc-room-area">{fmtNum(selectedRoom.area_m2)} {t('м²')}</span> : null}
                  </div>
                  {selectedRoom && canEdit && (
                    <div className="calc-room-head-actions">
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setRoomEdit({ id: selectedRoom.id, name: selectedRoom.name, area: selectedRoom.area_m2 ? String(selectedRoom.area_m2) : '' })}>
                        {t('Переименовать')}
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost-danger btn-sm"
                        onClick={() => deleteRoom(selectedRoom.id, selectedRoom.name)}
                      >
                        {t('Удалить')}
                      </button>
                    </div>
                  )}
                </div>
                {selectedRoom && canEdit && (
                  <div className="calc-center-toolbar-actions">
                    <span className="calc-add-label">{t('Добавить:')}</span>
                    <div className="calc-center-toolbar-add">
                      {pointTypes.map(tt => (
                        <button
                          key={tt}
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => openAddPoint(selectedRoom.id, tt)}
                        >
                          + {CONSUMER_LABELS[tt]}
                        </button>
                      ))}
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => openAddRoomMaterial(selectedRoom.id)}>
                        {t('+ Материал')}
                      </button>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => openAddWork(selectedRoom.id)}>
                        {t('+ Работа')}
                      </button>
                    </div>
                  </div>
                )}
              </div>
              <div className="calc-center-body">
                {!selectedRoom && (
                  <div className="empty" style={{ margin: 12, border: 'none' }}>
                    {project.rooms.length === 0 ? t('Добавьте комнату') : t('Выберите помещение')}
                  </div>
                )}
                {selectedRoom && (
                  <>
                    {native ? (
                    <div className={native ? 'table-wrap' : undefined}>
                    <table className={native ? 'table-min' : undefined}>
                      <thead>
                        <tr>
                          <th>{t('Тип')}</th>
                          <th>{t('Изделие')}</th>
                          <th>{t('Вт')}</th>
                          <th>{t('Кол-во')}</th>
                          <th className={native ? 'col-hide-native' : undefined}>{t('Кабель')}</th>
                          <th>{t('Кабель, м')}</th>
                          <th className={native ? 'col-hide-native' : undefined}>{t('Итого м')}</th>
                          <th>{t('кВт')}</th>
                          {canEdit && <th className={native ? 'col-actions' : undefined}></th>}
                        </tr>
                      </thead>
                      <tbody>
                        {selectedRoom.consumers.map(c => (
                          <tr key={c.id}>
                            <td>{CONSUMER_LABELS[c.type as ConsumerType]}</td>
                            <td>
                              <div>{c.name}</div>
                              {c.material_name && (
                                <div style={{ fontSize: 11, color: 'var(--muted)' }}>{c.material_name}</div>
                              )}
                            </td>
                            <td>
                              {canEdit ? (
                                <input type="number" className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={c.power_w}
                                  key={`pw-${c.id}-${c.power_w}`}
                                  onBlur={e => { const v = +e.target.value; if (v !== c.power_w) patchConsumer(c.id, { power_w: v }) }} />
                              ) : c.power_w}
                            </td>
                            <td>
                              {canEdit ? (
                                <input type="number" min={1} className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={c.quantity}
                                  key={`q-${c.id}-${c.quantity}`}
                                  onBlur={e => { const v = Math.max(1, +e.target.value || 1); if (v !== c.quantity) patchConsumer(c.id, { quantity: v }) }} />
                              ) : c.quantity}
                            </td>
                            <td className={native ? 'col-hide-native' : undefined} style={{ fontSize: 12 }}>{c.cable_type || t('авто')}</td>
                            <td>
                              {canEdit ? (
                                <input type="number" step={0.5} min={0} className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={c.cable_length_m ?? 0}
                                  key={`cl-${c.id}-${c.cable_length_m}`}
                                  onBlur={e => {
                                    const v = Math.max(0, +e.target.value || 0)
                                    if (v !== (c.cable_length_m ?? 0)) patchConsumer(c.id, { cable_length_m: v })
                                  }} />
                              ) : (c.cable_length_m ?? 0)}
                            </td>
                            <td className={native ? 'col-hide-native' : undefined}>{((c.cable_length_m ?? 0) * c.quantity).toFixed(1)}</td>
                            <td>{fmtNum((c.power_w * c.quantity) / 1000)}</td>
                            {canEdit && (
                              <td className={native ? 'col-actions' : undefined}>
                                <button type="button" className={`btn btn-danger btn-sm${native ? ' btn-icon' : ''}`} onClick={async () => setProject(await api.projects.deleteConsumer(projectId, c.id))}>✕</button>
                              </td>
                            )}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    </div>
                    ) : (
                    <table className="points-table">
                      <thead>
                        <tr>
                          <th>{t('Точка')}</th>
                          <th className="num">{t('Вт')}</th>
                          <th className="num">{t('Кол-во')}</th>
                          <th className="num" title={t('Длина кабеля до одной точки')}>{t('Кабель на точку, м')}</th>
                          <th className="num">{t('Кабель всего, м')}</th>
                          <th className="num">{t('кВт')}</th>
                          {canEdit && <th className="col-actions" aria-label={t('Действия')}></th>}
                        </tr>
                      </thead>
                      <tbody>
                        {selectedRoom.consumers.map(c => {
                          const typeLabel = CONSUMER_LABELS[c.type as ConsumerType]
                          const sub = [c.name !== typeLabel ? typeLabel : '', c.material_name || '', c.cable_type || '']
                            .filter(Boolean).join(' · ')
                          return (
                          <tr key={c.id}>
                            <td>
                              <div className="point-name">{c.name || typeLabel}</div>
                              {sub && <div className="point-sub">{sub}</div>}
                            </td>
                            <td className="num">
                              {canEdit ? (
                                <input type="number" className="inline-input inline-input-num" defaultValue={c.power_w}
                                  key={`pw-${c.id}-${c.power_w}`}
                                  onBlur={e => { const v = +e.target.value; if (v !== c.power_w) patchConsumer(c.id, { power_w: v }) }} />
                              ) : c.power_w}
                            </td>
                            <td className="num">
                              {canEdit ? (
                                <input type="number" min={1} className="inline-input inline-input-num" defaultValue={c.quantity}
                                  key={`q-${c.id}-${c.quantity}`}
                                  onBlur={e => { const v = Math.max(1, +e.target.value || 1); if (v !== c.quantity) patchConsumer(c.id, { quantity: v }) }} />
                              ) : c.quantity}
                            </td>
                            <td className="num">
                              {canEdit ? (
                                <input type="number" step={0.5} min={0} className="inline-input inline-input-num" defaultValue={c.cable_length_m ?? 0}
                                  key={`cl-${c.id}-${c.cable_length_m}`}
                                  onBlur={e => {
                                    const v = Math.max(0, +e.target.value || 0)
                                    if (v !== (c.cable_length_m ?? 0)) patchConsumer(c.id, { cable_length_m: v })
                                  }} />
                              ) : (c.cable_length_m ?? 0)}
                            </td>
                            <td className="num">{fmtNum((c.cable_length_m ?? 0) * c.quantity)}</td>
                            <td className="num">{fmtNum((c.power_w * c.quantity) / 1000)}</td>
                            {canEdit && (
                              <td className="col-actions">
                                <button type="button" className="row-delete" title={t('Удалить точку')} aria-label={t('Удалить точку')}
                                  onClick={async () => setProject(await api.projects.deleteConsumer(projectId, c.id))}>✕</button>
                              </td>
                            )}
                          </tr>
                          )
                        })}
                      </tbody>
                    </table>
                    )}
                    {selectedRoom.consumers.length === 0 && (
                      <div className="empty" style={{ margin: 12, padding: 24, border: 'none' }}>
                        {t('В помещении пока нет точек')}{canEdit ? t(' — добавьте розетки, свет и другие точки кнопками выше') : ''}{selectedRoom.plan_id ? t(' или расставьте их на плане') : ''}
                      </div>
                    )}
                    {(() => {
                      const roomMaterials = estimate.filter(i => i.category === 'material' && i.room_id === selectedRoom.id)
                      const roomWorks = estimate.filter(i => i.category === 'work' && i.room_id === selectedRoom.id)
                      const renderRow = (item: EstimateItem) => (
                        <tr key={item.id}>
                          <td>
                            {canEdit ? (
                            <input
                              defaultValue={item.name}
                              key={`rin-${item.id}-${item.name}`}
                              style={{ minWidth: 140, width: '100%' }}
                              onBlur={async e => {
                                if (e.target.value !== item.name) setProject(await api.projects.updateEstimateItem(projectId, item.id, { name: e.target.value }))
                              }}
                            />
                            ) : item.name}
                          </td>
                          <td>{canEdit ? (
                            <input className={`inline-input${native ? ' inline-input-sm' : ''}`} style={{ width: 56 }} defaultValue={item.unit}
                              key={`riu-${item.id}-${item.unit}`}
                              onBlur={async e => {
                                if (e.target.value !== item.unit) setProject(await api.projects.updateEstimateItem(projectId, item.id, { unit: e.target.value }))
                              }}
                            />
                          ) : item.unit}</td>
                          <td>{canEdit ? (
                            <input type="number" step={0.1} className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={item.quantity}
                              key={`riq-${item.id}-${item.quantity}`}
                              onBlur={async e => {
                                const v = +e.target.value
                                if (v !== item.quantity) setProject(await api.projects.updateEstimateItem(projectId, item.id, { quantity: v }))
                              }}
                            />
                          ) : fmtNum(item.quantity)}</td>
                          {!isEmployee && (
                            <>
                              <td>
                                <input type="number" className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={item.unit_price}
                                  key={`rip-${item.id}-${item.unit_price}`}
                                  onBlur={async e => {
                                    const v = +e.target.value
                                    if (v !== item.unit_price) setProject(await api.projects.updateEstimateItem(projectId, item.id, { unit_price: v }))
                                  }}
                                />
                              </td>
                              <td>{fmtMoney(lineTotal(item))}</td>
                            </>
                          )}
                          {canEdit && (
                          <td className="col-actions">
                            <button type="button" className="btn btn-danger btn-sm btn-icon" onClick={async () => setProject(await api.projects.deleteEstimateItem(projectId, item.id))}>✕</button>
                          </td>
                          )}
                        </tr>
                      )
                      return (
                        <>
                          {roomMaterials.length > 0 && <div style={{ marginTop: 16, fontWeight: 600, padding: '0 4px' }}>{t('Материалы помещения')}</div>}
                          {roomMaterials.length === 0 ? null : (
                            <div className={native ? 'table-wrap' : undefined}>
                            <table className={native ? 'table-min' : undefined}>
                              <thead>
                                <tr>
                                  <th>{t('Наименование')}</th><th>{t('Ед.')}</th><th>{t('Кол-во')}</th>
                                  {!isEmployee && <><th>{t('Цена')}</th><th>{t('Сумма')}</th></>}
                                  {canEdit && <th className="col-actions"></th>}
                                </tr>
                              </thead>
                              <tbody>{roomMaterials.map(renderRow)}</tbody>
                            </table>
                            </div>
                          )}
                          {roomWorks.length > 0 && <div style={{ marginTop: 16, fontWeight: 600, padding: '0 4px' }}>{t('Работы помещения')}</div>}
                          {roomWorks.length === 0 ? null : (
                            <div className={native ? 'table-wrap' : undefined}>
                            <table className={native ? 'table-min' : undefined}>
                              <thead>
                                <tr>
                                  <th>{t('Наименование')}</th><th>{t('Ед.')}</th><th>{t('Объём')}</th>
                                  {!isEmployee && <><th>{t('Цена')}</th><th>{t('Сумма')}</th></>}
                                  {canEdit && <th className="col-actions"></th>}
                                </tr>
                              </thead>
                              <tbody>{roomWorks.map(renderRow)}</tbody>
                            </table>
                            </div>
                          )}
                        </>
                      )
                    })()}
                  </>
                )}
              </div>
            </section>

            <aside className={`calc-right-rail${native ? '' : ' calc-summary'}`}>
              <div className="calc-side-card">
                <div className="calc-side-card-title">{t('Нагрузка')}</div>
                <div className="calc-load-value">{fmtPower(selectedLoad)}</div>
                <div className="calc-load-rows">
                  <div className="calc-load-row">
                    <span>{t('Помещение')}</span>
                    <strong>{fmtPower(selectedLoad)}</strong>
                  </div>
                  <div className="calc-load-row">
                    <span>{t('По объекту')}</span>
                    <strong>{fmtPower(project.total_load_kw || totalLoad)}</strong>
                  </div>
                </div>
              </div>

              {!isNet && (
              <div className="calc-side-card">
                <div className="calc-side-card-title">{t('Щиток')}</div>
                <div className="calc-load-rows">
                  <div className="calc-load-row">
                    <span>{t('Ввод')}</span>
                    <strong>{project.main_breaker_a || 40} {t('А')}</strong>
                  </div>
                  <div className={`calc-load-row${panelModulesUsed > (project.panel_modules || 18) ? ' is-over' : ''}`}>
                    <span>{t('Модули')}</span>
                    <strong>{panelModulesUsed} / {project.panel_modules || 18}</strong>
                  </div>
                  {panelModulesUsed > (project.panel_modules || 18) && (
                    <div className="calc-hint-warn">
                      {t('Не помещается: нужно ещё')} {panelModulesUsed - (project.panel_modules || 18)} {t('мод. Выберите щит больше или уберите позиции в «Щитке».')}
                    </div>
                  )}
                  <div className="calc-load-row">
                    <span>{t('Позиций')}</span>
                    <strong>{project.panel_items.length}</strong>
                  </div>
                </div>
                <div className="calc-side-card-actions">
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => goCalc('materials')}>
                    {t('Открыть щиток →')}
                  </button>
                </div>
              </div>
              )}

              <div className="calc-side-card">
                <div className="calc-side-card-title">{t('Кабельный журнал')}</div>
                {cableSnippet.length === 0 ? (
                  <div style={{ fontSize: 12, color: 'var(--muted)' }}>{t('Нет линий — пересчитайте объект')}</div>
                ) : (
                  <table className="calc-cable-snippet">
                    <thead>
                      <tr>
                        <th>{t('Линия')}</th>
                        <th>{t('Тип')}</th>
                        <th>{t('м')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {cableSnippet.map(l => (
                        <tr key={l.id}>
                          <td title={l.name}>{l.designation || l.name}</td>
                          <td>{l.cable_type}</td>
                          <td>{fmtNum(l.length_m)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                <div className="calc-side-card-actions">
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => goCalc('materials')}>
                    {t('Весь журнал →')}
                  </button>
                </div>
              </div>
            </aside>
          </div>
          </>
        )
      })()}

      {mainTab === 'calc' && calcSection === 'materials' && (() => {
        const roomMaterials = estimate.filter(i => i.category === 'material')
        if (roomMaterials.length === 0) return null
        const byRoom = new Map<number | null, EstimateItem[]>()
        for (const item of roomMaterials) {
          const key = item.room_id ?? null
          const list = byRoom.get(key) || []
          list.push(item)
          byRoom.set(key, list)
        }
        const groups = [...byRoom.entries()].sort((a, b) => (a[0] ?? -1) - (b[0] ?? -1))
        return (
          <div className="card" style={{ padding: 0, marginBottom: 16 }}>
            <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border)' }}>
              <strong>{t('Материалы по комнатам')}</strong>
              <div style={{ fontSize: 12, color: 'var(--muted)' }}>{t('Материалы, добавленные вручную в конкретную комнату.')}</div>
            </div>
            {groups.map(([roomId, items]) => {
              const roomName = (roomId != null && project.rooms.find(r => r.id === roomId)?.name) || t('Общие')
              return (
                <div key={roomId ?? 'common'} style={{ borderBottom: '1px solid var(--border)' }}>
                  <div style={{ padding: '8px 16px', background: 'var(--bg)', fontWeight: 600 }}>{roomName}</div>
                  <div className={native ? 'table-wrap' : undefined}>
                  <table className={native ? 'table-min' : undefined}>
                    <thead>
                      <tr>
                        <th>{t('Наименование')}</th><th>{t('Ед.')}</th><th>{t('Кол-во')}</th>
                        {!isEmployee && <><th>{t('Цена')}</th><th>{t('Сумма')}</th></>}
                        {canEdit && <th className={native ? 'col-actions' : undefined}></th>}
                      </tr>
                    </thead>
                    <tbody>
                      {items.map(m => (
                        <tr key={m.id}>
                          <td>
                            {canEdit ? (
                            <input
                              defaultValue={m.name}
                              key={`mn-${m.id}-${m.name}`}
                              style={{ minWidth: native ? 120 : 180, width: '100%' }}
                              onBlur={async e => {
                                if (e.target.value !== m.name) setProject(await api.projects.updateEstimateItem(projectId, m.id, { name: e.target.value }))
                              }}
                            />
                            ) : m.name}
                          </td>
                          <td>{canEdit ? (
                            <input className={`inline-input${native ? ' inline-input-sm' : ''}`} style={{ width: 56 }} defaultValue={m.unit}
                              key={`mu-${m.id}-${m.unit}`}
                              onBlur={async e => {
                                if (e.target.value !== m.unit) setProject(await api.projects.updateEstimateItem(projectId, m.id, { unit: e.target.value }))
                              }}
                            />
                          ) : m.unit}</td>
                          <td>{canEdit ? (
                            <input type="number" step={0.1} className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={m.quantity}
                              key={`mq-${m.id}-${m.quantity}`}
                              onBlur={async e => {
                                const v = +e.target.value
                                if (v !== m.quantity) setProject(await api.projects.updateEstimateItem(projectId, m.id, { quantity: v }))
                              }}
                            />
                          ) : fmtNum(m.quantity)}</td>
                          {!isEmployee && (
                            <>
                              <td>
                                <input type="number" className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={m.unit_price}
                                  key={`mp-${m.id}-${m.unit_price}`}
                                  onBlur={async e => {
                                    const v = +e.target.value
                                    if (v !== m.unit_price) setProject(await api.projects.updateEstimateItem(projectId, m.id, { unit_price: v }))
                                  }}
                                />
                              </td>
                              <td>{fmtMoney(lineTotal(m))}</td>
                            </>
                          )}
                          {canEdit && (
                          <td className={native ? 'col-actions' : undefined}>
                            <button type="button" className={`btn btn-danger btn-sm${native ? ' btn-icon' : ''}`} onClick={async () => setProject(await api.projects.deleteEstimateItem(projectId, m.id))}>✕</button>
                          </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  </div>
                </div>
              )
            })}
          </div>
        )
      })()}

      {mainTab === 'calc' && calcSection === 'materials' && !isNet && (
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <div>
              <strong>{t('Состав щитка')}</strong>
              <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                {t('QF/QD совпадают с бирками в кабельном журнале. После ручных правок автоподбор не затирает список.')}
                {' '}{t('Ввод')} {project.main_breaker_a || 40}{t('А ·')} {project.panel_modules || 18} {t('мод. · линий')} {project.cable_lines.length}
              </div>
            </div>
            {canEdit && (
            <button className="btn btn-primary btn-sm" onClick={() => {
              setPanelForm({ material_id: panelMats[0] ? String(panelMats[0].id) : '', quantity: 1 })
              setShowAddPanel(true)
            }}>{t('+ Позиция')}</button>
            )}
          </div>
          <div className={native ? 'table-wrap' : undefined}>
          <table className={native ? 'table-min' : undefined}>
            <thead>
              <tr>
                <th>{t('Обозн.')}</th>
                <th className={native ? 'col-hide-native' : undefined}>{t('Категория')}</th>
                <th>{t('Наименование')}</th>
                <th>{t('Мод.')}</th>
                <th>{t('Кол-во')}</th>
                {!isEmployee && <><th>{t('Цена')}</th><th>{t('Сумма')}</th></>}
                {canEdit && <th className={native ? 'col-actions' : undefined}></th>}
              </tr>
            </thead>
            <tbody>
              {project.panel_items.map(p => (
                <tr key={p.id}>
                  <td>
                    {p.designation ? (
                      <span className="mark-pill soft">{p.designation}</span>
                    ) : '—'}
                  </td>
                  <td className={native ? 'col-hide-native' : undefined}>{p.category}</td>
                  <td>{p.brand ? `${p.brand} — ` : ''}{p.name}</td>
                  <td>{p.modules}</td>
                  <td>
                    {canEdit ? (
                      <input type="number" min={1} className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={p.quantity}
                        key={`pq-${p.id}-${p.quantity}`}
                        onBlur={async e => {
                          const v = Math.max(1, +e.target.value || 1)
                          if (v !== p.quantity) setProject(await api.projects.updatePanelItem(projectId, p.id, { quantity: v }))
                        }} />
                    ) : p.quantity}
                  </td>
                  {!isEmployee && (
                    <>
                      <td>
                        <input type="number" className={`inline-input${native ? ' inline-input-sm' : ''}`} readOnly={!canEdit} defaultValue={p.unit_price}
                          key={`pp-${p.id}-${p.unit_price}`}
                          onBlur={async e => {
                            const v = +e.target.value
                            if (v !== p.unit_price) setProject(await api.projects.updatePanelItem(projectId, p.id, { unit_price: v }))
                          }} />
                      </td>
                      <td>{fmtMoney(lineTotal(p))}</td>
                    </>
                  )}
                  {canEdit && (
                  <td className={native ? 'col-actions' : undefined}>
                    <button type="button" className={`btn btn-danger btn-sm${native ? ' btn-icon' : ''}`} onClick={async () => setProject(await api.projects.deletePanelItem(projectId, p.id))}>✕</button>
                  </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          {project.panel_items.length === 0 && <div className="empty">{t('Щиток пуст — пересчитайте объект или добавьте из каталога')}</div>}
        </div>
      )}

      {mainTab === 'calc' && calcSection === 'materials' && (() => {
        const lines = [...project.cable_lines].sort((a, b) => (a.mark_no ?? 9999) - (b.mark_no ?? 9999))
        const power = lines.filter(l => (l.line_group || 'power') === 'power')
        const lighting = lines.filter(l => l.line_group === 'lighting')
        const weak = lines.filter(l => l.line_group === 'weak')
        const byType: Record<string, number> = {}
        for (const l of lines) byType[l.cable_type] = (byType[l.cable_type] || 0) + (l.length_m || 0)
        const lineLoadHint = (l: (typeof lines)[number]) => {
          // Слаботочка и UTP на силовой линии — без ampacity UI (N/A)
          if ((l.line_group || '') === 'weak') return null
          try {
            return cableLoadHint(l.cable_type, l.current_a, l.breaker_a)
          } catch {
            return null
          }
        }
        const overloadCount = lines.filter(l => {
          const h = lineLoadHint(l)
          return h && h.level !== 'ok'
        }).length
        const renderGroup = (title: string, items: typeof lines) => (
          <>
            <tr className="cable-group-row">
              <td colSpan={native ? 5 : 8}><strong>{title}</strong> · {items.length} {t('лин. ·')} {items.reduce((s, l) => s + (l.points_count || 1), 0)} {t('тчк')}</td>
            </tr>
            {items.map(l => {
              const load = lineLoadHint(l)
              return (
              <tr key={l.id} className={load ? `cable-row-${load.level}` : undefined}>
                <td>
                  <span className="mark-badge">{l.mark_no ?? '—'}</span>
                </td>
                <td>
                  <span className={`mark-pill ${String(l.designation || '').startsWith('QD') ? 'dif' : ''} ${l.line_group === 'weak' ? 'weak' : ''}`}>
                    {l.designation || t('{v0}А', { v0: l.breaker_a })}
                  </span>
                </td>
                <td>
                  <div className="cable-type-cell">
                  {canEdit ? (
                  <select
                    value={l.cable_type}
                    onChange={async e => setProject(await api.projects.updateCableLine(projectId, l.id, { cable_type: e.target.value }))}
                  >
                    {[l.cable_type, ...cableTypeOptions]
                      .filter((v, i, a) => !!v && a.indexOf(v) === i)
                      .map(tt => <option key={tt} value={tt}>{tt}</option>)}
                  </select>
                  ) : l.cable_type}
                  {load && (
                    <span
                      className={`cable-load-icon cable-load-${load.level}`}
                      title={load.title}
                      aria-label={load.title}
                    >
                      !
                    </span>
                  )}
                  </div>
                </td>
                <td>
                  {canEdit ? (
                  <input type="number" step={0.1} className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={l.length_m}
                    key={`ll-${l.id}-${l.length_m}`}
                    onBlur={async e => {
                      const v = +e.target.value
                      if (v !== l.length_m) setProject(await api.projects.updateCableLine(projectId, l.id, { length_m: v }))
                    }} />
                  ) : t('{v0} м', { v0: fmtNum(l.length_m) })}
                </td>
                <td className={native ? 'col-hide-native' : undefined} style={{ fontSize: 12, color: 'var(--muted)' }}>{l.terminal || '—'}</td>
                <td className={native ? 'col-hide-native' : undefined}>
                  {canEdit ? (
                  <input className="inline-input" style={{ minWidth: 72 }} defaultValue={l.junction_refs || ''}
                    key={`jr-${l.id}-${l.junction_refs}`}
                    placeholder={t('РК-…')}
                    onBlur={async e => {
                      const v = e.target.value.trim()
                      if (v !== (l.junction_refs || '')) {
                        setProject(await api.projects.updateCableLine(projectId, l.id, { junction_refs: v || null }))
                      }
                    }} />
                  ) : (l.junction_refs || '—')}
                </td>
                <td>
                  <div style={{ fontWeight: 600 }}>{l.name}</div>
                  <div style={{ fontSize: 11, color: 'var(--muted)' }}>
                    {l.line_group === 'weak'
                      ? t('{v0} тчк · порт', { v0: l.points_count || 1 })
                      : t('{v0}А · {v1}А{v2} · {v3} тчк', { v0: l.breaker_a, v1: fmtNum(l.current_a), v2: load ? ` / ~${load.capacityA}А` : '', v3: l.points_count || 1 })}
                    {l.routing === 'floor' ? t(' · по полу') : t(' · по потолку')}
</div>
                </td>
                <td className={native ? 'col-hide-native' : undefined}>
                  {canEdit ? (
                  <select
                    value={l.routing || 'ceiling'}
                    onChange={async e => setProject(await api.projects.updateCableLine(projectId, l.id, { routing: e.target.value }))}
                  >
                    <option value="ceiling">{t('потолок')}</option>
                    <option value="floor">{t('пол')}</option>
                    <option value="wall">{t('стена')}</option>
                  </select>
                  ) : (l.routing === 'floor' ? t('пол') : l.routing === 'wall' ? t('стена') : t('потолок'))}
                </td>
              </tr>
              )
            })}
          </>
        )
        return (
          <div className="card" style={{ padding: 0 }}>
            <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <div>
                <strong>{t('Кабельный журнал ·')} {lines.length}</strong>
                <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                  {isEmployee
                    ? t('Список кабелей по объекту. Бирка = автомат/порт на схеме щита.')
                    : t('Сила, свет и слаботочка — в одном журнале. Бирка = автомат/порт на схеме щита.')}
                  {overloadCount > 0 && (
                    <span className="cable-journal-hint"> · {overloadCount} {t('лин. у предела сечения')}</span>
                  )}
                </div>
              </div>
              {!isEmployee && (
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button type="button" className="btn btn-secondary btn-sm" disabled={docBusy} onClick={() => void genDoc('cable_journal')}>{native ? 'PDF' : t('PDF журнала')}</button>
                <button type="button" className="btn btn-secondary btn-sm" disabled={docBusy} onClick={() => void genDoc('panel_scheme_weak')}>{native ? t('Слаботочка') : t('Схема слаботочки')}</button>
              </div>
              )}
            </div>
            <div className={native ? 'table-wrap' : undefined}>
            <table className={native ? 'table-min table-cables' : undefined}>
              <thead>
                <tr>
                  <th>{t('Бирка')}</th>
                  <th>{t('Авт./порт')}</th>
                  <th>{t('Кабель')}</th>
                  <th>{t('м')}</th>
                  <th className={native ? 'col-hide-native' : undefined}>{t('Клемма')}</th>
                  <th className={native ? 'col-hide-native' : undefined}>{t('РК')}</th>
                  <th>{t('Линия')}</th>
                  <th className={native ? 'col-hide-native' : undefined}>{t('Трасса')}</th>
                </tr>
              </thead>
              <tbody>
                {power.length > 0 && renderGroup(t('Силовые линии 220/380 V'), power)}
                {lighting.length > 0 && renderGroup(t('Линии освещения'), lighting)}
                {weak.length > 0 && renderGroup(t('Слаботочные линии (LAN / оптика)'), weak)}
              </tbody>
            </table>
            </div>
            {lines.length === 0 && <div className="empty">{t('Пока пусто — добавьте точки и пересчитайте')}</div>}
            {lines.length > 0 && (
              <div style={{ padding: '12px 16px', borderTop: '1px solid var(--border)', fontSize: 13 }}>
                <strong>{t('Спецификация')}</strong>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px 16px', marginTop: 6, color: 'var(--muted)' }}>
                  {Object.entries(byType).sort((a, b) => b[1] - a[1]).map(([tt, m]) => (
                    <span key={tt}>{tt}: <b style={{ color: 'var(--text)' }}>{fmtNum(m)} {t('м')}</b> (+10% → {fmtNum(m * 1.1)} {t('м)')}</span>
                  ))}
                </div>
              </div>
            )}
          </div>
        )
      })()}

      {mainTab === 'calc' && calcSection === 'materials' && (
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <div>
              <strong>{t('Расходные материалы')}</strong>
              <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                {t('Гофра, распредкоробки — только то, что вы добавили. Клеммы — во вкладке «Клеммы».')}
                {project.consumables_auto
                  ? t(' Включён авторасчёт гофры/коробок при пересчёте.')
                  : t(' Автоподстановка выключена.')}
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {canEdit && (!project.consumables_auto ? (
                <button className="btn btn-secondary btn-sm" onClick={async () => {
                  if (!confirm(t('Заполнить гофру и распредкоробки автоматически? Текущий список расходников будет заменён.'))) return
                  await api.projects.update(projectId, { consumables_auto: true })
                  await api.projects.recalculate(projectId)
                  load()
                }}>{t('Авто: гофра и коробки')}</button>
              ) : (
                <button className="btn btn-secondary btn-sm" onClick={async () => {
                  await api.projects.update(projectId, { consumables_auto: false })
                  load()
                }}>{t('Выкл. авто')}</button>
              ))}
              {canEdit && (
              <button className="btn btn-primary btn-sm" onClick={() => {
                setConsForm({ material_id: consMats[0] ? String(consMats[0].id) : '', quantity: 1, item_group: 'consumable' })
                setShowAddCons(true)
              }}>{t('+ Расходник')}</button>
              )}
            </div>
          </div>
          <div className={native ? 'table-wrap' : undefined}>
          <table className={native ? 'table-min' : undefined}>
            <thead>
              <tr>
                <th>{t('Наименование')}</th><th>{t('Ед.')}</th><th>{t('Кол-во')}</th>
                {!isEmployee && <><th>{t('Цена')}</th><th>{t('Сумма')}</th></>}
                {canEdit && <th className={native ? 'col-actions' : undefined}></th>}
              </tr>
            </thead>
            <tbody>
              {generalCons.map(c => (
                <tr key={c.id}>
                  <td>{c.name}</td>
                  <td>{c.unit}</td>
                  <td>
                    {canEdit ? (
                    <input type="number" step={0.1} className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={c.quantity}
                      key={`cq-${c.id}-${c.quantity}`}
                      onBlur={async e => {
                        const v = +e.target.value
                        if (v !== c.quantity) setProject(await api.projects.updateConsumable(projectId, c.id, { quantity: v }))
                      }} />
                    ) : fmtNum(c.quantity)}
                  </td>
                  {!isEmployee && (
                    <>
                      <td>
                        <input type="number" className={`inline-input${native ? ' inline-input-sm' : ''}`} readOnly={!canEdit} defaultValue={c.unit_price}
                          key={`cp-${c.id}-${c.unit_price}`}
                          onBlur={async e => {
                            const v = +e.target.value
                            if (v !== c.unit_price) setProject(await api.projects.updateConsumable(projectId, c.id, { unit_price: v }))
                          }} />
                      </td>
                      <td>{fmtMoney(lineTotal(c))}</td>
                    </>
                  )}
                  {canEdit && (
                  <td className={native ? 'col-actions' : undefined}>
                    <button type="button" className={`btn btn-danger btn-sm${native ? ' btn-icon' : ''}`} onClick={async () => setProject(await api.projects.deleteConsumable(projectId, c.id))}>✕</button>
                  </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          {generalCons.length === 0 && (
            <div className="empty">
              {t('Пусто — добавьте из каталога или нажмите «Авто: гофра и коробки»')}
            </div>
          )}
        </div>
      )}

      {mainTab === 'calc' && calcSection === 'materials' && isNet && (
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border)' }}>
            <strong>{t('Оборудование')}</strong>
            <div style={{ fontSize: 12, color: 'var(--muted)' }}>
              {t('Считается из точек объекта при пересчёте: коммутаторы и PoE, патч-панели, шкаф, роутер, ИБП, камеры и регистратор, СКУД. Нет точек — нет и оборудования. Цены и количество можно поправить на вкладке «Смета».')}
            </div>
          </div>
          {equipmentItems.length === 0 ? (
            <div className="empty" style={{ border: 'none' }}>{t('Добавьте точки в комнатах и нажмите «Пересчитать».')}</div>
          ) : (
            <div className={native ? 'table-wrap' : undefined}>
              <table className={native ? 'table-min' : undefined}>
                <thead>
                  <tr>
                    <th>{t('Наименование')}</th><th>{t('Раздел')}</th><th>{t('Ед.')}</th><th>{t('Кол-во')}</th>
                    {!isEmployee && <><th>{t('Цена')}</th><th>{t('Сумма')}</th></>}
                  </tr>
                </thead>
                <tbody>
                  {equipmentItems.map(i => (
                    <tr key={i.id}>
                      <td>{i.name}</td>
                      <td style={{ color: 'var(--muted)' }}>{i.category === 'material_security' ? t('Видео и СКУД') : t('Сеть и СКС')}</td>
                      <td>{i.unit}</td>
                      <td>{fmtNum(i.quantity)}</td>
                      {!isEmployee && <><td>{fmtMoney(i.unit_price)}</td><td>{fmtMoney(i.quantity * i.unit_price)}</td></>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {mainTab === 'calc' && calcSection === 'materials' && (
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <div>
              <strong>{t('Клеммы и оконечивание')}</strong>
              <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                {t('WAGO, винтовые клеммы на DIN, шины N/PE, НШВИ и наконечники — для щита и расключения.')}
              </div>
            </div>
            {canEdit && (
            <button className="btn btn-primary btn-sm" onClick={() => {
              setConsForm({ material_id: terminalMats[0] ? String(terminalMats[0].id) : '', quantity: 1, item_group: 'terminal' })
              setShowAddCons(true)
            }}>{t('+ Клемма / НШВИ')}</button>
            )}
          </div>
          <div className={native ? 'table-wrap' : undefined}>
          <table className={native ? 'table-min' : undefined}>
            <thead>
              <tr>
                <th>{t('Наименование')}</th><th>{t('Ед.')}</th><th>{t('Кол-во')}</th>
                {!isEmployee && <><th>{t('Цена')}</th><th>{t('Сумма')}</th></>}
                {canEdit && <th className={native ? 'col-actions' : undefined}></th>}
              </tr>
            </thead>
            <tbody>
              {terminalCons.map(c => (
                <tr key={c.id}>
                  <td>{c.name}</td>
                  <td>{c.unit}</td>
                  <td>
                    {canEdit ? (
                    <input type="number" step={0.1} className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={c.quantity}
                      key={`tq-${c.id}-${c.quantity}`}
                      onBlur={async e => {
                        const v = +e.target.value
                        if (v !== c.quantity) setProject(await api.projects.updateConsumable(projectId, c.id, { quantity: v }))
                      }} />
                    ) : fmtNum(c.quantity)}
                  </td>
                  {!isEmployee && (
                    <>
                      <td>
                        <input type="number" className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={c.unit_price}
                          key={`tp-${c.id}-${c.unit_price}`}
                          onBlur={async e => {
                            const v = +e.target.value
                            if (v !== c.unit_price) setProject(await api.projects.updateConsumable(projectId, c.id, { unit_price: v }))
                          }} />
                      </td>
                      <td>{fmtMoney(lineTotal(c))}</td>
                    </>
                  )}
                  {canEdit && (
                  <td className={native ? 'col-actions' : undefined}>
                    <button type="button" className={`btn btn-danger btn-sm${native ? ' btn-icon' : ''}`} onClick={async () => setProject(await api.projects.deleteConsumable(projectId, c.id))}>✕</button>
                  </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          {terminalCons.length === 0 && <div className="empty">{t('Пусто — добавьте из каталога')}</div>}
        </div>
      )}

      {mainTab === 'calc' && calcSection === 'works' && (
        <div className="card" style={{ padding: 0 }}>
          <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <div>
              <strong>{t('Объёмы работ')}</strong>
              <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                {isEmployee
                  ? t('Список работ по объекту (без стоимости).')
                  : project.works_auto !== false
                  ? t('Авторасчёт по точкам и кабелю. Измените объём или цену — список станет ручным.')
                  : t('Ручной режим: правки сохраняются при пересчёте сметы.')}
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {canEdit && project.works_auto === false && (
                <button className="btn btn-secondary btn-sm" onClick={resetWorksAuto}>{t('Авторасчёт')}</button>
              )}
              {canEdit && (
              <button className="btn btn-primary btn-sm" onClick={() => openAddWork()}>{t('+ Работа')}</button>
              )}
            </div>
          </div>
          <div className={native ? 'table-wrap' : undefined}>
          <table className={native ? 'table-min' : undefined}>
            <thead>
              <tr>
                <th>{t('Комната')}</th><th>{t('Наименование')}</th><th>{t('Ед.')}</th><th>{t('Объём')}</th>
                {!isEmployee && <><th>{t('Цена')}</th><th>{t('Сумма')}</th></>}
                {canEdit && <th className={native ? 'col-actions' : undefined}></th>}
              </tr>
            </thead>
            <tbody>
              {workItems.map(w => (
                <tr key={w.id}>
                  <td style={{ fontSize: 12, color: 'var(--muted)' }}>
                    {(w.room_id != null && project.rooms.find(r => r.id === w.room_id)?.name) || t('Общие')}
                  </td>
                  <td>
                    {canEdit ? (
                    <input
                      defaultValue={w.name}
                      key={`wn-${w.id}-${w.name}`}
                      style={{ minWidth: native ? 120 : 180, width: '100%' }}
                      onBlur={async e => {
                        if (e.target.value !== w.name) {
                          setProject(await api.projects.updateEstimateItem(projectId, w.id, { name: e.target.value }))
                        }
                      }}
                    />
                    ) : w.name}
                  </td>
                  <td>{canEdit ? (
                    <input className={`inline-input${native ? ' inline-input-sm' : ''}`} style={{ width: 56 }} defaultValue={w.unit}
                      key={`wu-${w.id}-${w.unit}`}
                      onBlur={async e => {
                        if (e.target.value !== w.unit) {
                          setProject(await api.projects.updateEstimateItem(projectId, w.id, { unit: e.target.value }))
                        }
                      }}
                    />
                  ) : w.unit}</td>
                  <td>{canEdit ? (
                    <input type="number" step={0.1} className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={w.quantity}
                      key={`wq-${w.id}-${w.quantity}`}
                      onBlur={async e => {
                        const v = +e.target.value
                        if (v !== w.quantity) {
                          setProject(await api.projects.updateEstimateItem(projectId, w.id, { quantity: v }))
                        }
                      }}
                    />
                  ) : fmtNum(w.quantity)}</td>
                  {!isEmployee && (
                    <>
                      <td>
                        <input type="number" className={`inline-input${native ? ' inline-input-sm' : ''}`} defaultValue={w.unit_price}
                          key={`wp-${w.id}-${w.unit_price}`}
                          onBlur={async e => {
                            const v = +e.target.value
                            if (v !== w.unit_price) {
                              setProject(await api.projects.updateEstimateItem(projectId, w.id, { unit_price: v }))
                            }
                          }}
                        />
                      </td>
                      <td>{fmtMoney(lineTotal(w))}</td>
                    </>
                  )}
                  {canEdit && (
                  <td className={native ? 'col-actions' : undefined}>
                    <button type="button" className={`btn btn-danger btn-sm${native ? ' btn-icon' : ''}`} onClick={async () => setProject(await api.projects.deleteEstimateItem(projectId, w.id))}>✕</button>
                  </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          {workItems.length === 0 && <div className="empty">{t('Нет работ — добавьте вручную или нажмите «Пересчитать»')}</div>}
          {!isEmployee && (
          <div style={{ padding: 16, borderTop: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between' }}>
            <span style={{ color: 'var(--muted)' }}>{t('Итого работы')}</span>
            <strong>{fmtMoney(workTotal)}</strong>
          </div>
          )}
        </div>
      )}

      {mainTab === 'estimate' && !isEmployee && (
        <div className="card" style={{ padding: 0 }}>
          {sections.map(sec => (
            <div key={sec.key} style={{ borderBottom: '1px solid var(--border)' }}>
              <div style={{ padding: '12px 16px', background: 'var(--bg)', fontWeight: 600, display: 'flex', justifyContent: 'space-between' }}>
                <span>{ESTIMATE_SECTION_LABELS[sec.key] || sec.key}</span>
                <span>{fmtMoney(sec.items.reduce((s, i) => s + lineTotal(i), 0))}</span>
              </div>
              <div className={native ? 'table-wrap' : undefined}>
              <table className={native ? 'table-min' : undefined}>
                <thead>
                  <tr><th>{t('Наименование')}</th><th>{t('Ед.')}</th><th>{t('Кол-во')}</th><th>{t('Цена')}</th><th>{t('Сумма')}</th></tr>
                </thead>
                <tbody>
                  {sec.items.map(i => (
                    <tr key={i.id}>
                      <td>{i.name}</td>
                      <td>{i.unit}</td>
                      <td>{fmtNum(i.quantity)}</td>
                      <td>{fmtMoney(i.unit_price)}</td>
                      <td>{fmtMoney(lineTotal(i))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            </div>
          ))}
          <div style={{ padding: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}><span>{t('Материалы')}</span><strong>{fmtMoney(matTotal)}</strong></div>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}><span>{t('Работы')}</span><strong>{fmtMoney(workTotal)}</strong></div>
            {vatRate > 0 ? (
              <>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6, marginTop: 10 }}>
                  <span>{t('Итого без НДС')}</span><strong>{fmtMoney(grandTotal)}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                  <span>{t('НДС')} {vatPctLabel}%</span><strong>{fmtMoney(vatAmount)}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 18, marginTop: 12 }}>
                  <span>{t('Итого с НДС')}</span><strong style={{ color: 'var(--accent)' }}>{fmtMoney(totalWithVat)}</strong>
                </div>
              </>
            ) : (
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 18, marginTop: 12 }}>
                <span>{t('Итого (без НДС)')}</span><strong style={{ color: 'var(--accent)' }}>{fmtMoney(grandTotal)}</strong>
              </div>
            )}
          </div>
        </div>
      )}

      {mainTab === 'photos' && (
        <div>
          <div className="card" style={{ marginBottom: 16 }}>
            <div style={{ fontSize: 13, color: 'var(--muted)', marginBottom: 8 }}>
              {t('Фото с объекта — подпишите кадр (например «Комната 1», «Щиток до», «После монтажа»).')}
            </div>
            <div className="form-row" style={{ alignItems: 'end', marginBottom: 0 }}>
              <div className="form-group" style={{ marginBottom: 0, flex: 1 }}>
                <label>{t('Подпись к фото')}</label>
                <input
                  value={photoCaption}
                  onChange={e => setPhotoCaption(e.target.value)}
                  placeholder={t('Комната 1')}
                />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label>{t('Файл')}</label>
                <input
                  type="file"
                  accept="image/*"
                  capture="environment"
                  onChange={async e => {
                    const file = e.target.files?.[0]
                    if (!file) return
                    try {
                      await api.photos.upload(projectId, file, photoCaption.trim())
                      setPhotoCaption('')
                      e.target.value = ''
                      load()
                    } catch (err) {
                      alert(err instanceof Error ? err.message : t('Не удалось загрузить фото'))
                    }
                  }}
                />
              </div>
            </div>
          </div>
          <div className="photo-grid">
            {photos.map(ph => (
              <div className="photo-item" key={ph.id}>
                <AuthImage src={`/api/files/photos/${projectId}/${ph.filename}`} alt={ph.caption || ''} />
                <input
                  className="photo-caption-input"
                  defaultValue={ph.caption || ''}
                  placeholder={t('Подпись…')}
                  key={`${ph.id}-${ph.caption || ''}`}
                  onBlur={async e => {
                    const next = e.target.value.trim()
                    if (next === (ph.caption || '')) return
                    try {
                      const updated = await api.photos.updateCaption(projectId, ph.id, next)
                      setPhotos(prev => prev.map(p => (p.id === ph.id ? updated : p)))
                    } catch (err) {
                      alert(err instanceof Error ? err.message : t('Не удалось сохранить подпись'))
                      e.target.value = ph.caption || ''
                    }
                  }}
                  onKeyDown={e => {
                    if (e.key === 'Enter') (e.target as HTMLInputElement).blur()
                  }}
                />
                <button
                  type="button"
                  className="btn btn-danger btn-sm photo-delete-btn"
                  onClick={async () => {
                    if (!confirm(t('Удалить это фото?'))) return
                    try {
                      await api.photos.delete(projectId, ph.id)
                      setPhotos(prev => prev.filter(p => p.id !== ph.id))
                    } catch (err) {
                      alert(err instanceof Error ? err.message : t('Не удалось удалить'))
                    }
                  }}
                >
                  {t('Удалить')}
                </button>
              </div>
            ))}
          </div>
          {photos.length === 0 && <div className="empty">{t('Нет фото')}</div>}
        </div>
      )}

      {mainTab === 'schemes' && docSection === 'racks' && (
        <Suspense fallback={<div className="empty">{t('Загрузка…')}</div>}>
          <RacksView projectId={projectId} canEdit={!isEmployee} />
        </Suspense>
      )}

      {(mainTab === 'docs' || mainTab === 'schemes') && docSection !== 'racks' && (
        <div className={`card doc-preview${isNativeApp() ? ' doc-preview-native' : ''}`}>
          <div className="doc-preview-toolbar">
            <div>
              <div style={{ fontWeight: 650 }}>{docPreviewTitle || docLabel}</div>
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 2 }}>
                {isNativeApp()
                  ? t('Просмотр PDF в приложении')
                  : t('Превью PDF · сформировано по данным объекта')}
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className="btn btn-secondary btn-sm" disabled={docBusy} onClick={() => loadDocPreview(docSection)}>
                {docBusy ? t('Формируем…') : t('Обновить')}
              </button>
              {(docSection === 'gost_set' || docSection === 'gost_set_ss') && gostInfo?.dxf_url && (
                <button type="button" className="btn btn-secondary btn-sm" disabled={docBusy} onClick={() => void downloadGostDxf()}>
                  {t('Скачать DXF')}
                </button>
              )}
              {!isNativeApp() && (
                <>
                  <button type="button" className="btn btn-secondary btn-sm" disabled={!docPreviewUrl || docBusy} onClick={printPreview}>
                    {t('Печать')}
                  </button>
                  <button type="button" className="btn btn-primary btn-sm" disabled={docBusy} onClick={downloadPreview}>
                    {t('Скачать PDF')}
                  </button>
                </>
              )}
            </div>
          </div>
          {docError && <div style={{ marginBottom: 12, color: '#f87171', fontSize: 13 }}>{docError}</div>}
          {(docSection === 'gost_set' || docSection === 'gost_set_ss') && project && (
            <GostSetBar project={project} canEdit={!isEmployee} info={gostInfo} busy={docBusy} ss={docSection === 'gost_set_ss'}
              onCode={async code => {
                setProject(await api.projects.update(projectId, { doc_code: code || null }))
                void loadDocPreview(docSection)
              }} />
          )}
          {docBusy && !docPreviewUrl && !docPreviewBlob && <div className="empty">{t('Формируем документ…')}</div>}
          {isNativeApp() ? (
            docPreviewBlob && <NativePdfView blob={docPreviewBlob} />
          ) : (
            docPreviewUrl && (
              <div className="doc-preview-frame">
                <iframe title={docLabel} src={docPreviewUrl} />
              </div>
            )
          )}
        </div>
      )}

      {quickPdf && (
        <div className="modal-overlay native-pdf-overlay" onClick={() => setQuickPdf(null)}>
          <div className="modal native-pdf-modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <span>{quickPdf.title}</span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setQuickPdf(null)}>{t('Закрыть')}</button>
            </div>
            <NativePdfView blob={quickPdf.blob} />
          </div>
        </div>
      )}

      {roomEdit && (
        <div className="modal-overlay" onClick={() => setRoomEdit(null)}>
          <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 420 }}>
            <div className="modal-title">{t('Помещение')}</div>
            <div className="form-group">
              <label>{t('Название')}</label>
              <input autoFocus value={roomEdit.name} maxLength={255} onChange={e => setRoomEdit({ ...roomEdit, name: e.target.value })} />
            </div>
            <div className="form-group">
              <label>{t('Площадь, м² (необязательно)')}</label>
              <input type="number" min={0} step={0.1} value={roomEdit.area} onChange={e => setRoomEdit({ ...roomEdit, area: e.target.value })} />
            </div>
            {roomEditErr && <div style={{ color: 'var(--danger, #e24b4b)', fontSize: 13 }}>{roomEditErr}</div>}
            <div className="modal-actions">
              <button type="button" className="btn btn-secondary" onClick={() => setRoomEdit(null)}>{t('Отмена')}</button>
              <button type="button" className="btn btn-primary" disabled={!roomEdit.name.trim()} onClick={async () => {
                try {
                  setProject(await api.projects.updateRoom(projectId, roomEdit.id, {
                    name: roomEdit.name.trim(), area_m2: roomEdit.area === '' ? null : Number(roomEdit.area),
                  }))
                  setRoomEdit(null)
                  setRoomEditErr('')
                } catch (e) {
                  setRoomEditErr(e instanceof Error ? e.message : t('Не удалось сохранить'))
                }
              }}>{t('Сохранить')}</button>
            </div>
          </div>
        </div>
      )}

      {showAddRoom && (
        <div className="modal-overlay" onClick={() => setShowAddRoom(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{t('Новая комната')}</div>
            <div className="form-group">
              <label>{t('Название')}</label>
              <input value={newRoomName} onChange={e => setNewRoomName(e.target.value)} placeholder={t('Кухня, Спальня...')} autoFocus />
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowAddRoom(false)}>{t('Отмена')}</button>
              <button className="btn btn-primary" onClick={submitRoom}>{t('Добавить')}</button>
            </div>
          </div>
        </div>
      )}

      {showAddPoint && (
        <div className="modal-overlay" onClick={() => setShowAddPoint(false)}>
          <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <div className="modal-title">{t('Добавить точку')}</div>
            <div className="form-group">
              <label>{t('Тип')}</label>
              <select value={pointForm.type} onChange={e => {
                const type = e.target.value as ConsumerType
                const def = CONSUMER_DEFAULTS[type]
                const mats = materialsForType(type)
                setPointForm({
                  ...pointForm,
                  type,
                  name: def.name,
                  power_w: def.power_w,
                  cable_length_m: def.cable_length_m,
                  material_id: mats[0] ? String(mats[0].id) : '',
                })
              }}>
                {pointTypes.map(tt => <option key={tt} value={tt}>{CONSUMER_LABELS[tt]}</option>)}
              </select>
            </div>
            <div className="form-group">
              <label>{t('Изделие из каталога')}</label>
              <select value={pointForm.material_id} onChange={e => {
                const mat = catalog.find(m => m.id === +e.target.value)
                setPointForm({
                  ...pointForm,
                  material_id: e.target.value,
                  name: mat?.name || pointForm.name,
                })
              }}>
                <option value="">{t('Без привязки')}</option>
                {materialsForType(pointForm.type).map(m => (
                  <option key={m.id} value={m.id}>{m.brand ? `${m.brand} — ` : ''}{m.name}</option>
                ))}
              </select>
            </div>
            <div className="form-row">
              <div className="form-group">
                <label>{t('Мощность, Вт')}</label>
                <input type="number" value={pointForm.power_w} onChange={e => setPointForm({ ...pointForm, power_w: +e.target.value })} />
              </div>
              <div className="form-group">
                <label>{t('Количество')}</label>
                <input type="number" min={1} value={pointForm.quantity} onChange={e => setPointForm({ ...pointForm, quantity: +e.target.value })} />
              </div>
            </div>
            <div className="form-group">
              <label>{t('Тип кабеля')}</label>
              <select value={pointForm.cable_type} onChange={e => setPointForm({ ...pointForm, cable_type: e.target.value })}>
                <option value="">{t('Авто по нагрузке')}</option>
                {cables.map(m => <option key={m.id} value={m.name}>{m.name}</option>)}
              </select>
            </div>
            <div className="form-group">
              <label>{t('Метраж кабеля на 1 шт')}</label>
              <input type="number" step={0.5} value={pointForm.cable_length_m} onChange={e => setPointForm({ ...pointForm, cable_length_m: +e.target.value })} />
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowAddPoint(false)}>{t('Отмена')}</button>
              <button className="btn btn-primary" onClick={submitPoint}>{t('Добавить')}</button>
            </div>
          </div>
        </div>
      )}

      {showAddPanel && (
        <div className="modal-overlay" onClick={() => setShowAddPanel(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{t('Позиция щитка')}</div>
            <div className="form-group">
              <label>{t('Из каталога')}</label>
              <select value={panelForm.material_id} onChange={e => setPanelForm({ ...panelForm, material_id: e.target.value })}>
                <option value="">{t('Выберите')}</option>
                {panelMats.map(m => (
                  <option key={m.id} value={m.id}>
                    [{PRODUCT_TYPE_LABELS[m.product_type || 'other'] || m.product_type}] {m.brand ? `${m.brand} — ` : ''}{m.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>{t('Количество')}</label>
              <input type="number" min={1} value={panelForm.quantity} onChange={e => setPanelForm({ ...panelForm, quantity: +e.target.value })} />
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowAddPanel(false)}>{t('Отмена')}</button>
              <button className="btn btn-primary" disabled={!panelForm.material_id} onClick={submitPanel}>{t('Добавить')}</button>
            </div>
          </div>
        </div>
      )}

      {showAddCons && (
        <div className="modal-overlay" onClick={() => setShowAddCons(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{consForm.item_group === 'terminal' ? t('Клемма / оконечивание') : t('Расходный материал')}</div>
            <div className="form-group">
              <label>{t('Из каталога')}</label>
              <select value={consForm.material_id} onChange={e => setConsForm({ ...consForm, material_id: e.target.value })}>
                <option value="">{t('Выберите')}</option>
                {(consForm.item_group === 'terminal' ? terminalMats : consMats).map(m => (
                  <option key={m.id} value={m.id}>
                    [{PRODUCT_TYPE_LABELS[m.product_type || 'other'] || m.product_type}] {m.brand ? `${m.brand} — ` : ''}{m.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>{t('Количество')}</label>
              <input type="number" step={0.1} value={consForm.quantity} onChange={e => setConsForm({ ...consForm, quantity: +e.target.value })} />
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowAddCons(false)}>{t('Отмена')}</button>
              <button className="btn btn-primary" disabled={!consForm.material_id} onClick={submitCons}>{t('Добавить')}</button>
            </div>
          </div>
        </div>
      )}

      {showAddWork && (
        <div className="modal-overlay" onClick={() => setShowAddWork(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{t('Новая работа')}</div>
            <div className="form-group">
              <label>{t('Из прайса работ')}</label>
              <input
                className="input"
                placeholder={t('Поиск в прайсе…')}
                value={workCatalogQ}
                onChange={e => setWorkCatalogQ(e.target.value)}
                style={{ marginBottom: 8 }}
              />
              <select
                value={workCatalogId === '' ? '' : String(workCatalogId)}
                onChange={e => pickWorkFromCatalog(e.target.value ? Number(e.target.value) : '')}
              >
                <option value="">{t('— выбрать или ввести вручную —')}</option>
                {filteredWorkCatalog.map(w => (
                  <option key={w.id} value={w.id}>
                    {w.section}: {w.name} — {fmtMoney(w.price)}/{w.unit}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>{t('Наименование')}</label>
              <input value={workForm.name} onChange={e => setWorkForm({ ...workForm, name: e.target.value })} placeholder={t('Штробление, установка...')} autoFocus />
            </div>
            <div className="form-row">
              <div className="form-group">
                <label>{t('Ед.')}</label>
                <input value={workForm.unit} onChange={e => setWorkForm({ ...workForm, unit: e.target.value })} />
              </div>
              <div className="form-group">
                <label>{t('Объём')}</label>
                <input type="number" step={0.1} value={workForm.quantity} onChange={e => setWorkForm({ ...workForm, quantity: +e.target.value })} />
              </div>
            </div>
            <div className="form-group">
              <label>{t('Цена за ед.')}</label>
              <input type="number" value={workForm.unit_price} onChange={e => setWorkForm({ ...workForm, unit_price: +e.target.value })} />
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowAddWork(false)}>{t('Отмена')}</button>
              <button className="btn btn-primary" disabled={!workForm.name.trim()} onClick={submitWork}>{t('Добавить')}</button>
            </div>
          </div>
        </div>
      )}

      {showAddMaterial && (
        <div className="modal-overlay" onClick={() => setShowAddMaterial(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{t('Материал в комнату')}</div>
            <div className="form-group">
              <label>{t('Из каталога')}</label>
              <input
                className="input"
                placeholder={t('Поиск в каталоге…')}
                value={materialCatalogQ}
                onChange={e => setMaterialCatalogQ(e.target.value)}
                style={{ marginBottom: 8 }}
              />
              <select
                value={materialCatalogId === '' ? '' : String(materialCatalogId)}
                onChange={e => pickMaterialFromCatalog(e.target.value ? Number(e.target.value) : '')}
              >
                <option value="">{t('— выбрать или ввести вручную —')}</option>
                {filteredMaterialCatalog.map(m => (
                  <option key={m.id} value={m.id}>
                    {m.name} — {fmtMoney(m.price_standard)}/{m.unit}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>{t('Наименование')}</label>
              <input value={materialForm.name} onChange={e => setMaterialForm({ ...materialForm, name: e.target.value })} placeholder={t('Розетка, провод...')} autoFocus />
            </div>
            <div className="form-row">
              <div className="form-group">
                <label>{t('Ед.')}</label>
                <input value={materialForm.unit} onChange={e => setMaterialForm({ ...materialForm, unit: e.target.value })} />
              </div>
              <div className="form-group">
                <label>{t('Кол-во')}</label>
                <input type="number" step={0.1} value={materialForm.quantity} onChange={e => setMaterialForm({ ...materialForm, quantity: +e.target.value })} />
              </div>
            </div>
            <div className="form-group">
              <label>{t('Цена за ед.')}</label>
              <input type="number" value={materialForm.unit_price} onChange={e => setMaterialForm({ ...materialForm, unit_price: +e.target.value })} />
            </div>
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowAddMaterial(false)}>{t('Отмена')}</button>
              <button className="btn btn-primary" disabled={!materialForm.name.trim()} onClick={submitRoomMaterial}>{t('Добавить')}</button>
            </div>
          </div>
        </div>
      )}

      {accessOpen && (
        <div className="modal-overlay" onClick={() => setAccessOpen(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{t('Состав бригады')}</div>
            <p style={{ color: 'var(--muted)', fontSize: 13, marginTop: 0 }}>
              {t('Менеджер объекта выбирает сотрудников бригады. Только они увидят объект в своём кабинете (просмотр).')}
            </p>
            {employees.length === 0 ? (
              <div className="empty" style={{ padding: 16 }}>{t('Нет активных сотрудников. Создайте учётку с ролью «Сотрудник».')}</div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 280, overflow: 'auto' }}>
                {employees.map(emp => (
                  <label key={emp.id} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 14 }}>
                    <input
                      type="checkbox"
                      checked={accessIds.includes(emp.id)}
                      onChange={e => {
                        setAccessIds(ids => e.target.checked ? [...ids, emp.id] : ids.filter(x => x !== emp.id))
                      }}
                      style={{ width: 'auto' }}
                    />
                    {emp.full_name || emp.username}
                  </label>
                ))}
              </div>
            )}
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setAccessOpen(false)}>{t('Отмена')}</button>
              <button className="btn btn-primary" disabled={accessSaving} onClick={saveAccess}>
                {accessSaving ? '...' : tk('save')}
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  )
}


/** Комплект РД по ГОСТ: шифр комплекта, состав, предупреждения проверки оформления */
function GostSetBar({ project, canEdit, info, busy, onCode, ss = false }: {
  project: Project; canEdit: boolean; info: GostExtra | null; busy: boolean; onCode: (code: string) => void; ss?: boolean
}) {
  const [code, setCode] = useState(project.doc_code ?? '')
  useEffect(() => { setCode(project.doc_code ?? '') }, [project.doc_code])
  const problems = info?.problems ?? []
  return (
    <div className="gost-bar">
      <div className="gost-bar-row">
        <label className="gost-code">
          <span>{t('Шифр комплекта')}</span>
          <input value={code} disabled={!canEdit || busy} placeholder={ss ? t('ОБ{v0}.СС', { v0: project.id }) : t('ОБ{v0}.ЭОМ', { v0: project.id })} maxLength={60}
            onChange={e => setCode(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') onCode(code.trim()) }}
            onBlur={() => { if (code.trim() !== (project.doc_code ?? '')) onCode(code.trim()) }} />
        </label>
        <p className="gost-hint">
          {ss
            ? t('Шифр сетей связи — {v0}.СС. Титул, общие данные, структурная схема, ', { v0: (project.doc_code || `ОБ${project.id}.ЭОМ`).replace(/\.?(ЭОМ|СС)$/, '') })
              + t('планы сетей связи, по каждому шкафу — расположение оборудования и электропитание, кроссировка, ')
              + t('соединения, кабельный журнал, спецификация.')
            : t('Титул, общие данные, планы по этажам с трассами и коробками, однолинейная схема щита, распаечные коробки, ')
              + t('кабельный журнал, спецификация.')}
          {' '}{t('PDF — для печати, DXF — для AutoCAD (каждый лист на своей вкладке).')}
        </p>
      </div>
      {info?.font_missing && (
        <div className="gost-warn">
          {t('Шрифт ГОСТ (ISOCPEUR) не загружен — PDF собран черновым шрифтом, DXF в порядке. Загрузите ISOCPEUR.TTF в «Настройки → Документы».')}
        </div>
      )}
      {problems.length > 0 && (
        <details className="gost-warn">
          <summary>{t('Проверка оформления: замечаний')} {problems.length}</summary>
          <ul>{problems.map((p, i) => <li key={i}>{p}</li>)}</ul>
        </details>
      )}
    </div>
  )
}
