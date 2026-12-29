import type { Message, Participant } from './chat.types'

const normalizeMessageId = (id: string | null | undefined) =>
    id?.toLowerCase() ?? ''

export const replaceMessageAndReplyPreviews = (
    messages: Message[],
    updatedMessage: Message
): Message[] => {
    const updatedId = normalizeMessageId(updatedMessage.id)

    return messages.map(message => {
        if (normalizeMessageId(message.id) === updatedId) {
            return updatedMessage
        }

        if (
            normalizeMessageId(message.reply_to_message_id) !== updatedId ||
            !message.reply_to_message
        ) {
            return message
        }

        return {
            ...message,
            reply_to_message: {
                ...message.reply_to_message,
                text: updatedMessage.text,
                attachments: updatedMessage.attachments,
                sender: { username: updatedMessage.sender.username },
            },
        }
    })
}

export const removeMessageAndReplyPreviews = (
    messages: Message[],
    deletedMessageId: string
): Message[] => {
    const deletedId = normalizeMessageId(deletedMessageId)

    return messages
        .filter(message => normalizeMessageId(message.id) !== deletedId)
        .map(message =>
            normalizeMessageId(message.reply_to_message_id) === deletedId
                ? {
                    ...message,
                    reply_to_message_id: null,
                    reply_to_message: null,
                }
                : message
        )
}

export const getParticipantUserId = (
    participant: Participant
) => participant.user?.id || participant.user_id

export const normalizeParticipantId = (value: string | null | undefined) =>
    value?.trim().toLowerCase() || ''

export const getParticipantName = (
    participant: Participant
) => {
    const alias = participant.alias?.trim()
    const username = participant.user?.username?.trim()
    const phoneNumber = participant.user?.phone_number?.trim()

    return alias || username || phoneNumber || participant.user_id
}

export const getParticipantInitial = (
    participant: Participant
) => getParticipantName(participant).charAt(0).toUpperCase()

export const formatLastSeen = (
    lastSeenAt?: string | null
) => {
    if (!lastSeenAt) {
        return 'Не был в сети'
    }

    const date = new Date(lastSeenAt)
    if (Number.isNaN(date.getTime())) {
        return 'Не был в сети'
    }

    const diffMs = Date.now() - date.getTime()
    if (diffMs < 0) {
        return 'Не был в сети'
    }

    const diffMinutes = Math.floor(diffMs / 1000 / 60)
    if (diffMinutes < 1) {
        return 'Был только что'
    }
    if (diffMinutes < 60) {
        return `Был ${diffMinutes} мин назад`
    }

    const diffHours = Math.floor(diffMinutes / 60)
    if (diffHours < 24) {
        return `Был ${diffHours} ч назад`
    }

    const diffDays = Math.floor(diffHours / 24)
    if (diffDays === 1) {
        return 'Был вчера'
    }
    if (diffDays < 7) {
        return `Был ${diffDays} дн назад`
    }

    return date.toLocaleDateString('ru-RU', {
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
    })
}

export const formatFileSize = (bytes: number) => {
    if (!bytes) {
        return '0 Bytes'
    }

    const sizes = ['Bytes', 'KB', 'MB', 'GB']
    const index = Math.min(
        Math.floor(Math.log(bytes) / Math.log(1024)),
        sizes.length - 1
    )

    return `${(bytes / Math.pow(1024, index)).toFixed(2)} ${sizes[index]}`
}

export const formatRecordingTime = (seconds: number) => {
    const minutes = Math.floor(seconds / 60)
    const remainingSeconds = seconds % 60

    return `${String(minutes).padStart(2, '0')}:${String(
        remainingSeconds
    ).padStart(2, '0')}`
}

export const isMessageEdited = (message: Message) => {
    if (!message.edited_at || !message.sent_at) {
        return false
    }

    const sentAt = new Date(message.sent_at).getTime()
    const editedAt = new Date(message.edited_at).getTime()
    return (
        !Number.isNaN(sentAt) &&
        !Number.isNaN(editedAt) &&
        editedAt !== sentAt
    )
}

export const isMessageRead = (
    message: Message,
    currentUserId: string,
    participants: Participant[]
) => {
    const normalizedCurrentUserId = normalizeParticipantId(currentUserId)
    if (
        normalizeParticipantId(message.sender_id) !== normalizedCurrentUserId
    ) {
        return false
    }

    const messageTime = new Date(message.sent_at).getTime()
    if (Number.isNaN(messageTime)) {
        return false
    }

    const otherParticipants = participants.filter(
        participant =>
            normalizeParticipantId(getParticipantUserId(participant)) !==
            normalizedCurrentUserId
    )
    if (otherParticipants.length === 0) {
        return true
    }

    return otherParticipants.every(participant => {
        if (!participant.last_read_at) {
            return false
        }

        const lastReadTime = new Date(
            participant.last_read_at
        ).getTime()

        return (
            !Number.isNaN(lastReadTime) &&
            lastReadTime >= messageTime
        )
    })
}

export const errorMessage = (error: unknown) => {
    const responseError = error as {
        response?: { data?: { detail?: unknown } | unknown }
    }
    const responseData = responseError.response?.data
    if (
        responseData &&
        typeof responseData === 'object' &&
        'detail' in responseData
    ) {
        return String(responseData.detail)
    }

    return String(responseData || error)
}

