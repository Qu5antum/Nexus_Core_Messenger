import {
    useCallback,
    useEffect,
    useLayoutEffect,
    useRef,
    useState,
} from 'react'
import {
    addParticipant,
    getChat,
    getParticipants,
    leaveChat,
    markChatAsRead,
    removeParticipant,
} from '../../api/chats'
import { getMessages } from '../../api/messages'
import { getUserAvatar } from '../../api/users'
import type {
    ChatInfo,
    Message,
    Participant,
} from './chat.types'
import {
    errorMessage,
    getParticipantUserId,
    normalizeParticipantId,
} from './chat.utils'

const MESSAGE_PAGE_SIZE = 50

type UseChatDataOptions = {
    chatId: string
    scrollToBottom: (smooth?: boolean) => void
    navigate: (path: string) => void
}

export function useChatData({
    chatId,
    scrollToBottom,
    navigate,
}: UseChatDataOptions) {
    const [messages, setMessages] = useState<Message[]>([])
    const [hasMoreMessages, setHasMoreMessages] = useState(true)
    const [isLoadingMore, setIsLoadingMore] = useState(false)
    const [chat, setChat] = useState<ChatInfo | null>(null)
    const [participants, setParticipants] = useState<Participant[]>([])
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState<string | null>(null)
    const [onlineUsers, setOnlineUsers] = useState<Set<string>>(
        new Set()
    )
    const [userAvatarUrls, setUserAvatarUrls] = useState<
        Record<string, string>
    >({})

    const messagesListRef = useRef<HTMLDivElement | null>(null)
    const messagesRef = useRef(messages)
    messagesRef.current = messages
    const activeChatIdRef = useRef(chatId)
    activeChatIdRef.current = chatId
    const hasMoreMessagesRef = useRef(true)
    const loadingMoreRef = useRef(false)
    const paginationRequestIdRef = useRef(0)
    const pendingScrollAdjustmentRef = useRef<{
        scrollHeight: number
        scrollTop: number
    } | null>(null)

    useLayoutEffect(() => {
        const adjustment = pendingScrollAdjustmentRef.current
        const container = messagesListRef.current
        if (!adjustment || !container) {
            return
        }

        const previousScrollBehavior = container.style.scrollBehavior
        container.style.scrollBehavior = 'auto'
        container.scrollTop =
            adjustment.scrollTop +
            (container.scrollHeight - adjustment.scrollHeight)
        container.style.scrollBehavior = previousScrollBehavior
        pendingScrollAdjustmentRef.current = null
    }, [messages])

    const scrollToBottomRef = useRef(scrollToBottom)
    useEffect(() => {
        scrollToBottomRef.current = scrollToBottom
    }, [scrollToBottom])

    const applyParticipants = useCallback(
        (loadedParticipants: Participant[]) => {
            setParticipants(loadedParticipants)
            setOnlineUsers(previousOnline => {
                const nextOnline = new Set<string>()
                for (const participant of loadedParticipants) {
                    const userId = normalizeParticipantId(
                        getParticipantUserId(participant)
                    )
                    if (!userId) {
                        continue
                    }
                    if (
                        participant.user?.is_online === true ||
                        previousOnline.has(userId)
                    ) {
                        nextOnline.add(userId)
                    }
                }
                return nextOnline
            })
        },
        []
    )

    useEffect(() => {
        if (!chatId) {
            return
        }

        paginationRequestIdRef.current += 1
        loadingMoreRef.current = false
        hasMoreMessagesRef.current = true
        pendingScrollAdjustmentRef.current = null
        setMessages([])
        setHasMoreMessages(true)
        setIsLoadingMore(false)

        let cancelled = false
        const loadData = async () => {
            try {
                setLoading(true)
                setError(null)
                await markChatAsRead(chatId)
                if (cancelled) {
                    return
                }

                const [chatInfo, loadedMessages, loadedParticipants] =
                    await Promise.all([
                        getChat(chatId),
                        getMessages(chatId, { limit: MESSAGE_PAGE_SIZE }),
                        getParticipants(chatId),
                    ])

                if (cancelled) {
                    return
                }

                setChat(chatInfo)
                setMessages(loadedMessages)
                hasMoreMessagesRef.current =
                    loadedMessages.length >= MESSAGE_PAGE_SIZE
                setHasMoreMessages(hasMoreMessagesRef.current)
                applyParticipants(loadedParticipants)

                window.setTimeout(() => {
                    if (!cancelled) {
                        scrollToBottomRef.current(false)
                    }
                }, 100)
            } catch (cause) {
                console.error(cause)
                if (!cancelled) {
                    setError(errorMessage(cause))
                }
            } finally {
                if (!cancelled) {
                    setLoading(false)
                }
            }
        }

        void loadData()
        return () => {
            cancelled = true
        }
    }, [chatId, applyParticipants])

    const loadOlderMessages = useCallback(async () => {
        const oldestMessage = messages[0]
        if (
            !chatId ||
            !oldestMessage ||
            !hasMoreMessagesRef.current ||
            loadingMoreRef.current
        ) {
            return
        }

        const requestChatId = chatId
        const requestId = ++paginationRequestIdRef.current
        const container = messagesListRef.current
        const previousScroll = container
            ? {
                  scrollHeight: container.scrollHeight,
                  scrollTop: container.scrollTop,
              }
            : null

        loadingMoreRef.current = true
        setIsLoadingMore(true)
        try {
            const olderMessages = await getMessages(requestChatId, {
                limit: MESSAGE_PAGE_SIZE,
                beforeSentAt: oldestMessage.sent_at,
                beforeId: oldestMessage.id,
            }) as Message[]

            if (
                activeChatIdRef.current !== requestChatId ||
                paginationRequestIdRef.current !== requestId
            ) {
                return
            }

            hasMoreMessagesRef.current =
                olderMessages.length >= MESSAGE_PAGE_SIZE
            setHasMoreMessages(hasMoreMessagesRef.current)

            const existingIds = new Set(messages.map(message => message.id))
            const uniqueOlderMessages = olderMessages.filter(
                message => !existingIds.has(message.id)
            )
            if (uniqueOlderMessages.length > 0) {
                if (previousScroll) {
                    pendingScrollAdjustmentRef.current = previousScroll
                }
                setMessages(previous => {
                    const currentIds = new Set(
                        previous.map(message => message.id)
                    )
                    const notYetLoaded = uniqueOlderMessages.filter(
                        message => !currentIds.has(message.id)
                    )
                    return notYetLoaded.length > 0
                        ? [...notYetLoaded, ...previous]
                        : previous
                })
            }
        } catch (cause) {
            if (activeChatIdRef.current === requestChatId) {
                console.error(cause)
                setError(errorMessage(cause))
            }
        } finally {
            if (paginationRequestIdRef.current === requestId) {
                loadingMoreRef.current = false
                setIsLoadingMore(false)
            }
        }
    }, [chatId, messages])

    const handleMessagesScroll = useCallback(() => {
        const container = messagesListRef.current
        if (
            container &&
            container.scrollTop <= 80 &&
            hasMoreMessagesRef.current &&
            !loadingMoreRef.current
        ) {
            void loadOlderMessages()
        }
    }, [loadOlderMessages])

    const loadMessagesUntil = useCallback(async (targetId: string) => {
        const requestChatId = chatId
        if (!requestChatId) {
            return false
        }
        if (messagesRef.current.some(message => message.id === targetId)) {
            return true
        }
        while (
            loadingMoreRef.current &&
            activeChatIdRef.current === requestChatId
        ) {
            await new Promise(resolve => window.setTimeout(resolve, 40))
            if (messagesRef.current.some(message => message.id === targetId)) {
                return true
            }
        }
        if (activeChatIdRef.current !== requestChatId) {
            return false
        }

        const requestId = ++paginationRequestIdRef.current
        let workingMessages = messagesRef.current
        loadingMoreRef.current = true
        setIsLoadingMore(true)

        try {
            while (
                hasMoreMessagesRef.current &&
                activeChatIdRef.current === requestChatId &&
                paginationRequestIdRef.current === requestId
            ) {
                const oldestMessage = workingMessages[0]
                if (!oldestMessage) {
                    break
                }

                const container = messagesListRef.current
                const previousScroll = container
                    ? {
                          scrollHeight: container.scrollHeight,
                          scrollTop: container.scrollTop,
                      }
                    : null
                const olderMessages = await getMessages(requestChatId, {
                    limit: MESSAGE_PAGE_SIZE,
                    beforeSentAt: oldestMessage.sent_at,
                    beforeId: oldestMessage.id,
                })

                if (
                    activeChatIdRef.current !== requestChatId ||
                    paginationRequestIdRef.current !== requestId
                ) {
                    return false
                }

                const existingIds = new Set(
                    workingMessages.map(message => message.id)
                )
                const uniqueOlderMessages = olderMessages.filter(
                    message => !existingIds.has(message.id)
                )
                if (uniqueOlderMessages.length === 0) {
                    hasMoreMessagesRef.current = false
                    setHasMoreMessages(false)
                    break
                }

                workingMessages = [...uniqueOlderMessages, ...workingMessages]
                messagesRef.current = workingMessages
                if (previousScroll) {
                    pendingScrollAdjustmentRef.current = previousScroll
                }
                setMessages(previous => {
                    const currentIds = new Set(
                        previous.map(message => message.id)
                    )
                    const newMessages = uniqueOlderMessages.filter(
                        message => !currentIds.has(message.id)
                    )
                    return newMessages.length > 0
                        ? [...newMessages, ...previous]
                        : previous
                })

                hasMoreMessagesRef.current =
                    olderMessages.length >= MESSAGE_PAGE_SIZE
                setHasMoreMessages(hasMoreMessagesRef.current)

                if (workingMessages.some(message => message.id === targetId)) {
                    return true
                }
            }
            return false
        } catch (cause) {
            if (activeChatIdRef.current === requestChatId) {
                console.error(cause)
                setError(errorMessage(cause))
            }
            return false
        } finally {
            if (paginationRequestIdRef.current === requestId) {
                loadingMoreRef.current = false
                setIsLoadingMore(false)
            }
        }
    }, [chatId])

    useEffect(() => {
        if (participants.length === 0) {
            return
        }

        let cancelled = false
        const loadAvatars = async () => {
            const userIds = Array.from(
                new Set(
                    participants
                        .map(getParticipantUserId)
                        .filter(Boolean)
                )
            )
            const usersToLoad = userIds.filter(
                userId => !userAvatarUrls[userId]
            )
            if (usersToLoad.length === 0) {
                return
            }

            const results = await Promise.all(
                usersToLoad.map(async userId => {
                    try {
                        const url = await getUserAvatar(userId)
                        return typeof url === 'string'
                            ? { userId, url }
                            : null
                    } catch (cause) {
                        console.error(
                            `Avatar load error for user ${userId}:`,
                            cause
                        )
                        return null
                    }
                })
            )

            if (cancelled) {
                return
            }

            const loadedAvatars = results.filter(
                (
                    result
                ): result is { userId: string; url: string } =>
                    result !== null && Boolean(result.url)
            )
            if (loadedAvatars.length > 0) {
                setUserAvatarUrls(previous => ({
                    ...previous,
                    ...Object.fromEntries(
                        loadedAvatars.map(({ userId, url }) => [
                            userId,
                            url,
                        ])
                    ),
                }))
            }
        }

        void loadAvatars()
        return () => {
            cancelled = true
        }
    }, [participants, userAvatarUrls])

    useEffect(
        () => () => {
            Object.values(userAvatarUrls).forEach(url => {
                if (url.startsWith('blob:')) {
                    URL.revokeObjectURL(url)
                }
            })
        },
        [userAvatarUrls]
    )

    const addChatParticipant = async (contactId: string) => {
        if (!contactId || !chatId) {
            return false
        }
        try {
            setError(null)
            await addParticipant(chatId, contactId)
            const loadedParticipants = await getParticipants(chatId)
            applyParticipants(loadedParticipants)
            return true
        } catch (cause) {
            console.error(cause)
            setError(errorMessage(cause))
            return false
        }
    }

    const removeChatParticipant = async (participant: Participant) => {
        const participantId = participant.id
        const userId = getParticipantUserId(participant)

        if (!chatId || !participantId) {
            return
        }

        try {
            setError(null)
            await removeParticipant(chatId, participantId)
            setParticipants(previous =>
                previous.filter(item => item.id !== participantId)
            )
            if (userId) {
                setOnlineUsers(previous => {
                    const next = new Set(previous)
                    next.delete(userId)
                    return next
                })
            }
        } catch (cause) {
            console.error(cause)
            setError(errorMessage(cause))
        }
    }

	const leaveCurrentChat = async () => {
        if (!chatId) {
            return
        }
        if (!window.confirm('Покинуть группу?')) {
            return
        }
        try {
            setError(null)
            await leaveChat(chatId)
            navigate('/')
        } catch (cause) {
            console.error(cause)
            setError(errorMessage(cause))
		}
	}

	const refreshChat = useCallback(async () => {
		if (!chatId) {
			return
		}

		try {
			const refreshedChat = await getChat(chatId)
			if (activeChatIdRef.current === chatId) {
				setChat(refreshedChat)
			}
		} catch (cause) {
			console.error('Failed to refresh chat after chat:update:', cause)
		}
	}, [chatId])

	return {
        messages,
        setMessages,
        messagesListRef,
        hasMoreMessages,
        isLoadingMore,
        handleMessagesScroll,
		loadMessagesUntil,
		refreshChat,
		chat,
        participants,
        setParticipants,
        loading,
        error,
        setError,
        onlineUsers,
        setOnlineUsers,
        userAvatarUrls,
        addChatParticipant,
        removeChatParticipant,
        leaveCurrentChat,
    }
}
