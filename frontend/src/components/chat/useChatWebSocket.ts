import { useEffect, useRef } from 'react'
import { buildWsUrl } from '../../api/client'
import { getParticipants, markChatAsRead } from '../../api/chats'
import type {
    Message,
    Participant,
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
    setMessages: React.Dispatch<React.SetStateAction<Message[]>>
    setSearchResults?: React.Dispatch<React.SetStateAction<Message[]>>
		setOnlineUsers: React.Dispatch<React.SetStateAction<Set<string>>>
		setParticipants: React.Dispatch<React.SetStateAction<Participant[]>>
		scrollToBottom: (smooth?: boolean) => void
		onParticipantRemoved: (message?: string) => void
		onChatUpdated?: () => void | Promise<void>
}

const normalizeId = (value: unknown): string =>
    value === undefined || value === null ? '' : String(value).trim().toLowerCase()

export function useChatWebSocket({
    chatId,
    currentUserId,
    token,
    setMessages,
    setSearchResults,
		setOnlineUsers,
		setParticipants,
		scrollToBottom,
		onParticipantRemoved,
		onChatUpdated,
}: UseChatWebSocketOptions) {
    const wsRef = useRef<WebSocket | null>(null)
    const chatIdRef = useRef(chatId)
    const scrollToBottomRef = useRef(scrollToBottom)
    const readTimerRef = useRef<number | null>(null)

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
            if (!isCleanedUp) {
                console.log('WebSocket disconnected')
            }
        }

        return () => {
            isCleanedUp = true
            document.removeEventListener('visibilitychange', handleVisibilityChange)
            if (readTimerRef.current !== null) {
                window.clearTimeout(readTimerRef.current)
                readTimerRef.current = null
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
		token,
		currentUserId,
		setMessages,
		setOnlineUsers,
		setParticipants,
		onParticipantRemoved,
		onChatUpdated,
	])

    return wsRef
}
