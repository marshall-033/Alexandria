import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { useMobileUI } from '../useMobileUI'
import { useAuth } from '../auth'
import { Material, fmtMoney } from '../types'
import { t } from '../i18n'
const UNITS = ['шт', 'м', 'м²', 'кг', 'упак', 'компл', 'л', 'рулон']
type Category = { id: number; name: string; sort_order?: number }
type FormState = {
  folder: string; newFolder: string; name: string; unit: string
  unitOther: string; price: string; brand: string; sku: string
}
const emptyForm = (folder: string): FormState => ({
  folder, newFolder: '', name: '', unit: 'шт', unitOther: '', price: '', brand: '', sku: '',
})
function Actions({ name, onEdit, onDelete, vertical }: {
  name: string; onEdit: () => void; onDelete: () => void; vertical?: boolean
}) {
  return (
    <span className={vertical ? 'cat2-mactions' : 'cat2-row-actions'}>
      <button type="button" className="cat2-icon-btn" title={t('Редактировать')}
        aria-label={t('Редактировать {v0}', { v0: name })} onClick={onEdit}>✎</button>
      <button type="button" className="cat2-icon-btn cat2-danger" title={t('Удалить')}
        aria-label={t('Удалить {v0}', { v0: name })} onClick={onDelete}>✕</button>
    </span>
  )
}
export default function Catalog() {
  const native = useMobileUI()
  const { can } = useAuth()
  const canEdit = can('catalog.edit')
  const [materials, setMaterials] = useState<Material[]>([])
  const [categories, setCategories] = useState<Category[]>([])
  const [selectedFolder, setSelectedFolder] = useState<number | null>(null)
  const [search, setSearch] = useState('')
  const [pageError, setPageError] = useState('')
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<Material | null>(null)
  const [form, setForm] = useState<FormState>(() => emptyForm(''))
  const [saving, setSaving] = useState(false)
  const [modalError, setModalError] = useState('')
  const [folderModal, setFolderModal] = useState<{ mode: 'create' | 'rename'; id?: number } | null>(null)
  const [folderName, setFolderName] = useState('')
  const [folderBusy, setFolderBusy] = useState(false)
  const [folderError, setFolderError] = useState('')
  const setField = (key: keyof FormState, value: string) => setForm(f => ({ ...f, [key]: value }))
  const load = useCallback(async () => {
    const [ms, cs] = await Promise.all([api.materials.list(), api.materials.categories()])
    setMaterials(ms)
    setCategories(cs)
  }, [])
  useEffect(() => {
    load().catch(e => setPageError(e instanceof Error ? e.message : t('Не удалось загрузить каталог')))
  }, [load])
  const counts = useMemo(() => {
    const map = new Map<number, number>()
    for (const m of materials) map.set(m.category_id, (map.get(m.category_id) || 0) + 1)
    return map
  }, [materials])
  const visible = useMemo(() => {
    const q = search.trim().toLowerCase()
    return materials.filter(m => {
      if (selectedFolder !== null && m.category_id !== selectedFolder) return false
      if (!q) return true
      return m.name.toLowerCase().includes(q)
        || (m.brand || '').toLowerCase().includes(q)
        || (m.sku || '').toLowerCase().includes(q)
    })
  }, [materials, selectedFolder, search])
  const sections = useMemo(() => {
    if (selectedFolder !== null) {
      const cat = categories.find(c => c.id === selectedFolder)
      return [{ id: selectedFolder, name: cat?.name || 'Без папки', items: visible }]
    }
    const order = new Map(categories.map((c, i) => [c.id, i]))
    const buckets = new Map<number, Material[]>()
    for (const m of visible) {
      const list = buckets.get(m.category_id) || []
      list.push(m)
      buckets.set(m.category_id, list)
    }
    return [...buckets.entries()]
      .sort((a, b) => (order.get(a[0]) ?? 1e9) - (order.get(b[0]) ?? 1e9))
      .map(([id, items]) => ({ id, name: categories.find(c => c.id === id)?.name || 'Без папки', items }))
  }, [visible, selectedFolder, categories])
  const openCreate = () => {
    setEditing(null)
    setForm(emptyForm(selectedFolder !== null ? String(selectedFolder) : ''))
    setModalError('')
    setModalOpen(true)
  }
  const openEdit = (m: Material) => {
    const known = UNITS.includes(m.unit)
    setEditing(m)
    setForm({
      folder: String(m.category_id), newFolder: '', name: m.name,
      unit: known ? m.unit : 'other', unitOther: known ? '' : m.unit,
      price: String(m.price_standard), brand: m.brand || '', sku: m.sku || '',
    })
    setModalError('')
    setModalOpen(true)
  }
  const closeModal = () => { if (!saving) setModalOpen(false) }
  const saveMaterial = async () => {
    const name = form.name.trim()
    const unit = form.unit === 'other' ? form.unitOther.trim() : form.unit
    if (!name) { setModalError(t('Укажите, что за материал')); return }
    if (form.folder === '') { setModalError(t('Выберите папку')); return }
    if (!unit) { setModalError(t('Укажите единицу измерения')); return }
    if (form.price.trim() === '' || !Number.isFinite(Number(form.price)) || Number(form.price) < 0) { setModalError(t('Укажите цену')); return }
    if (form.folder === 'new' && form.newFolder.trim().length < 2) { setModalError(t('Укажите название новой папки')); return }
    const price = Number(form.price)
    const brand = form.brand.trim()
    const sku = form.sku.trim()
    setSaving(true)
    setModalError('')
    setPageError('')
    let createdFolder = false
    try {
      let categoryId: number
      if (form.folder === 'new') {
        categoryId = (await api.materials.createCategory({ name: form.newFolder.trim() })).id
        createdFolder = true
      } else {
        categoryId = Number(form.folder)
      }
      if (editing) {
        await api.materials.update(editing.id, { category_id: categoryId, name, unit, price, brand, sku })
      } else {
        await api.materials.create({
          category_id: categoryId, name, unit, price,
          ...(brand ? { brand } : {}), ...(sku ? { sku } : {}),
        })
      }
      setModalOpen(false)
      void load().catch(e => setPageError(e instanceof Error ? e.message : t('Не удалось обновить каталог')))
    } catch (e) {
      setModalError(e instanceof Error ? e.message : t('Не удалось сохранить материал'))
      if (createdFolder) void load().catch(() => null)
    } finally {
      setSaving(false)
    }
  }
  const removeMaterial = async (m: Material) => {
    if (!confirm(t('Удалить «{v0}»?', { v0: m.name }))) return
    setPageError('')
    try {
      await api.materials.delete(m.id)
      await load()
    } catch (e) {
      setPageError(e instanceof Error ? e.message : t('Не удалось удалить материал'))
    }
  }
  const openFolderCreate = () => { setFolderName(''); setFolderError(''); setFolderModal({ mode: 'create' }) }
  const openFolderRename = (c: Category) => {
    setFolderName(c.name); setFolderError(''); setFolderModal({ mode: 'rename', id: c.id })
  }
  const closeFolderModal = () => { if (!folderBusy) setFolderModal(null) }
  const saveFolder = async () => {
    if (!folderModal) return
    const name = folderName.trim()
    if (name.length < 2) return
    setFolderBusy(true)
    setFolderError('')
    try {
      if (folderModal.mode === 'rename' && folderModal.id != null) {
        await api.materials.renameCategory(folderModal.id, name)
      } else {
        await api.materials.createCategory({ name })
      }
      setFolderModal(null)
      await load()
    } catch (e) {
      setFolderError(e instanceof Error ? e.message : t('Не удалось сохранить папку'))
    } finally {
      setFolderBusy(false)
    }
  }
  const removeFolder = async (c: Category) => {
    if ((counts.get(c.id) || 0) > 0) return
    if (!confirm(t('Удалить папку «{v0}»?', { v0: c.name }))) return
    setPageError('')
    try {
      await api.materials.deleteCategory(c.id)
      if (selectedFolder === c.id) setSelectedFolder(null)
      await load()
    } catch (e) {
      setPageError(e instanceof Error ? e.message : t('Не удалось удалить папку'))
    }
  }
  const cols = canEdit ? 4 : 3
  const allFolderBtn = (chip: boolean) => (
    <button type="button" className={`${chip ? 'cat2-chip' : 'cat2-folder'}${selectedFolder === null ? ' active' : ''}`} onClick={() => setSelectedFolder(null)}>
      {chip ? <>{t('Все материалы')} <span className="cat2-chip-count">{materials.length}</span></> : <><span className="cat2-folder-name">{t('Все материалы')}</span><span className="cat2-folder-count">{materials.length}</span></>}
    </button>
  )
  const searchBox = (
    <div className="cat2-search">
      <input value={search} onChange={e => setSearch(e.target.value)}
        placeholder={t('Поиск по названию, бренду, артикулу')} />
    </div>
  )
  const folderList = (
    <>
      <div className="cat2-folder-row">{allFolderBtn(false)}</div>
      {categories.map(c => {
        const count = counts.get(c.id) || 0
        return (
          <div key={c.id} className="cat2-folder-row">
            <button type="button" className={`cat2-folder${selectedFolder === c.id ? ' active' : ''}`}
              onClick={() => setSelectedFolder(c.id)}>
              <span className="cat2-folder-name">{c.name}</span>
              <span className="cat2-folder-count">{count}</span>
            </button>
            {canEdit && (
              <span className="cat2-folder-actions">
                <button type="button" className="cat2-icon-btn" title={t('Переименовать папку')}
                  aria-label={t('Переименовать {v0}', { v0: c.name })} onClick={() => openFolderRename(c)}>✎</button>
                <button type="button" className="cat2-icon-btn cat2-danger"
                  title={count > 0 ? t('Нельзя удалить непустую папку') : t('Удалить папку')}
                  aria-label={t('Удалить {v0}', { v0: c.name })} disabled={count > 0}
                  onClick={() => void removeFolder(c)}>✕</button>
              </span>
            )}
          </div>
        )
      })}
    </>
  )
  const chips = (
    <div className="cat2-chips">
      {allFolderBtn(true)}
      {categories.map(c => (
        <button key={c.id} type="button" className={`cat2-chip${selectedFolder === c.id ? ' active' : ''}`}
          onClick={() => setSelectedFolder(c.id)}>
          {c.name} <span className="cat2-chip-count">{counts.get(c.id) || 0}</span>
        </button>
      ))}
    </div>
  )
  const desktopTable = (
    <div className="card cat2-table-card">
      <div className="cat2-table-wrap">
        <table className="cat2-table">
          <thead>
            <tr>
              <th>{t('Наименование')}</th><th>{t('Ед.')}</th><th className="num">{t('Цена')}</th>
              {canEdit && <th aria-label={t('Действия')} />}
            </tr>
          </thead>
          <tbody>
            {sections.map(section => (
              <Fragment key={section.id}>
                {selectedFolder === null && (
                  <tr className="cat2-group-row">
                    <td colSpan={cols}>{section.name} <span>· {section.items.length}</span></td>
                  </tr>
                )}
                {section.items.map(m => (
                  <tr key={m.id}>
                    <td>
                      {canEdit ? (
                        <button type="button" className="cat2-name-btn" onClick={() => openEdit(m)}>{m.name}</button>
                      ) : <span>{m.name}</span>}
                      {(m.brand || m.sku) && (
                        <div className="cat2-meta">{[m.brand, m.sku].filter(Boolean).join(' · ')}</div>
                      )}
                    </td>
                    <td>{m.unit}</td>
                    <td className="num">{fmtMoney(m.price_standard)}</td>
                    {canEdit && (
                      <td className="cat2-actions">
                        <Actions name={m.name} onEdit={() => openEdit(m)} onDelete={() => void removeMaterial(m)} />
                      </td>
                    )}
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
  const mobileList = (
    <div>
      {sections.map(section => (
        <div key={section.id} className="cat2-msection">
          {selectedFolder === null && (
            <div className="cat2-mgroup">{section.name} <span>· {section.items.length}</span></div>
          )}
          <div className="cat2-mlist">
            {section.items.map(m => (
              <div key={m.id} className="cat2-mcard">
                <div className="cat2-mmain">
                  {canEdit ? (
                    <button type="button" className="cat2-name-btn" onClick={() => openEdit(m)}>{m.name}</button>
                  ) : <div>{m.name}</div>}
                  {(m.brand || m.sku) && (
                    <div className="cat2-meta">{[m.brand, m.sku].filter(Boolean).join(' · ')}</div>
                  )}
                </div>
                <div className="cat2-mright">
                  <div className="cat2-mprice">{fmtMoney(m.price_standard)}</div>
                  <div className="cat2-munit">{m.unit}</div>
                </div>
                {canEdit && (
                  <Actions vertical name={m.name} onEdit={() => openEdit(m)} onDelete={() => void removeMaterial(m)} />
                )}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
  const empty = <div className="card cat2-empty">{t('Ничего не найдено')}</div>
  return (
    <div>
      <div className="card-header" style={{ marginBottom: 18 }}>
        <h1 className="page-title" style={{ margin: 0 }}>{t('Каталог материалов')}</h1>
        {canEdit && <button type="button" className="btn btn-primary" onClick={openCreate}>{t('+ Материал')}</button>}
      </div>
      {pageError && <div className="cat2-error" style={{ marginBottom: 12 }}>{pageError}</div>}
      {native ? (
        <>
          {chips}
          {canEdit && (
            <button type="button" className="cat2-link-btn" style={{ marginBottom: 8 }}
              onClick={openFolderCreate}>{t('+ Папка')}</button>
          )}
          {searchBox}
          {visible.length > 0 ? mobileList : empty}
        </>
      ) : (
        <div className="cat2-layout">
          <aside className="card cat2-side">
            <div className="cat2-side-title">{t('Папки')}</div>
            <div className="cat2-folder-list">{folderList}</div>
            {canEdit && (
              <button type="button" className="cat2-link-btn" onClick={openFolderCreate}>{t('+ Папка')}</button>
            )}
          </aside>
          <div className="cat2-main">
            {searchBox}
            {visible.length > 0 ? desktopTable : empty}
          </div>
        </div>
      )}
      {modalOpen && (
        <div className="modal-overlay" onClick={closeModal}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{editing ? t('Материал') : t('Новый материал')}</div>
            <div className="form-group">
              <label>{t('Папка')}</label>
              <select value={form.folder} onChange={e => setField('folder', e.target.value)}>
                <option value="">{t('Выберите папку')}</option>
                {categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                <option value="new">{t('+ Новая папка…')}</option>
              </select>
              {form.folder === 'new' && (
                <input style={{ marginTop: 8 }} value={form.newFolder}
                  onChange={e => setField('newFolder', e.target.value)}
                  placeholder={t('Название новой папки')} autoFocus />
              )}
            </div>
            <div className="form-group">
              <label>{t('Что за материал')}</label>
              <input value={form.name} onChange={e => setField('name', e.target.value)}
                placeholder={t('Например: Кабель ВВГнг-LS 3×2,5')} autoFocus={form.folder !== 'new'} />
            </div>
            <div className="form-row">
              <div className="form-group">
                <label>{t('Ед. изм.')}</label>
                <select value={form.unit} onChange={e => setField('unit', e.target.value)}>
                  {UNITS.map(u => <option key={u} value={u}>{t(u)}</option>)}
                  <option value="other">{t('другая…')}</option>
                </select>
                {form.unit === 'other' && (
                  <input style={{ marginTop: 8 }} value={form.unitOther}
                    onChange={e => setField('unitOther', e.target.value)} placeholder={t('Своя единица')} />
                )}
              </div>
              <div className="form-group">
                <label>{t('Цена, ₽')}</label>
                <input type="number" min={0} required value={form.price}
                  onChange={e => setField('price', e.target.value)} placeholder="0" />
              </div>
            </div>
            <details className="cat2-details">
              <summary>{t('Бренд и артикул (необязательно)')}</summary>
              <div className="form-row" style={{ marginTop: 10 }}>
                <div className="form-group">
                  <label>{t('Бренд')}</label>
                  <input value={form.brand} onChange={e => setField('brand', e.target.value)} />
                </div>
                <div className="form-group">
                  <label>{t('Артикул')}</label>
                  <input value={form.sku} onChange={e => setField('sku', e.target.value)} />
                </div>
              </div>
              <p className="cat2-hint">{t('Артикул нужен, чтобы Александрия сама сверяла цену у поставщиков')}</p>
            </details>
            {modalError && <div className="cat2-error">{modalError}</div>}
            <div className="modal-actions">
              <button type="button" className="btn btn-secondary" disabled={saving} onClick={closeModal}>
                {t('Отмена')}
              </button>
              <button type="button" className="btn btn-primary"
                disabled={saving || !form.name.trim() || form.folder === ''
                  || (form.folder === 'new' && form.newFolder.trim().length < 2)}
                onClick={() => void saveMaterial()}>
                {saving ? t('Сохранение…') : t('Сохранить')}
              </button>
            </div>
          </div>
        </div>
      )}
      {folderModal && (
        <div className="modal-overlay" onClick={closeFolderModal}>
          <div className="modal" onClick={e => e.stopPropagation()} style={{ maxWidth: 400 }}>
            <div className="modal-title">{folderModal.mode === 'rename' ? t('Переименовать папку') : t('Новая папка')}</div>
            <div className="form-group">
              <label>{t('Название')}</label>
              <input value={folderName} onChange={e => setFolderName(e.target.value)}
                placeholder={t('Например: Кабель')} autoFocus
                onKeyDown={e => { if (e.key === 'Enter') void saveFolder() }} />
            </div>
            {folderError && <div className="cat2-error">{folderError}</div>}
            <div className="modal-actions">
              <button type="button" className="btn btn-secondary" disabled={folderBusy}
                onClick={closeFolderModal}>{t('Отмена')}</button>
              <button type="button" className="btn btn-primary"
                disabled={folderBusy || folderName.trim().length < 2} onClick={() => void saveFolder()}>
                {folderBusy ? '…' : folderModal.mode === 'rename' ? t('Сохранить') : t('Создать')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
