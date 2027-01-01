export type UserRole = 'user' | 'admin'

import type { UserContactPrviewResponse } from "./contacts"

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

export type CurrentUserProfile = {
    id: string
    username: string
    phone_number: string
    email: string | null
    is_active: boolean
    description: string | null
    avatar_url: string | null
    created_at: string
    updated_at: string | null
}

export type UserProfileResponse = {
    id: string
    username: string
    phone_number: string
    description: string | null
    avatar_url: string | null
    created_at: string
    updated_at: string | null
    contacts: UserContactPrviewResponse[]
}

export type ChatResponse = {
    id: string
    is_group: boolean
    title: string | null
    chat_avatar_url: string | null
    description: string | null
}

export type ChatRole = 'owner' | 'admin' | 'member'

export type ChatParticipantResponse = {
    id: string
    chat_id: string
    user_id: string
    joined_at: string
    last_read_at: string | null
    alias: string | null
    role: ChatRole
    muted_until: string | null
    left_at: string | null
    is_hidden: boolean
    user: UserResponse
}

export type CommonChatResponse = {
    id: string
    title: string
    chat_participants: Array<{
        user: { username: string }
    }>
}

export type ApiDetailResponse = {
    detail: string
}
