import { FormEvent, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import UserAvatar from '../components/UserAvatar'
import { useSyncReload } from '../realtime'
import { ChatMessage, ChatSummary, ProjectSummary } from '../types'
import { t } from '../i18n'

export default function Chats() {
  const { user, canEdit } = useAuth()
  const navigate = useNavigate()
  const [chats, setChats] = useState<ChatSummary[]>([])
  const [chatQuery, setChatQuery] = useState('')
  const [directory, setDirectory] = useState<{ id: number; username: string; full_name?: string; role: string; avatar_url?: string | null }[]>([])
  const [activeId, setActiveId] = useState<number | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [text, setText] = useState('')
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [attachProjectId, setAttachProjectId] = useState<number | ''>('')
  const [showNew, setShowNew] = useState(false)
  const [replyTo, setReplyTo] = useState<ChatMessage | null>(null)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [menuId, setMenuId] = useState<number | null>(null)
  const [headMenuOpen, setHeadMenuOpen] = useState(false)
  const [deletingChat, setDeletingChat] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const loadChats = useCallback(async () => {
    const list = await api.chats.list()
    setChats(list)
  }, [])

  const loadMessages = useCallback(async (chatId: number) => {
    const msgs = await api.chats.messages(chatId)
    setMessages(msgs)
    setChats(prev => prev.map(c => (c.id === chatId ? { ...c, unread_count: 0 } : c)))
  }, [])

  useSyncReload(() => {
    loadChats()
    if (activeId) loadMessages(activeId)
  }, ['chats'])

  useEffect(() => {
    loadChats()
    api.chats.directory().then(setDirectory)
    if (canEdit) api.projects.list().then(setProjects)
  }, [loadChats, canEdit])

  useEffect(() => {
    if (!activeId) return
    setReplyTo(null)
    setEditingId(null)
    setText('')
    setMenuId(null)
    setHeadMenuOpen(false)
    loadMessages(activeId)
    const tt = setInterval(() => loadMessages(activeId), 5000)
    return () => clearInterval(tt)
  }, [activeId, loadMessages])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  useEffect(() => {
    if (!menuId && !headMenuOpen) return
    const close = () => {
      setMenuId(null)
      setHeadMenuOpen(false)
    }
    window.addEventListener('click', close)
    return () => window.removeEventListener('click', close)
  }, [menuId, headMenuOpen])

  const openPeer = async (userId: number) => {
    const chat = await api.chats.open(userId)
    setShowNew(false)
    await loadChats()
    setActiveId(chat.id)
  }

  const cancelComposeExtras = () => {
    setReplyTo(null)
    setEditingId(null)
  }

  const startReply = (m: ChatMessage) => {
    if (m.is_deleted) return
    setEditingId(null)
    setReplyTo(m)
    setMenuId(null)
    inputRef.current?.focus()
  }

  const startEdit = (m: ChatMessage) => {
    if (m.is_deleted || m.author_id !== user?.id) return
    setReplyTo(null)
    setEditingId(m.id)
    setText(m.body)
    setMenuId(null)
    inputRef.current?.focus()
  }

  const removeMessage = async (m: ChatMessage) => {
    if (!activeId || m.author_id !== user?.id || m.is_deleted) return
    setMenuId(null)
    if (!window.confirm(t('Удалить сообщение у обоих участников?'))) return
    await api.chats.remove(activeId, m.id)
    if (editingId === m.id) {
      setEditingId(null)
      setText('')
    }
    if (replyTo?.id === m.id) setReplyTo(null)
    await loadMessages(activeId)
    await loadChats()
  }

  const send = async (e?: FormEvent) => {
    e?.preventDefault()
    if (!activeId) return
    const body = text.trim()
    if (editingId) {
      if (!body) return
      await api.chats.edit(activeId, editingId, body)
      setEditingId(null)
      setText('')
      await loadMessages(activeId)
      await loadChats()
      return
    }
    if (!body && !attachProjectId) return
    await api.chats.send(
      activeId,
      body,
      attachProjectId === '' ? undefined : Number(attachProjectId),
      replyTo?.id,
    )
    setText('')
    setAttachProjectId('')
    setReplyTo(null)
    await loadMessages(activeId)
    await loadChats()
  }

  const deleteChat = async () => {
    if (!activeId || !user) return
    if (!window.confirm(t('Удалить диалог? Сообщения исчезнут из списка и из ленты у обоих участников.'))) return
    setDeletingChat(true)
    try {
      await api.chats.deleteChat(activeId)
      setActiveId(null)
      setMessages([])
      setReplyTo(null)
      setEditingId(null)
      setMenuId(null)
      await loadChats()
    } finally {
      setDeletingChat(false)
    }
  }

  const active = chats.find(c => c.id === activeId)
  const editingMsg = editingId ? messages.find(m => m.id === editingId) : null
  const filteredChats = (() => {
    const q = chatQuery.trim().toLowerCase()
    if (!q) return chats
    return chats.filter(c => {
      const hay = [c.peer_name, c.title, c.last_message, `чат #${c.id}`]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
      return hay.includes(q)
    })
  })()

  return (
    <div>
      <div className="card-header" style={{ marginBottom: 16 }}>
        <h1 className="page-title" style={{ margin: 0 }}>{t('Чаты')}</h1>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>{t('+ Диалог')}</button>
      </div>

      <div className="chat-layout">
        <div className="card chat-list" style={{ padding: 0 }}>
          <div className="chat-list-search">
            <input
              value={chatQuery}
              onChange={e => setChatQuery(e.target.value)}
              placeholder={t('Поиск по чатам…')}
              aria-label={t('Поиск по чатам')}
            />
          </div>
          {chats.length === 0 ? (
            <div className="empty" style={{ padding: 20 }}>{t('Нет диалогов')}</div>
          ) : filteredChats.length === 0 ? (
            <div className="empty" style={{ padding: 20 }}>{t('Ничего не найдено')}</div>
          ) : (
            filteredChats.map(c => (
              <button
                key={c.id}
                type="button"
                className={`chat-list-item${activeId === c.id ? ' active' : ''}`}
                onClick={() => setActiveId(c.id)}
              >
                <div className="chat-list-item-inner">
                  <UserAvatar
                    name={c.peer_name || c.title}
                    src={c.peer_avatar_url}
                    size={40}
                  />
                  <div className="chat-list-item-body">
                    <div className="chat-list-row">
                      <strong>{c.peer_name || c.title || t('Чат #{v0}', { v0: c.id })}</strong>
                      {(c.unread_count ?? 0) > 0 && (
                        <span className="chat-unread-badge">{c.unread_count}</span>
                      )}
                    </div>
                    <div className="chat-preview">{c.last_message || '—'}</div>
                  </div>
                </div>
              </button>
            ))
          )}
        </div>

        <div className="card chat-thread">
          {!activeId ? (
            <div className="empty">{t('Выберите диалог или создайте новый')}</div>
          ) : (
            <>
              <div className="chat-thread-head">
                <div className="chat-thread-head-row">
                  <div className="chat-thread-peer">
                    <UserAvatar
                      name={active?.peer_name || active?.title}
                      src={active?.peer_avatar_url}
                      size={36}
                    />
                    <span>{active?.peer_name || active?.title || t('Чат #{v0}', { v0: activeId })}</span>
                  </div>
                  <div className="chat-head-menu">
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      aria-label={t('Действия диалога')}
                      onClick={e => {
                        e.stopPropagation()
                        setHeadMenuOpen(v => !v)
                      }}
                    >
                      ⋯
                    </button>
                    {headMenuOpen && (
                      <div className="chat-head-menu-pop" onClick={e => e.stopPropagation()}>
                        {active?.peer_id && (
                          <button
                            type="button"
                            onClick={() => {
                              setHeadMenuOpen(false)
                              navigate(`/profile/${active.peer_id}`)
                            }}
                          >
                            {t('Открыть профиль')}
                          </button>
                        )}
                        <button
                          type="button"
                          className="danger"
                          disabled={deletingChat}
                          onClick={() => {
                            setHeadMenuOpen(false)
                            void deleteChat()
                          }}
                        >
                          {deletingChat ? t('Удаляю…') : t('Удалить диалог')}
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </div>
              <div className="chat-messages">
                {messages.map(m => {
                  const mine = m.author_id === user?.id
                  const deleted = !!m.is_deleted
                  return (
                    <div
                      key={m.id}
                      id={`chat-msg-${m.id}`}
                      className={`chat-bubble-row${mine ? ' mine' : ''}`}
                    >
                      {!mine && (
                        <UserAvatar name={m.author_name} src={m.author_avatar_url} size={28} />
                      )}
                      <div
                        className={`chat-bubble${mine ? ' mine' : ''}${deleted ? ' deleted' : ''}`}
                      >
                      {!deleted && m.reply_to_id && (
                        <button
                          type="button"
                          className="chat-reply-quote"
                          onClick={() => {
                            document.getElementById(`chat-msg-${m.reply_to_id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
                          }}
                        >
                          <span className="chat-reply-quote-author">{m.reply_to_author_name || t('Сообщение')}</span>
                          <span className="chat-reply-quote-body">
                            {m.reply_to_deleted ? t('Сообщение удалено') : (m.reply_to_body || '…')}
                          </span>
                        </button>
                      )}
                      <div className="chat-bubble-top">
                        <div className="chat-meta">
                          {m.author_name} · {new Date(m.created_at).toLocaleString('ru-RU')}
                          {!deleted && m.edited_at && <span className="chat-edited"> {t('· изменено')}</span>}
                        </div>
                        {!deleted && (
                          <div className="chat-msg-actions">
                            <button
                              type="button"
                              className="chat-msg-action"
                              title={t('Ответить')}
                              onClick={e => { e.stopPropagation(); startReply(m) }}
                            >
                              ↪
                            </button>
                            {mine && (
                              <button
                                type="button"
                                className="chat-msg-action"
                                title={t('Ещё')}
                                onClick={e => {
                                  e.stopPropagation()
                                  setMenuId(menuId === m.id ? null : m.id)
                                }}
                              >
                                ···
                              </button>
                            )}
                            {menuId === m.id && mine && (
                              <div className="chat-msg-menu" onClick={e => e.stopPropagation()}>
                                <button type="button" onClick={() => startEdit(m)}>{t('Изменить')}</button>
                                <button type="button" className="danger" onClick={() => removeMessage(m)}>{t('Удалить у обоих')}</button>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                      <div className={deleted ? 'chat-deleted-body' : undefined}>{m.body}</div>
                      {!deleted && m.project_id && (
                        <Link className="chat-project-card" to={`/projects/${m.project_id}`}>
                          {t('Объект:')} {m.project_name || `#${m.project_id}`} →
                        </Link>
                      )}
                      {mine && !deleted && m.is_read != null && (
                        <div className={`chat-read-status${m.is_read ? ' read' : ''}`}>
                          {m.is_read ? t('Прочитано') : t('Не прочитано')}
                        </div>
                      )}
                    </div>
                    </div>
                  )
                })}
                <div ref={bottomRef} />
              </div>
              {(replyTo || editingMsg) && (
                <div className="chat-compose-banner">
                  <div className="chat-compose-banner-text">
                    <strong>{editingMsg ? t('Редактирование') : t('Ответ: {v0}', { v0: replyTo?.author_name || '' })}</strong>
                    <span>{editingMsg ? editingMsg.body : (replyTo?.is_deleted ? t('Сообщение удалено') : replyTo?.body)}</span>
                  </div>
                  <button type="button" className="chat-compose-banner-close" onClick={cancelComposeExtras} aria-label={t('Отмена')}>×</button>
                </div>
              )}
              <form className="chat-compose" onSubmit={send}>
                {canEdit && !editingId && (
                  <select
                    value={attachProjectId}
                    onChange={e => setAttachProjectId(e.target.value ? Number(e.target.value) : '')}
                    style={{ maxWidth: 220 }}
                  >
                    <option value="">{t('Прикрепить объект…')}</option>
                    {projects.map(p => (
                      <option key={p.id} value={p.id}>{p.name}</option>
                    ))}
                  </select>
                )}
                <input
                  ref={inputRef}
                  value={text}
                  onChange={e => setText(e.target.value)}
                  placeholder={editingId ? t('Изменить сообщение…') : replyTo ? t('Ответ…') : t('Сообщение…')}
                  style={{ flex: 1 }}
                />
                <button className="btn btn-primary" type="submit">
                  {editingId ? t('Сохранить') : t('Отправить')}
                </button>
              </form>
            </>
          )}
        </div>
      </div>

      {showNew && (
        <div className="modal-overlay" onClick={() => setShowNew(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <div className="modal-title">{t('Новый диалог')}</div>
            {directory.length === 0 ? (
              <div className="empty">{t('Нет доступных пользователей')}</div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 320, overflow: 'auto' }}>
                {directory.map(u => (
                  <button
                    key={u.id}
                    type="button"
                    className="btn btn-secondary chat-directory-item"
                    style={{ justifyContent: 'flex-start' }}
                    onClick={() => openPeer(u.id)}
                  >
                    <UserAvatar name={u.full_name || u.username} src={u.avatar_url} size={28} />
                    <span>
                      {u.full_name || u.username}
                      <span style={{ color: 'var(--muted)', marginLeft: 8, fontSize: 12 }}>{u.role}</span>
                    </span>
                  </button>
                ))}
              </div>
            )}
            <div className="modal-actions">
              <button className="btn btn-secondary" onClick={() => setShowNew(false)}>{t('Закрыть')}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
