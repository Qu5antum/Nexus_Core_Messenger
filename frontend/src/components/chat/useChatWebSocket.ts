import { useEffect, useRef } from 'react'
import { buildWsUrl } from '../../api/client'
import type {
    Message,
    Participant,
    WebSocketPayload,
} from './chat.types'
import { getParticipantUserId } from './chat.utils'

type UseChatWebSocketOptions = {
    chatId: string
    token?: string | null
    setMessages: React.Dispatch<React.SetStateAction<Message[]>>
    setOnlineUsers: React.Dispatch<React.SetStateAction<Set<string>>>
    setParticipants: React.Dispatch<React.SetStateAction<Participant[]>>
    scrollToBottom: (smooth?: boolean) => void
}

const normalizeId = (value: unknown): string =>
    value === undefined || value === null ? '' : String(value).trim().toLowerCase()

export function useChatWebSocket({
    chatId,
    token,
    setMessages,
    setOnlineUsers,
    setParticipants,
    scrollToBottom,
}: UseChatWebSocketOptions) {
    const wsRef = useRef<WebSocket | null>(null)
    const chatIdRef = useRef(chatId)
    const scrollToBottomRef = useRef(scrollToBottom)

    useEffect(() => {
        chatIdRef.current = chatId
    }, [chatId])

    useEffect(() => {
        scrollToBottomRef.current = scrollToBottom
    }, [scrollToBottom])

    useEffect(() => {
        const activeToken = token ?? localStorage.getItem('access_token')
        if (!activeToken) {
            return
        }

        let isCleanedUp = false
        const ws = new WebSocket(buildWsUrl(activeToken))
        wsRef.current = ws

        const applyOnlineStatus = (
            rawUserId: unknown,
            isOnline: boolean,
            lastSeenAt?: string | null
        ) => {
            const userId = normalizeId(rawUserId)
            if (!userId) {
                return
            }

            setOnlineUsers(previous => {
                const next = new Set(previous)
                if (isOnline) {
                    next.add(userId)
                } else {
                    next.delete(userId)
                }
                return next
            })

            setParticipants(previous =>
                previous.map((participant): Participant => {
                    const participantUserId = normalizeId(
                        getParticipantUserId(participant)
                    )
                    if (participantUserId !== userId) {
                        return participant
                    }

                    const existingUser = participant.user ?? { id: userId }
                    return {
                        ...participant,
                        user: {
                            ...existingUser,
                            id: existingUser.id || userId,
                            is_online: isOnline,
                            ...(lastSeenAt !== undefined
                                ? { last_seen_at: lastSeenAt }
                                : {}),
                        },
                    }
                })
            )
        }

        ws.onopen = () => {
            console.log('WebSocket connected')
        }

        ws.onmessage = event => {
            if (typeof event.data !== 'string') {
                return
            }

            try {
                const parsed: unknown = JSON.parse(event.data)
                if (!parsed || typeof parsed !== 'object') {
                    return
                }

                const payload = parsed as WebSocketPayload

                if (
                    payload.type === 'user.online' ||
                    payload.type === 'user.offline'
                ) {
                    const isOnline = payload.type === 'user.online'
                    applyOnlineStatus(
                        payload.user_id,
                        isOnline,
                        isOnline ? undefined : payload.last_seen_at ?? null
                    )
                    return
                }

                if (
                    !['message_created', 'message_updated', 'message_deleted'].includes(
                        payload.type ?? ''
                    ) ||
                    normalizeId(payload.chat_id) !== normalizeId(chatIdRef.current)
                ) {
                    return
                }

                if (payload.type === 'message_deleted') {
                    const deletedId = normalizeId(payload.message_id)
                    if (!deletedId) {
                        return
                    }
                    setMessages(previous =>
                        previous.filter(message => normalizeId(message.id) !== deletedId)
                    )
                    return
                }

                const incomingMessage = payload.data
                if (!incomingMessage?.id) {
                    return
                }

                if (payload.type === 'message_updated') {
                    setMessages(previous => {
                        const targetId = normalizeId(incomingMessage.id)
                        const exists = previous.some(
                            message => normalizeId(message.id) === targetId
                        )
                        if (!exists) {
                            return previous
                        }
                        return previous.map(message =>
                            normalizeId(message.id) === targetId
                                ? incomingMessage
                                : message
                        )
                    })
                    return
                }

                setMessages(previous => {
                    if (
                        previous.some(
                            message =>
                                normalizeId(message.id) === normalizeId(incomingMessage.id)
                        )
                    ) {
                        return previous
                    }
                    return [...previous, incomingMessage]
                })

                window.setTimeout(() => {
                    scrollToBottomRef.current()
                }, 50)
            } catch (cause) {
                console.error('WS message parse error:', cause)
            }
        }

        ws.onerror = event => {
            console.error('WebSocket error:', event)
        }

        ws.onclose = () => {
            if (!isCleanedUp) {
                console.log('WebSocket disconnected')
            }
        }

        return () => {
            isCleanedUp = true
            if (
                ws.readyState === WebSocket.OPEN ||
                ws.readyState === WebSocket.CONNECTING
            ) {
                ws.close()
            }
            if (wsRef.current === ws) {
                wsRef.current = null
            }
        }
    }, [token, setMessages, setOnlineUsers, setParticipants])

    return wsRef
}
