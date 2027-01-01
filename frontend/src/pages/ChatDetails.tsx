import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
    addParticipant,
    getChat,
    getChatAvatar,
    getParticipants,
    leaveChat,
    removeParticipant,
    updateChat,
} from '../api/chats'
import type { ChatResponse } from '../api/chats'
import { getUserAvatar, getUserProfile } from '../api/users'
import type { UserProfileResponse } from '../api/types'
import ChatSidebar from '../components/chat/ChatSidebar'
import type { Participant } from '../components/chat/chat.types'
import {
    getParticipantInitial,
    getParticipantUserId,
    normalizeParticipantId,
} from '../components/chat/chat.utils'
import './ChatDetails.css'

function getErrorMessage(cause: unknown): string {
    const error = cause as {
        response?: { data?: { detail?: unknown } | string }
        message?: string
    }
    const detail = error.response?.data
    if (typeof detail === 'string') return detail
    if (detail && typeof detail === 'object' && typeof detail.detail === 'string') {
        return detail.detail
    }
    return error.message || 'Не удалось загрузить информацию о чате'
}

export default function ChatDetails() {
    const navigate = useNavigate()
    const { chatId = '' } = useParams()
    const currentUserId = localStorage.getItem('user_id') || ''
    const normalizedCurrentUserId = normalizeParticipantId(currentUserId)
    const avatarUrlsRef = useRef<Record<string, string>>({})

    const [chat, setChat] = useState<ChatResponse | null>(null)
    const [participants, setParticipants] = useState<Participant[]>([])
    const [privateProfile, setPrivateProfile] = useState<UserProfileResponse | null>(null)
    const [privateAvatar, setPrivateAvatar] = useState<string | null>(null)
    const [userAvatarUrls, setUserAvatarUrls] = useState<Record<string, string>>({})
    const [onlineUsers, setOnlineUsers] = useState<Set<string>>(new Set())
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState<string | null>(null)
    const [isEditingChat, setIsEditingChat] = useState(false)
    const [editingTitle, setEditingTitle] = useState('')
    const [editingDescription, setEditingDescription] = useState('')
    const [editingAvatar, setEditingAvatar] = useState<File | null>(null)
    const [editingAvatarPreview, setEditingAvatarPreview] = useState<string | null>(null)
    const [loadingEditingAvatar, setLoadingEditingAvatar] = useState(false)
    const [savingChat, setSavingChat] = useState(false)

    const isGroupChat = chat?.is_group === true
    const currentParticipant = participants.find(
        participant =>
            normalizeParticipantId(getParticipantUserId(participant)) ===
            normalizedCurrentUserId
    )
    const canManageChat =
        currentParticipant?.role === 'owner' ||
        currentParticipant?.role === 'admin'
    const isChatOwner = currentParticipant?.role === 'owner'
    const privateParticipant = !isGroupChat
        ? participants.find(
              participant =>
                  normalizeParticipantId(getParticipantUserId(participant)) !==
                  normalizedCurrentUserId
          )
        : null
    const privateUserId = privateParticipant
        ? getParticipantUserId(privateParticipant)
        : ''
    const privateAlias = privateProfile?.contacts?.find(
        contact => contact.contact_user_id === privateProfile.id
    )?.alias?.trim()
    const privateName =
        privateAlias ||
        privateProfile?.username ||
        privateProfile?.phone_number ||
        privateParticipant?.user?.username ||
        'Пользователь'

    useEffect(() => {
        if (!chatId) {
            return
        }

        let cancelled = false
        const loadDetails = async () => {
            try {
                setLoading(true)
                setError(null)
                setChat(null)
                setParticipants([])
                setPrivateProfile(null)
                setPrivateAvatar(null)
                setUserAvatarUrls({})
                const loadedChat = await getChat(chatId)
                const loadedParticipants = await getParticipants(chatId)

                if (cancelled) return
                setChat(loadedChat)
                setParticipants(loadedParticipants)

                const nextOnlineUsers = new Set<string>()
                loadedParticipants.forEach(participant => {
                    const userId = normalizeParticipantId(
                        getParticipantUserId(participant)
                    )
                    if (userId && participant.user?.is_online) {
                        nextOnlineUsers.add(userId)
                    }
                })
                setOnlineUsers(nextOnlineUsers)

                if (!loadedChat.is_group) {
                    const otherParticipant = loadedParticipants.find(
                        participant =>
                            normalizeParticipantId(
                                getParticipantUserId(participant)
                            ) !== normalizedCurrentUserId
                    )
                    const otherUserId = otherParticipant
                        ? getParticipantUserId(otherParticipant)
                        : ''

                    if (otherUserId) {
                        try {
                            const profile = await getUserProfile(otherUserId)
                            if (!cancelled) setPrivateProfile(profile)
                        } catch {
                            // The chat remains usable even when profile details are unavailable.
                            if (!cancelled) setPrivateProfile(null)
                        }
                    }
                }
            } catch (cause) {
                if (!cancelled) setError(getErrorMessage(cause))
            } finally {
                if (!cancelled) setLoading(false)
            }
        }

        void loadDetails()
        return () => {
            cancelled = true
        }
    }, [chatId, currentUserId, normalizedCurrentUserId])

    useEffect(() => {
        if (!privateUserId) return

        let cancelled = false
        void getUserAvatar(privateUserId)
            .then(url => {
                if (cancelled) {
                    URL.revokeObjectURL(url)
                    return
                }
                setPrivateAvatar(url)
            })
            .catch(() => setPrivateAvatar(null))

        return () => {
            cancelled = true
        }
    }, [privateUserId])

    useEffect(() => {
        if (!isGroupChat || participants.length === 0) return

        let cancelled = false
        const loadAvatars = async () => {
            const userIds = Array.from(
                new Set(
                    participants
                        .map(getParticipantUserId)
                        .filter(Boolean)
                )
            )
            const results = await Promise.all(
                userIds.map(async userId => {
                    try {
                        return { userId, url: await getUserAvatar(userId) }
                    } catch {
                        return null
                    }
                })
            )
            if (cancelled) {
                results.forEach(result => {
                    if (result) URL.revokeObjectURL(result.url)
                })
                return
            }
            const loaded = results.filter(
                (result): result is { userId: string; url: string } => result !== null
            )
            loaded.forEach(result => {
                avatarUrlsRef.current[result.userId] = result.url
            })
            setUserAvatarUrls(current => ({
                ...current,
                ...Object.fromEntries(loaded.map(result => [result.userId, result.url])),
            }))
        }

        void loadAvatars()
        return () => {
            cancelled = true
        }
    }, [isGroupChat, participants])

    useEffect(() => () => {
        Object.values(avatarUrlsRef.current).forEach(url => URL.revokeObjectURL(url))
        if (privateAvatar) URL.revokeObjectURL(privateAvatar)
    }, [privateAvatar])

    const handleAddParticipant = async (contactId: string) => {
        if (!chatId || !contactId) return false
        try {
            await addParticipant(chatId, contactId)
            setParticipants(await getParticipants(chatId))
            return true
        } catch (cause) {
            setError(getErrorMessage(cause))
            return false
        }
    }

    const handleRemoveParticipant = async (participant: Participant) => {
        try {
            await removeParticipant(chatId, participant.id)
            setParticipants(current =>
                current.filter(item => item.id !== participant.id)
            )
        } catch (cause) {
            setError(getErrorMessage(cause))
        }
    }

    const handleLeaveChat = async () => {
        if (!window.confirm('Покинуть группу?')) return
        try {
            await leaveChat(chatId)
            navigate('/')
        } catch (cause) {
            setError(getErrorMessage(cause))
        }
    }

    const handleParticipantClick = (userId: string) => {
        navigate(userId === currentUserId ? '/profile' : `/profile/${userId}`)
    }

    const handleStartChatEdit = () => {
        setEditingTitle(chat?.title || '')
        setEditingDescription(chat?.description || '')
        setEditingAvatar(null)
        setEditingAvatarPreview(null)
        setIsEditingChat(true)
    }

    useEffect(() => {
        if (!isEditingChat || !isChatOwner || !isGroupChat) return

        let cancelled = false
        setLoadingEditingAvatar(true)
        void getChatAvatar(chatId)
            .then(url => {
                if (cancelled) {
                    URL.revokeObjectURL(url)
                    return
                }
                setEditingAvatarPreview(url)
            })
            .catch(() => {
                if (!cancelled) setEditingAvatarPreview(null)
            })
            .finally(() => {
                if (!cancelled) setLoadingEditingAvatar(false)
            })

        return () => {
            cancelled = true
        }
    }, [chatId, isChatOwner, isEditingChat, isGroupChat])

    useEffect(
        () => () => {
            if (editingAvatarPreview?.startsWith('blob:')) {
                URL.revokeObjectURL(editingAvatarPreview)
            }
        },
        [editingAvatarPreview]
    )

    const handleEditingAvatarChange = (
        event: React.ChangeEvent<HTMLInputElement>
    ) => {
        const file = event.target.files?.[0]
        event.target.value = ''
        if (!file) return
        if (!file.type.startsWith('image/')) {
            setError('Можно выбрать только изображение')
            return
        }
        if (file.size > 5 * 1024 * 1024) {
            setError('Размер изображения не должен превышать 5 МБ')
            return
        }
        if (editingAvatarPreview?.startsWith('blob:')) {
            URL.revokeObjectURL(editingAvatarPreview)
        }
        setEditingAvatar(file)
        setEditingAvatarPreview(URL.createObjectURL(file))
        setError(null)
    }

    const handleCancelChatEdit = () => {
        if (editingAvatarPreview?.startsWith('blob:')) {
            URL.revokeObjectURL(editingAvatarPreview)
        }
        setEditingAvatar(null)
        setEditingAvatarPreview(null)
        setIsEditingChat(false)
    }

    const handleSaveChat = async (event: React.FormEvent<HTMLFormElement>) => {
        event.preventDefault()
        const title = editingTitle.trim()
        if (!title) {
            setError('Название группы не может быть пустым')
            return
        }

        try {
            setSavingChat(true)
            setError(null)
            const updatedChat = await updateChat(chatId, {
                title,
                description: editingDescription.trim(),
                file: editingAvatar,
            })
            setChat(updatedChat)
            if (editingAvatarPreview?.startsWith('blob:')) {
                URL.revokeObjectURL(editingAvatarPreview)
            }
            setEditingAvatar(null)
            setEditingAvatarPreview(null)
            setIsEditingChat(false)
        } catch (cause) {
            setError(getErrorMessage(cause))
        } finally {
            setSavingChat(false)
        }
    }

    if (!chatId) {
        return (
            <div className="chat-details-page">
                <div className="chat-details-state chat-details-error">
                    <p>Не удалось определить чат</p>
                    <button type="button" onClick={() => navigate(-1)}>Назад</button>
                </div>
            </div>
        )
    }

    if (loading) {
        return <div className="chat-details-page"><div className="chat-details-state">Загрузка информации о чате…</div></div>
    }

    if (!chat) {
        return (
            <div className="chat-details-page">
                <div className="chat-details-state chat-details-error">
                    <p>{error || 'Чат не найден'}</p>
                    <button type="button" onClick={() => navigate(-1)}>Назад</button>
                </div>
            </div>
        )
    }

    return (
        <div className="chat-details-page">
            <div className="chat-details-card">
                <header className="chat-details-header">
                    <button type="button" className="profile-back-button" onClick={() => navigate(`/chat/${chatId}`)}>
                        ← К чату
                    </button>
                    <div>
                        <p className="chat-details-eyebrow">Информация о чате</p>
                        <h1>{isGroupChat ? chat.title || 'Группа' : privateName}</h1>
                        <p>{isGroupChat ? `${participants.length} участников` : 'Личный чат'}</p>
                    </div>
                    {isChatOwner && isGroupChat && !isEditingChat && (
                        <button
                            type="button"
                            className="chat-details-edit-button"
                            onClick={handleStartChatEdit}
                        >
                            Редактировать
                        </button>
                    )}
                </header>

                {error && <div className="profile-error" role="alert">{error}</div>}

                {isChatOwner && isGroupChat && isEditingChat && (
                    <form className="chat-details-edit-form" onSubmit={handleSaveChat}>
                        <div className="chat-details-edit-avatar">
                            <div className="chat-details-edit-avatar-preview">
                                {editingAvatarPreview ? (
                                    <img src={editingAvatarPreview} alt="Фото группы" />
                                ) : loadingEditingAvatar ? (
                                    <span>Загрузка…</span>
                                ) : (
                                    <span>{(chat.title || 'Г').charAt(0).toUpperCase()}</span>
                                )}
                            </div>
                            <label className="chat-details-edit-avatar-button">
                                Изменить фото
                                <input
                                    type="file"
                                    accept="image/*"
                                    onChange={handleEditingAvatarChange}
                                    disabled={savingChat}
                                />
                            </label>
                            <span>До 5 МБ</span>
                        </div>
                        <div className="chat-details-edit-fields">
                            <label>
                                Название
                                <input
                                    value={editingTitle}
                                    onChange={event => setEditingTitle(event.target.value)}
                                    disabled={savingChat}
                                    autoFocus
                                />
                            </label>
                            <label>
                                Описание
                                <textarea
                                    value={editingDescription}
                                    onChange={event => setEditingDescription(event.target.value)}
                                    disabled={savingChat}
                                    rows={3}
                                />
                            </label>
                        </div>
                        <div className="chat-details-edit-actions">
                            <button type="submit" disabled={savingChat}>
                                {savingChat ? 'Сохранение…' : 'Сохранить'}
                            </button>
                            <button
                                type="button"
                                onClick={handleCancelChatEdit}
                                disabled={savingChat}
                            >
                                Отмена
                            </button>
                        </div>
                    </form>
                )}

                {isGroupChat && (
                    <section className="chat-details-description" aria-label="Описание чата">
                        <p className="chat-details-section-label">Описание</p>
                        <p>{chat.description?.trim() || 'Описание не добавлено'}</p>
                    </section>
                )}

                {isGroupChat ? (
                    <ChatSidebar
                        chatId={chatId}
                        currentUserId={currentUserId}
                        participants={participants}
                        onlineUsers={onlineUsers}
                        userAvatarUrls={userAvatarUrls}
                        canManage={canManageChat}
                        onAddParticipant={handleAddParticipant}
                        onRemoveParticipant={handleRemoveParticipant}
                        onLeaveChat={() => void handleLeaveChat()}
                        onParticipantClick={handleParticipantClick}
                    />
                ) : (
                    <section className="private-chat-profile">
                        <div className="private-chat-profile-avatar">
                            {privateAvatar ? (
                                <img src={privateAvatar} alt={privateName} />
                            ) : (
                                privateParticipant
                                    ? getParticipantInitial(privateParticipant)
                                    : '?'
                            )}
                        </div>
                        <div className="private-chat-profile-content">
                            <h2>{privateName}</h2>
                            {privateAlias && <span className="private-chat-alias">Имя в контактах</span>}
                            <dl>
                                <div><dt>Имя пользователя</dt><dd>{privateProfile?.username || '—'}</dd></div>
                                <div><dt>Телефон</dt><dd>{privateProfile?.phone_number || '—'}</dd></div>
                                <div><dt>О себе</dt><dd>{privateProfile?.description || 'Нет описания'}</dd></div>
                            </dl>
                            {privateUserId && (
                                <button type="button" onClick={() => navigate(`/profile/${privateUserId}`)}>
                                    Открыть профиль
                                </button>
                            )}
                        </div>
                    </section>
                )}
            </div>
        </div>
    )
}
