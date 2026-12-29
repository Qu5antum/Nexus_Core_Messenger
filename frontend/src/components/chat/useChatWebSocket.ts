import { useCallback, useEffect, useRef, useState } from 'react'
import { buildWsUrl } from '../../api/client'
import { getParticipants, markChatAsRead } from '../../api/chats'
import type {
    Message,
    Participant,
    TypingUser,
    WebSocketPayload,
} from './chat.types'
import {
    getParticipantUserId,
    removeMessageAndReplyPreviews,
    replaceMessageAndReplyPreviews,
} from './chat.utils'

type UseChatWebSocketOptions = {
    chatId: string
    currentUserId: string
    token?: string | null
    participants: Participant[] 
    setMessages: React.Dispatch<React.SetStateAction<Message[]>>
    setSearchResults?: React.Dispatch<React.SetStateAction<Message[]>>
    setOnlineUsers: React.Dispatch<React.SetStateAction<Set<string>>>
    setParticipants: React.Dispatch<React.SetStateAction<Participant[]>>
    scrollToBottom: (smooth?: boolean) => void
    onParticipantRemoved: (message?: string) => void
    onChatUpdated?: () => void | Promise<void>
    setWebSocket: React.Dispatch<React.SetStateAction<WebSocket | null>>
}

const normalizeId = (value: unknown): string =>
    value === undefined || value === null ? '' : String(value).trim().toLowerCase()

export function useChatWebSocket({
    chatId,
    currentUserId,
    token,
    participants,
    setMessages,
    setSearchResults,
		setOnlineUsers,
		setParticipants,
		scrollToBottom,
		onParticipantRemoved,
		onChatUpdated,
		setWebSocket,
}: UseChatWebSocketOptions) {
		const wsRef = useRef<WebSocket | null>(null)
    const [connectionAttempt, setConnectionAttempt] = useState(0)
    const chatIdRef = useRef(chatId)
    const scrollToBottomRef = useRef(scrollToBottom)
    const readTimerRef = useRef<number | null>(null)
    const participantsRef = useRef(participants)
    const [typingUsers, setTypingUsers] = useState<Record<string, TypingUser>>({})
    const typingTimersRef = useRef<Record<string, number>>({})

    useEffect(() => {
        chatIdRef.current = chatId
    }, [chatId])

    useEffect(() => {
        scrollToBottomRef.current = scrollToBottom
    }, [scrollToBottom])

    useEffect(() => {
        participantsRef.current = participants
    }, [participants])

    const clearTypingUser = useCallback((userId: string) => {
        const normalized = normalizeId(userId)
        if (!normalized) {
            return
        }

        const timerId = typingTimersRef.current[normalized]
        if (timerId !== undefined) {
            window.clearTimeout(timerId)
            delete typingTimersRef.current[normalized]
        }

        setTypingUsers(previous => {
            if (!(normalized in previous)) {
                return previous
            }
            const next = { ...previous }
            delete next[normalized]
            return next
        })
    }, [])

    const clearAllTypingUsers = useCallback(() => {
        Object.values(typingTimersRef.current).forEach(timerId => {
            window.clearTimeout(timerId)
        })
        typingTimersRef.current = {}
        setTypingUsers({})
    }, [])

    useEffect(() => {
        const timerId = window.setTimeout(clearAllTypingUsers, 0)
        return () => window.clearTimeout(timerId)
    }, [chatId, clearAllTypingUsers])

    const sendWsEvent = useCallback((event: Record<string, unknown>) => {
        const ws = wsRef.current
        if (!ws || ws.readyState !== WebSocket.OPEN) {
            return
        }
        ws.send(JSON.stringify(event))
    }, [])

    const sendTypingStart = useCallback(
        (targetChatId?: string) => {
            const activeChatId = targetChatId ?? chatIdRef.current
            if (!activeChatId) {
                return
            }
            sendWsEvent({ type: 'typing_start', chat_id: activeChatId })
        },
        [sendWsEvent]
    )

    const sendTypingStop = useCallback(
        (targetChatId?: string) => {
            const activeChatId = targetChatId ?? chatIdRef.current
            if (!activeChatId) {
                return
            }
            sendWsEvent({ type: 'typing_stop', chat_id: activeChatId })
        },
        [sendWsEvent]
    )

    useEffect(() => {
        const activeToken = token ?? localStorage.getItem('access_token')
        if (!activeToken) {
            return
        }

        let isCleanedUp = false
        let reconnectTimer: number | null = null
        const ws = new WebSocket(buildWsUrl(activeToken))
        wsRef.current = ws

        const scheduleMarkChatRead = () => {
            if (readTimerRef.current !== null) {
                window.clearTimeout(readTimerRef.current)
            }

            readTimerRef.current = window.setTimeout(() => {
                readTimerRef.current = null
                const activeChatId = chatIdRef.current
                if (
                    document.visibilityState !== 'visible' ||
                    !activeChatId
                ) {
                    return
                }

                void markChatAsRead(activeChatId).catch(cause => {
                    console.error('Failed to mark active chat as read:', cause)
                })
            }, 100)
        }

        const handleVisibilityChange = () => {
            if (document.visibilityState === 'visible') {
                scheduleMarkChatRead()
            }
        }
        document.addEventListener('visibilitychange', handleVisibilityChange)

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
            setWebSocket(ws)
            scheduleMarkChatRead()

            const activeChatId = chatIdRef.current
            if (!activeChatId) {
                return
            }

            void getParticipants(activeChatId)
                .then(participants => {
                    if (normalizeId(chatIdRef.current) !== normalizeId(activeChatId)) {
                        return
                    }

                    setParticipants(participants)
                    setOnlineUsers(
                        new Set(
                            participants
                                .filter(participant => participant.user?.is_online)
                                .map(participant =>
                                    normalizeId(
                                        participant.user?.id ?? participant.user_id
                                    )
                                )
                                .filter(Boolean)
                        )
                    )
                })
                .catch(cause => {
                    console.error('Failed to refresh presence after WebSocket connection:', cause)
                })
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
                    (payload.type === 'typing_start' ||
                        payload.type === 'typing_stop') &&
                    normalizeId(payload.chat_id) === normalizeId(chatIdRef.current)
                ) {
                    const rawUserId =
                        payload.data?.user_id ?? payload.user_id ?? null
                    const typingUserId = normalizeId(rawUserId)
                    if (
                        !typingUserId ||
                        typingUserId === normalizeId(currentUserId)
                    ) {
                        return
                    }

                    if (payload.type === 'typing_stop') {
                        clearTypingUser(typingUserId)
                        return
                    }

                    const ttlSeconds = Number(payload.data?.ttl_seconds ?? 4)
                    const ttlMs =
                        (Number.isFinite(ttlSeconds) && ttlSeconds > 0
                            ? ttlSeconds
                            : 4) *
                            1000 +
                        500
                    const participant = participantsRef.current.find(
                        item =>
                            normalizeId(getParticipantUserId(item)) ===
                            typingUserId
                    )
                    const displayName =
                        participant?.alias?.trim() ||
                        participant?.user?.username ||
                        participant?.user?.full_name ||
                        participant?.user?.email ||
                        participant?.user?.phone_number ||
                        'Пользователь'

                    if (
                        typingTimersRef.current[typingUserId] !== undefined
                    ) {
                        window.clearTimeout(
                            typingTimersRef.current[typingUserId]
                        )
                    }

                    typingTimersRef.current[typingUserId] =
                        window.setTimeout(() => {
                            clearTypingUser(typingUserId)
                        }, ttlMs)

                    setTypingUsers(previous => ({
                        ...previous,
                        [typingUserId]: {
                            userId: typingUserId,
                            name: displayName,
                            expiresAt: Date.now() + ttlMs,
                        },
                    }))
                    return
                }

				if (
					payload.type === 'chat:update' &&
					normalizeId(payload.chat_id) === normalizeId(chatIdRef.current)
					) {
					window.dispatchEvent(
						new CustomEvent('messenger:chats-updated', {
							detail: {
								type: payload.type,
								chatId: payload.chat_id,
							},
						})
					)

					void onChatUpdated?.()
					return
				}

				if (payload.type === 'participant.add') {
					const eventChatId = normalizeId(payload.chat_id)
					const activeChatId = chatIdRef.current
					if (eventChatId && eventChatId === normalizeId(activeChatId)) {
						void getParticipants(activeChatId)
							.then(participants => {
								if (normalizeId(chatIdRef.current) !== eventChatId) {
									return
								}
								setParticipants(participants)
								setOnlineUsers(
									new Set(
										participants
										.filter(participant => participant.user?.is_online)
										.map(participant =>
											normalizeId(participant.user?.id ?? participant.user_id)
										)
										.filter(Boolean)
									)
								)
							})
							.catch(cause => {
								console.error(
									'Failed to refresh participants after participant.add:',
									cause
								)
							})
					}
					return
				}

				if (payload.type === 'participant.removed') {
					if (
						normalizeId(payload.chat_id) === normalizeId(chatIdRef.current) &&
						normalizeId(payload.user_id) === normalizeId(currentUserId)
					) {
						onParticipantRemoved(payload.message)
					}
					return
				}

					if (payload.type === 'participant.remove') {
						const eventChatId = normalizeId(payload.chat_id)
						const removedUserId = normalizeId(payload.user_id)
						if (
							eventChatId &&
							eventChatId === normalizeId(chatIdRef.current) &&
							removedUserId
						) {
							setParticipants(previous =>
								previous.filter(
									participant =>
										normalizeId(getParticipantUserId(participant)) !== removedUserId
								)
							)
							setOnlineUsers(previous => {
								const next = new Set(previous)
								next.delete(removedUserId)
								return next
							})
							if (removedUserId === normalizeId(currentUserId)) {
								onParticipantRemoved(payload.message)
							}
						}
						return
					}

					if (payload.type === 'participant.leave') {
						const eventChatId = normalizeId(payload.chat_id)
						const leavingUserId = normalizeId(payload.user_id)
						if (
							eventChatId &&
							eventChatId === normalizeId(chatIdRef.current) &&
							leavingUserId
						) {
							setParticipants(previous =>
								previous.filter(
									participant =>
										normalizeId(getParticipantUserId(participant)) !== leavingUserId
								)
							)
							setOnlineUsers(previous => {
								const next = new Set(previous)
								next.delete(leavingUserId)
								return next
							})
							if (leavingUserId === normalizeId(currentUserId)) {
								onParticipantRemoved()
							}
						}
						return
					}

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
                    payload.type === 'chat.read' &&
                    normalizeId(payload.chat_id) === normalizeId(chatIdRef.current)
                ) {
                    const readerId = normalizeId(payload.user_id)
                    if (!readerId || !payload.last_read_at) {
                        return
                    }

                    setParticipants(previous =>
                        previous.map(participant =>
                            normalizeId(getParticipantUserId(participant)) === readerId
                                ? { ...participant, last_read_at: payload.last_read_at }
                                : participant
                        )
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
                        removeMessageAndReplyPreviews(previous, deletedId)
                    )
                    setSearchResults?.(previous =>
                        removeMessageAndReplyPreviews(previous, deletedId)
                    )
                    return
                }

                const incomingMessage = payload.data
                if (!incomingMessage?.id) {
                    return
                }

                if (
                    normalizeId(incomingMessage.sender_id) !==
                    normalizeId(currentUserId)
                ) {
                    scheduleMarkChatRead()
                }

                if (payload.type === 'message_updated') {
                    setMessages(previous =>
                        replaceMessageAndReplyPreviews(previous, incomingMessage)
                    )
                    setSearchResults?.(previous =>
                        replaceMessageAndReplyPreviews(previous, incomingMessage)
                    )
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
            setWebSocket(previous => previous === ws ? null : previous)
            if (!isCleanedUp) {
                console.log('WebSocket disconnected')
                reconnectTimer = window.setTimeout(() => {
                    reconnectTimer = null
                    setConnectionAttempt(previous => previous + 1)
                }, 1500)
            }
        }

        return () => {
            isCleanedUp = true
            document.removeEventListener('visibilitychange', handleVisibilityChange)
            if (readTimerRef.current !== null) {
                window.clearTimeout(readTimerRef.current)
                readTimerRef.current = null
            }
            clearAllTypingUsers()
            if (reconnectTimer !== null) {
                window.clearTimeout(reconnectTimer)
                reconnectTimer = null
            }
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
	}, [
        connectionAttempt,
		token,
		currentUserId,
		setMessages,
		setOnlineUsers,
		setParticipants,
		onParticipantRemoved,
		onChatUpdated,
        setWebSocket,
        clearAllTypingUsers,
        clearTypingUser,
	])

    return { wsRef, typingUsers, sendTypingStart, sendTypingStop }
}
