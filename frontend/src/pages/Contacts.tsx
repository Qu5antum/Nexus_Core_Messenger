import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import {
    createContact,
    deleteContact,
    getContacts,
    searchContacts,
    updateContact,
} from '../api/contacts'
import type { UserContact } from '../api/contacts'
import { createPrivateChat } from '../api/chats'
import { getUserAvatar } from '../api/users'
import './Contacts.css'

type ApiError = {
    response?: {
        data?: {
            detail?: unknown
        } | string
    }
    message?: string
}

function getErrorMessage(error: unknown): string {
    const apiError = error as ApiError
    const detail = apiError?.response?.data
    if (typeof detail === 'string') return detail
    if (detail && typeof detail === 'object' && typeof detail.detail === 'string') {
        return detail.detail
    }
    return apiError?.message || 'Не удалось выполнить запрос. Попробуйте ещё раз.'
}

function getContactName(contact: UserContact): string {
    return contact.alias?.trim() || contact.contact_user.username
}

export default function Contacts() {
    const navigate = useNavigate()
    const [contacts, setContacts] = useState<UserContact[]>([])
    const [avatarUrls, setAvatarUrls] = useState<Record<string, string>>({})
    const [loading, setLoading] = useState(true)
    const [saving, setSaving] = useState(false)
    const [searching, setSearching] = useState(false)
    const [error, setError] = useState<string | null>(null)
    const [phoneNumber, setPhoneNumber] = useState('')
    const [newAlias, setNewAlias] = useState('')
    const [searchQuery, setSearchQuery] = useState('')
    const [editingId, setEditingId] = useState<string | null>(null)
    const [editingAlias, setEditingAlias] = useState('')
    const [busyContactId, setBusyContactId] = useState<string | null>(null)
    const [startingChatContactId, setStartingChatContactId] = useState<string | null>(null)
    const avatarUrlsRef = useRef<Record<string, string>>({})

    const loadContacts = useCallback(async () => {
        setLoading(true)
        setError(null)
        try {
            setContacts(await getContacts())
        } catch (cause) {
            setError(getErrorMessage(cause))
        } finally {
            setLoading(false)
        }
    }, [])

    useEffect(() => {
        void loadContacts()
    }, [loadContacts])

    useEffect(() => {
        let cancelled = false
        const contactsWithoutLoadedAvatar = contacts.filter(contact =>
            !avatarUrlsRef.current[contact.contact_user_id]
        )

        for (const contact of contactsWithoutLoadedAvatar) {
            void getUserAvatar(contact.contact_user_id)
                .then(url => {
                    if (cancelled) {
                        URL.revokeObjectURL(url)
                        return
                    }
                    avatarUrlsRef.current[contact.contact_user_id] = url
                    setAvatarUrls(current => ({
                        ...current,
                        [contact.contact_user_id]: url,
                    }))
                })
                .catch(() => {
                })
        }

        return () => {
            cancelled = true
        }
    }, [contacts])

    useEffect(() => () => {
        Object.values(avatarUrlsRef.current).forEach(URL.revokeObjectURL)
        avatarUrlsRef.current = {}
    }, [])

    const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
        event.preventDefault()
        const phone = phoneNumber.trim()
        if (!phone) {
            setError('Введите номер телефона пользователя.')
            return
        }

        setSaving(true)
        setError(null)
        try {
            await createContact({
                phone_number: phone,
                alias: newAlias.trim() || null,
            })
            setPhoneNumber('')
            setNewAlias('')
            setContacts(await getContacts())
        } catch (cause) {
            setError(getErrorMessage(cause))
        } finally {
            setSaving(false)
        }
    }

    const handleSearch = async (event: FormEvent<HTMLFormElement>) => {
        event.preventDefault()
        const query = searchQuery.trim()
        if (!query) {
            await loadContacts()
            return
        }

        setSearching(true)
        setError(null)
        try {
            setContacts(await searchContacts(query))
        } catch (cause) {
            setError(getErrorMessage(cause))
        } finally {
            setSearching(false)
        }
    }

    const clearSearch = async () => {
        setSearchQuery('')
        await loadContacts()
    }

    const beginEdit = (contact: UserContact) => {
        setEditingId(contact.id)
        setEditingAlias(contact.alias || '')
        setError(null)
    }

    const handleUpdate = async (contact: UserContact) => {
        setBusyContactId(contact.id)
        setError(null)
        try {
            const alias = editingAlias.trim() || null
            await updateContact(contact.id, alias)
            setContacts(current => current.map(item =>
                item.id === contact.id ? { ...item, alias } : item
            ))
            setEditingId(null)
            setEditingAlias('')
        } catch (cause) {
            setError(getErrorMessage(cause))
        } finally {
            setBusyContactId(null)
        }
    }

    const handleDelete = async (contact: UserContact) => {
        const name = getContactName(contact)
        if (!window.confirm(`Удалить контакт «${name}»?`)) return

        setBusyContactId(contact.id)
        setError(null)
        try {
            await deleteContact(contact.id)
            setContacts(current => current.filter(item => item.id !== contact.id))
            if (editingId === contact.id) setEditingId(null)
        } catch (cause) {
            setError(getErrorMessage(cause))
        } finally {
            setBusyContactId(null)
        }
    }

    const handleStartChat = async (contact: UserContact) => {
        setStartingChatContactId(contact.id)
        setError(null)
        try {
            const chat = await createPrivateChat(contact.id)
            window.dispatchEvent(new Event('messenger:chats-updated'))
            navigate(`/chat/${chat.id}`)
        } catch (cause) {
            setError(getErrorMessage(cause))
        } finally {
            setStartingChatContactId(null)
        }
    }

    return (
        <section className="contacts-page" aria-labelledby="contacts-title">
            <header className="contacts-header">
                <div className="contacts-heading-icon" aria-hidden="true">☎</div>
                <div>
                    <p className="contacts-eyebrow">АДРЕСНАЯ КНИГА</p>
                    <h1 id="contacts-title">Контакты</h1>
                    <p className="contacts-subtitle">Ваши люди — всегда под рукой</p>
                </div>
                <span className="contacts-count">{contacts.length}</span>
            </header>

            <div className="contacts-content">
                <form className="contact-create-card" onSubmit={handleCreate}>
                    <div className="contact-create-copy">
                        <span className="contact-create-icon" aria-hidden="true">☎</span>
                        <div>
                            <h2>Добавить контакт</h2>
                            <p>Найдите пользователя по номеру телефона</p>
                        </div>
                    </div>
                    <div className="contact-create-fields">
                        <label>
                            <span>Номер телефона</span>
                            <input
                                type="tel"
                                autoComplete="tel"
                                placeholder="+1 555 000 0000"
                                value={phoneNumber}
                                onChange={event => setPhoneNumber(event.target.value)}
                                required
                            />
                        </label>
                        <label>
                            <span>Имя для контакта <small>необязательно</small></span>
                            <input
                                type="text"
                                placeholder="Например, Алексей"
                                value={newAlias}
                                onChange={event => setNewAlias(event.target.value)}
                                maxLength={100}
                            />
                        </label>
                        <button type="submit" disabled={saving || !phoneNumber.trim()}>
                            {saving ? 'Добавление…' : 'Добавить'}
                        </button>
                    </div>
                </form>

                {error && (
                    <div className="contacts-error" role="alert">
                        <span>{error}</span>
                        <button type="button" onClick={() => setError(null)} aria-label="Закрыть сообщение">×</button>
                    </div>
                )}

                <div className="contacts-list-heading">
                    <div>
                        <h2>Мои контакты</h2>
                        <p>Управляйте именами и списком контактов</p>
                    </div>
                    <form className="contacts-search" onSubmit={event => void handleSearch(event)}>
                        <input
                            type="search"
                            aria-label="Поиск контактов"
                            placeholder="Имя, номер или псевдоним"
                            value={searchQuery}
                            onChange={event => setSearchQuery(event.target.value)}
                        />
                        <button type="submit" disabled={searching}>
                            {searching ? 'Ищем…' : 'Найти'}
                        </button>
                        {searchQuery && (
                            <button type="button" onClick={() => void clearSearch()}>
                                Сбросить
                            </button>
                        )}
                    </form>
                </div>

                {loading ? (
                    <div className="contacts-state"><span className="contacts-spinner" />Загружаем контакты…</div>
                ) : contacts.length === 0 ? (
                    <div className="contacts-empty">
                        <div className="contacts-empty-icon" aria-hidden="true">☎</div>
                        <h3>Пока нет контактов</h3>
                        <p>Добавьте человека по номеру телефона — он появится здесь.</p>
                    </div>
                ) : (
                    <div className="contacts-list">
                        {contacts.map(contact => {
                            const name = getContactName(contact)
                            const isEditing = editingId === contact.id
                            const isBusy = busyContactId === contact.id
                            return (
                                <article className="contact-card" key={contact.id}>
                                    <div className="contact-avatar" aria-hidden="true">
                                        {avatarUrls[contact.contact_user_id] ? (
                                            <img
                                                src={avatarUrls[contact.contact_user_id]}
                                                alt=""
                                            />
                                        ) : (
                                            <svg viewBox="0 0 24 24" className="contact-default-avatar" aria-hidden="true">
                                                <path d="M12 12a4.25 4.25 0 1 0 0-8.5 4.25 4.25 0 0 0 0 8.5Zm0 2c-4.2 0-7.5 2.12-7.5 4.75V21h15v-2.25C19.5 16.12 16.2 14 12 14Z" />
                                            </svg>
                                        )}
                                    </div>
                                    <div className="contact-main">
                                        {isEditing ? (
                                            <>
                                                <label className="contact-edit-label" htmlFor={`contact-alias-${contact.id}`}>Имя контакта</label>
                                                <input
                                                    id={`contact-alias-${contact.id}`}
                                                    className="contact-alias-input"
                                                    value={editingAlias}
                                                    onChange={event => setEditingAlias(event.target.value)}
                                                    onKeyDown={event => {
                                                        if (event.key === 'Enter') {
                                                            event.preventDefault()
                                                            void handleUpdate(contact)
                                                        }
                                                        if (event.key === 'Escape') setEditingId(null)
                                                    }}
                                                    placeholder={`Пусто — будет отображаться ${contact.contact_user.username}`}
                                                    maxLength={100}
                                                    autoFocus
                                                />
                                                <span className="contact-phone">{contact.contact_user.phone_number}</span>
                                            </>
                                        ) : (
                                            <>
                                                <h3>{name}</h3>
                                                <p className="contact-phone">{contact.contact_user.phone_number}</p>
                                                {contact.alias?.trim() && contact.alias.trim() !== contact.contact_user.username && (
                                                    <span className="contact-username">Профиль: {contact.contact_user.username}</span>
                                                )}
                                            </>
                                        )}
                                    </div>
                                    <div className="contact-actions">
                                        {isEditing ? (
                                            <>
                                                <button type="button" className="contact-action-save" onClick={() => void handleUpdate(contact)} disabled={isBusy}>
                                                    {isBusy ? 'Сохранение…' : 'Сохранить'}
                                                </button>
                                                <button type="button" className="contact-action-quiet" onClick={() => setEditingId(null)} disabled={isBusy}>Отмена</button>
                                            </>
                                        ) : (
                                            <>
                                                <button
                                                    type="button"
                                                    className="contact-action-message"
                                                    onClick={() => void handleStartChat(contact)}
                                                    disabled={startingChatContactId === contact.id}
                                                    aria-label={`Написать ${name}`}
                                                >
                                                    {startingChatContactId === contact.id ? 'Открываем…' : 'Написать'}
                                                </button>
                                                <button type="button" className="contact-action-quiet" onClick={() => beginEdit(contact)} disabled={isBusy} aria-label={`Изменить ${name}`} title="Изменить alias">Изменить</button>
                                                <button type="button" className="contact-action-delete" onClick={() => void handleDelete(contact)} disabled={isBusy} aria-label={`Удалить ${name}`} title="Удалить контакт">Удалить</button>
                                            </>
                                        )}
                                    </div>
                                </article>
                            )
                        })}
                    </div>
                )}
            </div>
        </section>
    )
}
