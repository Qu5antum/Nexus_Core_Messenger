import type { ChangeEvent, RefObject } from 'react'
import type {
    MessageApiResponse,
    MessageAttachmentResponse,
    UserResponse,
} from '../../api/messages'

export type MessageAttachment = MessageAttachmentResponse
export type MessageSender = UserResponse
export type Message = MessageApiResponse

export type ChatInfo = {
    id: string
    title?: string | null
    description?: string | null
    is_group?: boolean
}

export type ChatRole = 'owner' | 'admin' | 'member'

export type ParticipantUser = {
    id: string
    username?: string | null
    full_name?: string | null
    email?: string | null
    phone_number?: string | null
    avatar?: string | null
    last_seen_at?: string | null
    is_online?: boolean
}

export type Participant = {
    id: string
    chat_id: string
    user_id: string
    joined_at: string
    last_read_at?: string | null
    alias?: string | null
    role: ChatRole
    muted_until: string | null
    left_at: string | null
    is_hidden: boolean
    user?: ParticipantUser | null
}

export type TypingUser = {
    userId: string
    name: string
    expiresAt: number
}

export type TypingEventData = {
    user_id?: string | null
    ttl_seconds?: number
}

export type WebSocketPayload = {
    type?: string
    user_id?: string
    chat_id?: string
    message_id?: string
    last_seen_at?: string | null
    last_read_at?: string | null
    message?: string
    data?: (Message & TypingEventData)
}

export type ChatInputRefs = {
    imageInputRef: RefObject<HTMLInputElement | null>
    videoInputRef: RefObject<HTMLInputElement | null>
    fileInputRef: RefObject<HTMLInputElement | null>
}

export type FileChangeHandler = (event: ChangeEvent<HTMLInputElement>) => void
