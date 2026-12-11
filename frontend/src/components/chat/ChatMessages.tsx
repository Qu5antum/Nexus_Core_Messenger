import type { RefObject } from 'react'
import type {
    Message,
    MessageAttachment,
    Participant,
} from './chat.types'
import { isMessageEdited, isMessageRead } from './chat.utils'

type ChatMessagesProps = {
    currentUserId: string
    currentUsername: string
    messages: Message[]
    searchResults: Message[]
    mode: 'list' | 'search'
    isSearching: boolean
    isGroupChat: boolean
    loading: boolean
    isLoadingMore: boolean
    hasMoreMessages: boolean
    participants: Participant[]
    messagesEndRef: RefObject<HTMLDivElement | null>
    messagesListRef: RefObject<HTMLDivElement | null>
    onMessagesScroll: () => void
    attachmentUrls: Record<string, string>
    editingMessageId: string | null
    editingText: string
    editingLoading: boolean
    deletingMessageId: string | null
    onEditingTextChange: (text: string) => void
    onSaveEdit: () => void
    onCancelEdit: () => void
    onStartEdit: (message: Message) => void
    onReplyClick: (message: Message) => void
    onJumpToMessage: (messageId: string) => void
    onMessageElement: (messageId: string, element: HTMLDivElement | null) => void
    highlightedMessageId: string | null
    onDeleteMessage: (id: string) => void
    onForwardClick: (message: Message) => void
}

export default function ChatMessages({
    currentUserId,
    currentUsername,
    messages,
    searchResults,
    mode,
    isSearching,
    isGroupChat,
    loading,
    isLoadingMore,
    hasMoreMessages,
    participants,
    messagesEndRef,
    messagesListRef,
    onMessagesScroll,
    attachmentUrls,
    editingMessageId,
    editingText,
    editingLoading,
    deletingMessageId,
    onEditingTextChange,
    onSaveEdit,
    onCancelEdit,
    onStartEdit,
    onReplyClick,
    onJumpToMessage,
    onMessageElement,
    highlightedMessageId,
    onDeleteMessage,
    onForwardClick
}: ChatMessagesProps) {
    const renderAttachment = (attachment: MessageAttachment) => {
        const url = attachmentUrls[attachment.id]
        if (!url) {
            return (
                <div key={attachment.id} className="message-attachment">
                    Загрузка файла...
                </div>
            )
        }

        if (attachment.mime_type.startsWith('image/')) {
            return (
                <div key={attachment.id} className="message-attachment">
                    <img
                        src={url}
                        alt={attachment.file_name}
                        className="chat-image"
                    />
                    <div className="attachment-name">
                        {attachment.file_name}
                    </div>
                </div>
            )
        }
        if (attachment.mime_type.startsWith('video/')) {
            return (
                <div key={attachment.id} className="message-attachment">
                    <video
                        controls
                        preload="metadata"
                        className="chat-video"
                    >
                        <source src={url} type={attachment.mime_type} />
                    </video>
                    <div className="attachment-name">
                        {attachment.file_name}
                    </div>
                </div>
            )
        }
        if (attachment.mime_type.startsWith('audio/')) {
            return (
                <div key={attachment.id} className="message-attachment">
                    <audio
                        controls
                        preload="metadata"
                        className="chat-audio"
                    >
                        <source src={url} type={attachment.mime_type} />
                    </audio>
                    <div className="attachment-name">
                        {attachment.file_name}
                    </div>
                </div>
            )
        }

        return (
            <div
                key={attachment.id}
                className="message-attachment file-attachment"
            >
                <a href={url} download={attachment.file_name}>
                    Скачать: {attachment.file_name}
                </a>
            </div>
        )
    }

    const renderMessage = (message: Message) => {
        const isMine = message.sender_id === currentUserId
        const senderName = isMine
            ? currentUsername || 'Вы'
            : message.sender?.username ||
              message.sender?.phone_number ||
              message.sender_id
        const isEditing = editingMessageId === message.id
        const isDeleting = deletingMessageId === message.id
        const edited = isMessageEdited(message)
        const read =
            isMine && isMessageRead(message, currentUserId, participants)
        
        const isForwarded = message.forwarded_from_message_id !== null

        return (
            <div
                key={message.id}
                ref={mode === 'list'
                    ? element => onMessageElement(message.id, element)
                    : undefined}
                className={`message-item ${isMine ? 'mine' : ''} ${highlightedMessageId === message.id ? 'highlighted' : ''}`}
            >
                <div className="message-author">{senderName}</div>
                {isEditing ? (
                    <div className="message-edit">
                        <input
                            value={editingText}
                            onChange={event =>
                                onEditingTextChange(event.target.value)
                            }
                            onKeyDown={event => {
                                if (
                                    event.key === 'Enter' &&
                                    !event.shiftKey
                                ) {
                                    event.preventDefault()
                                    onSaveEdit()
                                }
                            }}
                            autoFocus
                        />
                        <div className="message-edit-actions">
                            <button
                                type="button"
                                onClick={onSaveEdit}
                                disabled={editingLoading}
                            >
                                {editingLoading
                                    ? 'Сохранение...'
                                    : 'Сохранить'}
                            </button>
                            <button
                                type="button"
                                onClick={onCancelEdit}
                                disabled={editingLoading}
                            >
                                Отмена
                            </button>
                        </div>
                    </div>
                ) : (
                    <>
                        {isForwarded && (
                            <div className="forwarded-label">
                                ↪ Пересланное сообщение
                            </div>
                        )}

                        {message.reply_to_message && (
                            <button
                                type="button"
                                className="message-reply-preview"
                                onClick={() =>
                                    onJumpToMessage(message.reply_to_message!.id)
                                }
                                title="Перейти к исходному сообщению"
                            >
                                <strong>
                                    {message.reply_to_message.sender.username}
                                </strong>
                                {message.reply_to_message.text && (
                                    <span>{message.reply_to_message.text}</span>
                                )}
                                {message.reply_to_message.attachments?.map(
                                    attachment => {
                                        const url = attachmentUrls[attachment.id]
                                        if (
                                            attachment.mime_type.startsWith('image/') &&
                                            url
                                        ) {
                                            return (
                                                <img
                                                    key={attachment.id}
                                                    src={url}
                                                    alt={attachment.file_name}
                                                    className="reply-attachment-image"
                                                />
                                            )
                                        }

                                        return url ? (
                                            <span
                                                key={attachment.id}
                                                className="reply-attachment-link"
                                            >
                                                {attachment.file_name}
                                            </span>
                                        ) : (
                                            <span key={attachment.id}>
                                                Загрузка: {attachment.file_name}
                                            </span>
                                        )
                                    }
                                )}
                                {!message.reply_to_message.text &&
                                    !message.reply_to_message.attachments?.length && (
                                        <span>Вложение</span>
                                    )}
                            </button>
                        )}

                        {message.text && (
                            <div className="message-bubble">
                                {message.text}
                                {edited && (
                                    <span className="edited-label">
                                        изменено
                                    </span>
                                )}
                            </div>
                        )}
                        {message.attachments?.map(renderAttachment)}

                        {isMine && (
                            <div className="message-meta">
                                <span
                                    className={
                                        read
                                            ? 'message-read'
                                            : 'message-unread'
                                    }
                                >
                                    {read
                                        ? `✓✓ ${
                                              isGroupChat
                                                  ? 'Прочитано всеми'
                                                  : 'Прочитано'
                                          }`
                                        : '✓ Отправлено'}
                                </span>
                            </div>
                        )}

                        <div className="message-actions">
                            <button
                                type="button"
                                onClick={() => onReplyClick(message)}
                            >
                                Ответить
                            </button>
                            {isMine && (
                                <>
                                {message.text && (
                                    <button
                                        type="button"
                                        onClick={() => onStartEdit(message)}
                                    >
                                        Изменить
                                    </button>
                                )}
                                <button
                                    type="button"
                                    onClick={() =>
                                        onDeleteMessage(message.id)
                                    }
                                    disabled={isDeleting}
                                >
                                    {isDeleting
                                        ? 'Удаление...'
                                        : 'Удалить'}
                                </button>
                                </>
                            )}
                        </div>
                    </>
                )}
                <div className="message-forward-action">
                    <button
                        type="button"
                        className="btn-forward"
                        onClick={() => onForwardClick(message)}
                    >
                        Переслать
                    </button>
                </div>
            </div>
        )
    }

    if (mode === 'search') {
        if (!isSearching) {
            return null
        }
        return (
                <div className="search-results">
                    <div className="search-results-header">
                        <h3>Результаты поиска</h3>
                        <span>{searchResults.length}</span>
                    </div>
                    {searchResults.length === 0 ? (
                        <div className="search-empty">
                            Ничего не найдено
                        </div>
                    ) : (
                        searchResults.map(renderMessage)
                    )}
                </div>
        )
    }

    return (
            <div
                ref={messagesListRef}
                className="message-list"
                onScroll={onMessagesScroll}
            >
                {isLoadingMore ? (
                    <div className="older-messages-status" role="status">
                        Загружаем предыдущие сообщения…
                    </div>
                ) : !hasMoreMessages && messages.length > 0 ? (
                    <div className="older-messages-status">
                        Начало истории
                    </div>
                ) : null}
                {loading && messages.length === 0 ? (
                    <div className="chat-loading">Загрузка...</div>
                ) : messages.length === 0 ? (
                    <div className="chat-empty">
                        Сообщений пока нет
                    </div>
                ) : (
                    messages.map(renderMessage)
                )}
                <div ref={messagesEndRef} />
            </div>
    )
}
