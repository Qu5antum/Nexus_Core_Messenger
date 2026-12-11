import api from './client'

export const getAttachment = async (
    chatId: string,
    attachmentId: string
): Promise<string> => {
    const response = await api.get<Blob>(
        `/api/chat/${chatId}/attachment/${attachmentId}`,
        { responseType: 'blob' }
    )

    return URL.createObjectURL(response.data)
}
