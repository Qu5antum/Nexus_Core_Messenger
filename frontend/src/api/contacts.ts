import api from './client'
import type { ApiDetailResponse, UserResponse } from './types'

export type UserContact = {
    id: string
    owner_id: string
    contact_user_id: string
    contact_user: UserResponse
    alias: string | null
    created_at: string
    updated_at: string | null
}

export type CreateContactRequest = {
    phone_number: string
    alias?: string | null
}

export type UserContactPrviewResponse = {
    id: string
    owner_id: string
    contact_user_id: string
    alias: string | null
}

export const getContacts = (): Promise<UserContact[]> =>
    api.get<UserContact[]>('/api/user/contact/all').then(response => response.data)

export const searchContacts = (contact: string): Promise<UserContact[]> =>
    api.get<UserContact[]>('/api/user/contact/search', {
        params: { contact },
    }).then(response => response.data)

export const createContact = (
    data: CreateContactRequest
): Promise<ApiDetailResponse> =>
    api.post<ApiDetailResponse>('/api/user/contact', data).then(response => response.data)

export const updateContact = (
    contactId: string,
    alias: string | null
): Promise<ApiDetailResponse> =>
    api.patch<ApiDetailResponse>(`/api/user/contact/${contactId}`, { alias })
        .then(response => response.data)

export const deleteContact = (contactId: string): Promise<ApiDetailResponse> =>
    api.delete<ApiDetailResponse>(`/api/user/contact/${contactId}`)
        .then(response => response.data)
