import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { searchParticipantsInChat } from '../../api/chats'
import { getContacts, searchContacts } from '../../api/contacts'
import type { UserContact } from '../../api/contacts'
import type { Participant } from './chat.types'
import './ChatSidebar.css'
import {
    formatLastSeen,
    getParticipantInitial,
    getParticipantName,
    getParticipantUserId,
    normalizeParticipantId,
} from './chat.utils'

type ChatSidebarProps = {
    chatId: string
    currentUserId: string
    participants: Participant[]
    onlineUsers: Set<string>
    userAvatarUrls: Record<string, string>
    canManage: boolean
    onAddParticipant: (contactId: string) => Promise<boolean>
    onRemoveParticipant: (participant: Participant) => void
    onLeaveChat: () => void
    onParticipantClick: (userId: string) => void
}

function getContactName(contact: UserContact): string {
    return contact.alias?.trim() || contact.contact_user.username
}

function getParticipantRoleLabel(role: Participant['role']): string {
    switch (role) {
        case 'owner':
            return 'Владелец'
        case 'admin':
            return 'Администратор'
        default:
            return 'Участник'
    }
}

export default function ChatSidebar({
    chatId,
    currentUserId,
    participants,
    onlineUsers,
    userAvatarUrls,
    canManage,
    onAddParticipant,
    onRemoveParticipant,
    onLeaveChat,
    onParticipantClick,
}: ChatSidebarProps) {
    const [participantSearch, setParticipantSearch] = useState('')
    const [searchResults, setSearchResults] = useState<Participant[] | null>(null)
    const [isSearching, setIsSearching] = useState(false)
    const [searchError, setSearchError] = useState('')
    const [isAddOpen, setIsAddOpen] = useState(false)
    const [contacts, setContacts] = useState<UserContact[]>([])
    const [contactsLoading, setContactsLoading] = useState(false)
    const [contactsRequested, setContactsRequested] = useState(false)
    const [contactsError, setContactsError] = useState('')
    const [contactSearch, setContactSearch] = useState('')
    const [searchedContacts, setSearchedContacts] = useState<UserContact[] | null>(null)
    const [contactSearchLoading, setContactSearchLoading] = useState(false)
    const [addingContactId, setAddingContactId] = useState<string | null>(null)
    const [addSuccess, setAddSuccess] = useState('')

    const loadContacts = async () => {
        setContactsRequested(true)
        setContactsLoading(true)
        setContactsError('')
        try {
            setContacts(await getContacts())
        } catch {
            setContactsError('Не удалось загрузить контакты. Попробуйте ещё раз.')
        } finally {
            setContactsLoading(false)
        }
    }

    const handleParticipantSearch = async (event: FormEvent<HTMLFormElement>) => {
        event.preventDefault()
        const username = participantSearch.trim()
        if (!username || isSearching) return

        setIsSearching(true)
        setSearchError('')
        try {
            const results = await searchParticipantsInChat(chatId, username)
            setSearchResults(results)
        } catch (error) {
            const responseError = error as {
                response?: { data?: { detail?: string } }
            }
            setSearchResults([])
            setSearchError(
                responseError.response?.data?.detail ||
                    'Не удалось выполнить поиск участников'
            )
        } finally {
            setIsSearching(false)
        }
    }

    const clearParticipantSearch = () => {
        setParticipantSearch('')
        setSearchResults(null)
        setSearchError('')
    }

    const existingUserIds = new Set(
        participants.map(getParticipantUserId).filter(Boolean)
    )
    const sourceContacts = searchedContacts ?? contacts
    const availableContacts = sourceContacts.filter(contact =>
        contact.contact_user_id !== currentUserId &&
        !existingUserIds.has(contact.contact_user_id)
    )

    const handleContactSearch = async (value: string) => {
        setContactSearch(value)
        const query = value.trim()
        setContactsError('')
        if (!query) {
            setSearchedContacts(null)
            return
        }

        setContactSearchLoading(true)
        try {
            setSearchedContacts(await searchContacts(query))
        } catch {
            setSearchedContacts([])
            setContactsError('Не удалось выполнить поиск контактов. Попробуйте ещё раз.')
        } finally {
            setContactSearchLoading(false)
        }
    }

    const handleAddContact = async (contact: UserContact) => {
        setAddingContactId(contact.id)
        setContactsError('')
        setAddSuccess('')
        try {
            const added = await onAddParticipant(contact.id)
            if (added) setAddSuccess(`«${getContactName(contact)}» добавлен в группу`)
            else setContactsError('Не удалось добавить участника. Попробуйте ещё раз.')
        } catch {
            setContactsError('Не удалось добавить участника. Попробуйте ещё раз.')
        } finally {
            setAddingContactId(null)
        }
    }

    return (
        <aside className="chat-sidebar">
            <div className="sidebar-section">
                <div className="sidebar-section-header">
                    <h3>Участники</h3>
                    <span>{participants.length}</span>
                </div>
                <form
                    className="participant-search"
                    onSubmit={event => void handleParticipantSearch(event)}
                >
                    <input
                        type="search"
                        aria-label="Поиск участников по имени"
                        placeholder="Имя пользователя"
                        value={participantSearch}
                        onChange={event => {
                            setParticipantSearch(event.target.value)
                            setSearchResults(null)
                            setSearchError('')
                        }}
                    />
                    <button type="submit" disabled={!participantSearch.trim() || isSearching}>
                        Найти
                    </button>
                    {(participantSearch || searchResults !== null || searchError) && (
                        <button
                            type="button"
                            className="participant-search-clear"
                            onClick={clearParticipantSearch}
                        >
                            Сброс
                        </button>
                    )}
                </form>
                <div className="participants-list">
                    {isSearching ? (
                        <div className="participant-search-message" role="status">
                            Ищем участников…
                        </div>
                    ) : searchError ? (
                        <div className="participant-search-message error" role="alert">
                            {searchError}
                        </div>
                    ) : (searchResults ?? participants).length === 0 ? (
                        <div className="participant-search-message">
                            Участники не найдены
                        </div>
                    ) : (searchResults ?? participants).map(participant => {
                        const userId = getParticipantUserId(participant)
                        const isCurrent = userId === currentUserId
                        const avatarUrl = userAvatarUrls[userId]
                        const name = getParticipantName(participant)
                        const isOnline =
                            onlineUsers.has(normalizeParticipantId(userId)) ||
                            participant.user?.is_online === true

                        return (
                            <div key={participant.id} className="participant">
                                <div
                                    className="participant-info"
                                    role="button"
                                    tabIndex={0}
                                    onClick={() => onParticipantClick(userId)}
                                    onKeyDown={event => {
                                        if (event.key === 'Enter') onParticipantClick(userId)
                                    }}
                                >
                                    <div className="participant-avatar">
                                        {avatarUrl ? (
                                            <img src={avatarUrl} alt={name} />
                                        ) : (
                                            <span>{getParticipantInitial(participant)}</span>
                                        )}
                                        {isOnline && <span className="online-indicator" />}
                                    </div>
                                    <div className="participant-details">
                                        <span className="participant-name">{name}</span>
                                        <span className={`participant-role role-${participant.role}`}>
                                            {getParticipantRoleLabel(participant.role)}
                                        </span>
                                        {isCurrent ? (
                                            <span className="participant-current">Вы</span>
                                        ) : isOnline ? (
                                            <span className="participant-status online">В сети</span>
                                        ) : (
                                            <span className="participant-status offline">
                                                {formatLastSeen(participant.user?.last_seen_at)}
                                            </span>
                                        )}
                                    </div>
                                </div>
                                {canManage && !isCurrent && userId && (
                                    <button
                                        type="button"
                                        className="participant-remove"
                                        onClick={event => {
                                            event.stopPropagation()
                                            onRemoveParticipant(participant)
                                        }}
                                    >
                                        Удалить
                                    </button>
                                )}
                            </div>
                        )
                    })}
                </div>
            </div>

            {canManage && (
                <section className="sidebar-section add-participant-section" aria-labelledby="add-participant-title">
                    <div className="add-participant-heading">
                        <button
                            type="button"
                            className="add-participant-toggle"
                            aria-expanded={isAddOpen}
                            aria-controls="group-contact-picker"
                            onClick={() => {
                                const shouldOpen = !isAddOpen
                                setIsAddOpen(shouldOpen)
                                setAddSuccess('')
                                if (shouldOpen && !contactsRequested) void loadContacts()
                            }}
                        >
                            <span aria-hidden="true">{isAddOpen ? '−' : '+'}</span>
                            {isAddOpen ? 'Скрыть' : 'Добавить участника'}
                        </button>
                    </div>

                    {isAddOpen && (
                        <div id="group-contact-picker" className="contact-picker">
                            {contactsLoading ? (
                                <div className="contact-picker-state" role="status">
                                    <span className="contact-picker-spinner" aria-hidden="true" />
                                    Загружаем контакты…
                                </div>
                            ) : contactsError ? (
                                <div className="contact-picker-state contact-picker-error" role="alert">
                                    {contactsError}
                                    <button
                                        type="button"
                                        className="contact-picker-retry"
                                        onClick={() => void loadContacts()}
                                    >
                                        Попробовать снова
                                    </button>
                                </div>
                            ) : contacts.length === 0 ? (
                                <div className="contact-picker-empty">
                                    <span className="contact-picker-empty-icon" aria-hidden="true">♧</span>
                                    <strong>Контактов пока нет</strong>
                                    <span>Добавьте контакты, чтобы пригласить их в группу.</span>
                                    <Link to="/contacts">Перейти к контактам</Link>
                                </div>
                            ) : availableContacts.length === 0 ? (
                                <div className="contact-picker-empty">
                                    <strong>Все контакты уже в группе</strong>
                                    <span>Когда появятся новые контакты, их можно будет добавить сюда.</span>
                                </div>
                            ) : (
                                <>
                                    <label className="contact-picker-search">
                                        <span aria-hidden="true">⌕</span>
                                        <input
                                            type="search"
                                            aria-label="Поиск контактов"
                                            placeholder="Имя или номер телефона"
                                            value={contactSearch}
                                            onChange={event => void handleContactSearch(event.target.value)}
                                        />
                                    </label>
                                    <div className="contact-picker-list" role="list" aria-label="Контакты для добавления">
                                        {contactSearchLoading ? (
                                            <div className="contact-picker-state" role="status">Ищем контакты…</div>
                                        ) : availableContacts.length === 0 ? (
                                            <div className="contact-picker-state">Ничего не найдено</div>
                                        ) : availableContacts.map(contact => {
                                            const name = getContactName(contact)
                                            const adding = addingContactId === contact.id
                                            return (
                                                <div className="contact-picker-item" role="listitem" key={contact.id}>
                                                    <div className="contact-picker-avatar" aria-hidden="true">
                                                        {name.slice(0, 1).toLocaleUpperCase() || '?'}
                                                    </div>
                                                    <div className="contact-picker-details">
                                                        <strong>{name}</strong>
                                                        <span>{contact.contact_user.phone_number}</span>
                                                    </div>
                                                    <button
                                                        type="button"
                                                        className="contact-picker-add"
                                                        disabled={addingContactId !== null}
                                                        onClick={() => void handleAddContact(contact)}
                                                        aria-label={`Добавить ${name} в группу`}
                                                    >
                                                        {adding ? 'Добавляем…' : 'Добавить'}
                                                    </button>
                                                </div>
                                            )
                                        })}
                                    </div>
                                </>
                            )}
                            {addSuccess && <p className="contact-picker-success" role="status">{addSuccess}</p>}
                        </div>
                    )}
                </section>
            )}

            <div className="sidebar-actions">
                <button type="button" className="leave-chat-button" onClick={onLeaveChat}>
                    Покинуть группу
                </button>
            </div>
        </aside>
    )
}
