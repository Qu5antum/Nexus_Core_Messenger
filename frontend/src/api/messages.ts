import api from './client'

export type UserResponse = {
    id: string
    username: string
    phone_number: string
    is_active: boolean
    description: string | null
    avatar_url: string | null
    last_seen_at: string | null
    is_online: boolean
    created_at: string
    updated_at: string | null
}

export type ReplyMessagePreviewResponse = {
    id: string
    chat_id: string
    sender_id: string
    sender: Pick<UserResponse, 'username'>
    text?: string | null
    attachments?: MessageAttachmentResponse[] | null
}

export type MessageAttachmentResponse = {
    id: string
    message_id: string
    file_name: string
    file_key: string
    mime_type: string
    size: number
    duration: number | null
}

/** Backend MessageResponse from message_schema.py. */
export type MessageApiResponse = {
    id: string
    chat_id: string
    sender_id: string
    text: string | null
    forwarded_from_message_id: string | null
    reply_to_message_id: string | null
    reply_to_message: ReplyMessagePreviewResponse | null
    sent_at: string
    edited_at: string | null
    sender: UserResponse
    attachments: MessageAttachmentResponse[]
}

export type ApiDetailResponse = {
    detail: string
}

export type ForwardMessageRequest = {
    chat_ids: string[]
}

export type GetMessagesParams = {
    limit?: number
    beforeSentAt?: string
    beforeId?: string
}

export const getMessages = (
    chatId: string,
    params: GetMessagesParams = {}
): Promise<MessageApiResponse[]> =>
    api.get<MessageApiResponse[]>(`/api/chat/${chatId}/messages`, {
        params: {
            limit: params.limit ?? 50,
            ...(params.beforeSentAt
                ? { before_sent_at: params.beforeSentAt }
                : {}),
            ...(params.beforeId ? { before_id: params.beforeId } : {}),
        },
    }).then(response => response.data)

export const sendMessage = (
    chatId: string,
    text?: string,
    file?: File | null
): Promise<MessageApiResponse> => {
    const formData = new FormData()

    if (text?.trim()) {
        formData.append('message', text.trim())
    }
    if (file) {
        formData.append('file', file)
    }

    return api
        .post<MessageApiResponse>(`/api/chat/${chatId}/message/send`, formData)
        .then(response => response.data)
}

export const replyToMessage = (
    chatId: string,
    messageId: string,
    text?: string,
    file?: File | null
): Promise<MessageApiResponse> => {
    const formData = new FormData()

    if (text?.trim()) {
        formData.append('message', text.trim())
    }
    if (file) {
        formData.append('file', file)
    }

    return api
        .post<MessageApiResponse>(
            `/api/chat/${chatId}/message/${messageId}/reply`,
            formData
        )
        .then(response => response.data)
}

export const editMessage = (
    chatId: string,
    messageId: string,
    text: string
): Promise<MessageApiResponse> =>
    api
        .put<MessageApiResponse>(
            `/api/chat/${chatId}/message/${messageId}/update`,
            { text }
        )
        .then(response => response.data)

export const deleteMessage = (
    chatId: string,
    messageId: string
): Promise<ApiDetailResponse> =>
    api
        .delete<ApiDetailResponse>(
            `/api/chat/${chatId}/message/${messageId}/delete`
        )
        .then(response => response.data)

export const searchMessages = (
    chatId: string,
    messageText: string
): Promise<MessageApiResponse[]> =>
    api.get<MessageApiResponse[]>(`/api/chat/${chatId}/message/search_message`, {
        params: { message_text: messageText },
    }).then(response => response.data)

export const forwardMessage = (
    messageId: string,
    data: ForwardMessageRequest
): Promise<ApiDetailResponse> =>
    api
        .post<ApiDetailResponse>(
            `/api/chat/message/${messageId}/forward_message`,
            data
        )
        .then(response => response.data)
