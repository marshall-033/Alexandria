import { useMemo, useState } from 'react'
import {
  HANDBOOK_ARTICLES,
  HANDBOOK_CATEGORIES,
  HandbookArticle,
  HandbookBlock,
  HandbookCategoryId,
  handbookCategoryName,
} from '../handbook/articles'
import { t } from '../i18n'

function BlockView({ block }: { block: HandbookBlock }) {
  if (block.type === 'h') return <h3 className="hb-h">{block.text}</h3>
  if (block.type === 'p') return <p className="hb-p">{block.text}</p>
  if (block.type === 'note') return <div className="hb-note">{block.text}</div>
  if (block.type === 'norm') return <div className="hb-norm">{block.text}</div>
  return (
    <ul className="hb-ul">
      {block.items.map((item, i) => (
        <li key={i}>{item}</li>
      ))}
    </ul>
  )
}

function ArticleView({
  article,
  onBack,
}: {
  article: HandbookArticle
  onBack: () => void
}) {
  return (
    <div className="hb-article">
      <button type="button" className="btn btn-secondary btn-sm hb-back" onClick={onBack}>
        {t('← К списку')}
      </button>
      <div className="hb-article-meta">
        <span className="hb-chip">{handbookCategoryName(article.category)}</span>
        {article.norms.map(n => (
          <span key={n} className="hb-chip hb-chip-muted">{n}</span>
        ))}
      </div>
      <h2 className="hb-article-title">{article.title}</h2>
      <p className="hb-article-summary">{article.summary}</p>
      <div className="hb-article-body">
        {article.body.map((b, i) => (
          <BlockView key={i} block={b} />
        ))}
      </div>
    </div>
  )
}

export default function Handbook() {
  const [category, setCategory] = useState<HandbookCategoryId | 'all'>('all')
  const [search, setSearch] = useState('')
  const [activeId, setActiveId] = useState<string | null>(null)

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return HANDBOOK_ARTICLES.filter(a => {
      if (category !== 'all' && a.category !== category) return false
      if (!q) return true
      const hay = `${a.title} ${a.summary} ${a.norms.join(' ')}`.toLowerCase()
      return hay.includes(q)
    })
  }, [category, search])

  const active = activeId ? HANDBOOK_ARTICLES.find(a => a.id === activeId) : null

  if (active) {
    return (
      <div>
        <div className="page-title">{t('Справочник')}</div>
        <div className="card hb-card">
          <ArticleView article={active} onBack={() => setActiveId(null)} />
        </div>
      </div>
    )
  }

  return (
    <div>
      <div className="page-title">{t('Справочник')}</div>
      <p className="hb-intro">
        {t('Краткие рабочие статьи по прокладке, креплению и оконечиванию кабеля — выдержки и ориентиры по ПУЭ, СП и ГОСТ. Всё внутри Alexandria, без перехода на сторонние сайты.')}
      </p>

      <div className="card" style={{ marginBottom: 14 }}>
        <div className="hb-toolbar">
          <input
            className="input"
            placeholder={t('Поиск по статьям…')}
            value={search}
            onChange={e => setSearch(e.target.value)}
            style={{ maxWidth: 320 }}
          />
          <div className="hb-cats">
            {HANDBOOK_CATEGORIES.map(c => (
              <button
                key={c.id}
                type="button"
                className={`btn btn-sm type-chip ${category === c.id ? 'btn-primary' : 'btn-secondary'}`}
                onClick={() => setCategory(c.id)}
              >
                {c.name}
              </button>
            ))}
          </div>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="empty">{t('Ничего не найдено')}</div>
      ) : (
        <div className="hb-list">
          {filtered.map(a => (
            <button
              key={a.id}
              type="button"
              className="card hb-list-item"
              onClick={() => setActiveId(a.id)}
            >
              <div className="hb-list-top">
                <span className="hb-chip">{handbookCategoryName(a.category)}</span>
                <span className="hb-list-norms">{a.norms.join(' · ')}</span>
              </div>
              <div className="hb-list-title">{a.title}</div>
              <div className="hb-list-summary">{a.summary}</div>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
