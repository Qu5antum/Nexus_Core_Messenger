import api from './client'
import type {
    ApiDetailResponse,
    ChatParticipantResponse,
    ChatResponse,
    CommonChatResponse,
} from './types'

export type { ChatParticipantResponse, ChatResponse, CommonChatResponse } from './types'
export type ParticipantUser = ChatParticipantResponse['user']
export type Participant = ChatParticipantResponse

export type ChatUpdate = {
    title?: string
    description?: string
    owner_id?: string
    file?: File | null
}

export type CreateGroupChatRequest = {
    title?: string
    description?: string
    file?: File | null
}

export const createGroupChat = (
    data: CreateGroupChatRequest
): Promise<ChatResponse> => {
    const formData = new FormData()
    if (data.title) {
        formData.append('title', data.title)
    }
    if (data.description) {
        formData.append('description', data.description)
    }
    if (data.file) {
        formData.append('file', data.file)
    }

    return api
        .post<ChatResponse>('/api/chat/group_chat/create', formData)
        .then(response => response.data)
}

export const updateChat = (
    chatId: string,
    data: ChatUpdate
): Promise<ChatResponse> => {
    const formData = new FormData()
    if (data.title !== undefined && data.title !== null) {
        formData.append('title', data.title)
    }
    if (data.description !== undefined && data.description !== null) {
        formData.append('description', data.description)
    }
    if (data.owner_id !== undefined && data.owner_id !== null) {
        formData.append('owner_id', data.owner_id)
    }
    if (data.file) {
        formData.append('file', data.file, data.file.name)
    }

    return api
        .patch<ChatResponse>(`/api/chat/${chatId}/chat_update`, formData)
        .then(response => response.data)
}

export const getChatAvatar = async (chatId: string): Promise<string> => {
    const response = await api.get<Blob>(`/api/chat/${chatId}/avatar`, {
        responseType: 'blob',
    })
    return URL.createObjectURL(response.data)
}

export const getChats = (): Promise<ChatResponse[]> =>
    api.get<ChatResponse[]>('/api/chat/all').then(response => response.data)

export const searchChats = (chatTitle: string): Promise<ChatResponse[]> =>
    api
        .get<ChatResponse[]>('/api/chat/search', {
            params: { chat_title: chatTitle },
        })
        .then(response => response.data)

export const createPrivateChat = (
    phoneNumber: string
): Promise<ChatResponse> =>
    api
        .post<ChatResponse>('/api/chat/private_chat/create', null, {
            params: { phone_number: phoneNumber },
        })
        .then(response => response.data)

export const getChat = (chatId: string): Promise<ChatResponse> =>
    api
        .get<ChatResponse>(`/api/chat/${chatId}`)
        .then(response => response.data)

export const deleteChat = (chatId: string): Promise<ApiDetailResponse> =>
    api
        .delete<ApiDetailResponse>(`/api/chat/${chatId}/delete`)
        .then(response => response.data)

export const addParticipant = (
    chatId: string,
    phoneNumber: string
): Promise<ApiDetailResponse> =>
    api
        .post<ApiDetailResponse>(
            `/api/chat/${chatId}/add_participant`,
            null,
            { params: { phone_number: phoneNumber } }
        )
        .then(response => response.data)

export const getParticipants = (
    chatId: string
): Promise<Participant[]> =>
    api
        .get<Participant[]>(`/api/chat/${chatId}/participants`)
        .then(response => response.data)

export const searchParticipantsInChat = (
    chatId: string,
    username: string
): Promise<Participant[]> =>
    api
        .get<Participant[]>(`/api/chat/${chatId}/participant/search`, {
            params: { username },
        })
        .then(response => response.data)

export const removeParticipant = (
    chatId: string,
    participantId: string
): Promise<ApiDetailResponse> =>
    api
        .delete<ApiDetailResponse>(
            `/api/chat/${chatId}/participant/${participantId}/remove_participant`
        )
        .then(response => response.data)

export const leaveChat = (chatId: string): Promise<ApiDetailResponse> =>
    api
        .delete<ApiDetailResponse>(`/api/chat/${chatId}/leave`)
        .then(response => response.data)

export const getUsersCommonChats = (
    userId: string
): Promise<CommonChatResponse[]> =>
    api
        .get<CommonChatResponse[]>(`/api/user/${userId}/chat/all`)
        .then(response => response.data)

export const markChatAsRead = (chatId: string): Promise<void> =>
    api
        .put<void>(`/api/chat/${chatId}/read`)
        .then(response => response.data)

export const getUnreadMessagesCount = (chatId: string): Promise<number> =>
    api
        .get<number>(`/api/chat/${chatId}/unread_messages`)
        .then(response => response.data)
