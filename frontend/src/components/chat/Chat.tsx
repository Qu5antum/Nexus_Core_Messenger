import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import ChatComposer from './ChatComposer'
import ChatHeader from './ChatHeader'
import ChatMessages from './ChatMessages'
import ChatSidebar from './ChatSidebar'
import ForwardModal from './ForwardModal'
import type { Participant, Message } from './chat.types'
import { forwardMessage } from '../../api/messages'
import {
    formatLastSeen,
    getParticipantUserId,
} from './chat.utils'
import { useChatAttachments } from './useChatAttachments'
import { useChatData } from './useChatData'
import { useChatMessages } from './useChatMessages'
import { useChatWebSocket } from './useChatWebSocket'
import { useVoiceRecording } from './useVoiceRecording'

export default function Chat() {
    const [forwardingMessage, setForwardingMessage] = useState<Message | null>(null);

    const handleForwardSubmit = async (targetChatIds: string[]) => {
        if (!forwardingMessage) return;
        
        await forwardMessage(forwardingMessage.id, {
            chat_ids: targetChatIds
        });
        
        setForwardingMessage(null);
    };

	const { chatId = '' } = useParams()
	const navigate = useNavigate()
    const handleParticipantRemoved = useCallback(() => navigate('/'), [navigate])
    const currentUserId = localStorage.getItem('user_id') || ''
    const messagesEndRef = useRef<HTMLDivElement>(null)
    const messageRefs = useRef(new Map<string, HTMLDivElement>())
    const highlightTimerRef = useRef<number | null>(null)
    const [highlightedMessageId, setHighlightedMessageId] = useState<string | null>(null)
    const [pendingJumpId, setPendingJumpId] = useState<string | null>(null)
    const [newParticipantContactId, setNewParticipantContactId] = useState('')

    const registerMessageElement = useCallback(
        (messageId: string, element: HTMLDivElement | null) => {
            if (element) {
                messageRefs.current.set(messageId, element)
            } else {
                messageRefs.current.delete(messageId)
            }
        },
        []
    )

    const scrollToMessage = useCallback((messageId: string) => {
        const element = messageRefs.current.get(messageId)
        if (!element) {
            return false
        }

        element.scrollIntoView({ behavior: 'smooth', block: 'center' })
        setHighlightedMessageId(messageId)
        if (highlightTimerRef.current !== null) {
            window.clearTimeout(highlightTimerRef.current)
        }
        highlightTimerRef.current = window.setTimeout(() => {
            setHighlightedMessageId(current =>
                current === messageId ? null : current
            )
        }, 1500)
        return true
    }, [])

    const scrollToBottom = useCallback((smooth = true) => {
        messagesEndRef.current?.scrollIntoView({
            behavior: smooth ? 'smooth' : 'auto',
        })
    }, [])

    const chatData = useChatData({
        chatId,
        scrollToBottom,
        navigate,
    })
    const handleJumpToMessage = useCallback(async (messageId: string) => {
        if (scrollToMessage(messageId)) {
            return
        }

        setPendingJumpId(messageId)
        const found = await chatData.loadMessagesUntil(messageId)
        if (!found) {
            setPendingJumpId(current =>
                current === messageId ? null : current
            )
        }
    }, [chatData.loadMessagesUntil, scrollToMessage])

    useEffect(() => {
        if (pendingJumpId && scrollToMessage(pendingJumpId)) {
            setPendingJumpId(null)
        }
    }, [pendingJumpId, chatData.messages, scrollToMessage])

    useEffect(() => () => {
        if (highlightTimerRef.current !== null) {
            window.clearTimeout(highlightTimerRef.current)
        }
    }, [])
    const scrollToBottomIfNear = useCallback(() => {
        const container = chatData.messagesListRef.current
        if (!container) {
            scrollToBottom()
            return
        }

        const distanceFromBottom =
            container.scrollHeight - container.scrollTop - container.clientHeight
        if (distanceFromBottom < 160) {
            scrollToBottom()
        }
    }, [chatData.messagesListRef, scrollToBottom])
    const attachments = useChatAttachments(chatId, chatData.messages)
    const messageActions = useChatMessages({
        chatId,
        currentUserId: localStorage.getItem('user_id') || '',
        setMessages: chatData.setMessages,
        setError: chatData.setError,
        selectedFile: attachments.selectedFile,
        setSelectedFile: attachments.setSelectedFile,
        scrollToBottom: () => scrollToBottom(),
    })
    const voiceRecording = useVoiceRecording({
        setSelectedFile: attachments.setSelectedFile,
        setError: chatData.setError,
    })

    useChatWebSocket({
        chatId,
        currentUserId,
        setMessages: chatData.setMessages,
        setSearchResults: messageActions.setSearchResults,
				setOnlineUsers: chatData.setOnlineUsers,
			setParticipants: chatData.setParticipants,
			scrollToBottom: scrollToBottomIfNear,
			onParticipantRemoved: handleParticipantRemoved,
	})

    const currentUsername = localStorage.getItem('username') || ''
    const isGroupChat = chatData.chat?.is_group === true
    const isOwner =
        isGroupChat && chatData.chat?.owner_id === currentUserId

    const privateParticipant = !isGroupChat
        ? chatData.participants.find(
              participant =>
                  getParticipantUserId(participant) !== currentUserId
          )
        : null
    const privateUser = privateParticipant?.user
    const privateUserId =
        privateUser?.id || privateParticipant?.user_id || ''
    const privateUserName =
        privateUser?.username ||
        privateUser?.phone_number ||
        'Пользователь'
    const privateUserOnline = privateUserId
        ? chatData.onlineUsers.has(privateUserId) ||
          privateUser?.is_online === true
        : false
    const privateUserLastSeen = privateUser?.last_seen_at || null

    const title = isGroupChat
        ? chatData.chat?.title || 'Группа'
        : privateUserName || chatData.chat?.title || 'Чат'

    const handleAddParticipant = async () => {
        const contactId = newParticipantContactId.trim()
        if (!contactId || !chatId) {
            return
        }
        if (await chatData.addChatParticipant(contactId)) {
            setNewParticipantContactId('')
        }
    }

    const handleParticipantClick = (userId: string) => {
        if (userId === currentUserId) {
            navigate('/profile')
            return
        }
        navigate(`/profile/${userId}`)
    }

    const renderChatMessages = (mode: 'list' | 'search') => (
        <ChatMessages
            mode={mode}
            currentUserId={currentUserId}
            currentUsername={currentUsername}
            isGroupChat={isGroupChat}
            messages={chatData.messages}
            searchResults={messageActions.searchResults}
            isSearching={messageActions.isSearching}
            loading={chatData.loading}
            isLoadingMore={chatData.isLoadingMore}
            hasMoreMessages={chatData.hasMoreMessages}
            participants={chatData.participants}
            messagesEndRef={messagesEndRef}
            messagesListRef={chatData.messagesListRef}
            onMessagesScroll={chatData.handleMessagesScroll}
            attachmentUrls={attachments.attachmentUrls}
            editingMessageId={messageActions.editingMessageId}
            editingText={messageActions.editingText}
            editingLoading={messageActions.editingLoading}
            deletingMessageId={messageActions.deletingMessageId}
            onEditingTextChange={messageActions.setEditingText}
            onSaveEdit={() => void messageActions.handleSaveEdit()}
            onCancelEdit={messageActions.handleCancelEdit}
            onStartEdit={messageActions.handleStartEdit}
            onReplyClick={messageActions.handleStartReply}
            onJumpToMessage={handleJumpToMessage}
            onMessageElement={registerMessageElement}
            highlightedMessageId={highlightedMessageId}
            onDeleteMessage={id =>
                void messageActions.handleDeleteMessage(id)
            }
            onForwardClick={setForwardingMessage} 
        />
    )

    return (
        <div className="chat-page">
            <ChatHeader
                title={title}
                isGroupChat={isGroupChat}
                privateUserId={privateUserId}
                privateUserOnline={privateUserOnline}
                privateUserLastSeen={privateUserLastSeen}
                participantCount={chatData.participants.length}
                searchText={messageActions.searchText}
                searchLoading={messageActions.searchLoading}
                isSearching={messageActions.isSearching}
                onSearchTextChange={messageActions.setSearchText}
                onSearchKeyDown={messageActions.handleSearchKeyDown}
                onSearch={() => void messageActions.handleSearch()}
                onClearSearch={messageActions.handleClearSearch}
                formatLastSeen={formatLastSeen}
            />

            {renderChatMessages('search')}

            <div className="chat-grid">
                <section className="chat-window">
                    {renderChatMessages('list')}
                    <ChatComposer
                        text={messageActions.text}
                        selectedFile={attachments.selectedFile}
                        replyingTo={messageActions.replyingTo}
                        sending={messageActions.sending}
                        error={chatData.error}
                        isRecording={voiceRecording.isRecording}
                        recordingTime={voiceRecording.recordingTime}
                        imageInputRef={attachments.imageInputRef}
                        videoInputRef={attachments.videoInputRef}
                        fileInputRef={attachments.fileInputRef}
                        onTextChange={messageActions.setText}
                        onKeyDown={messageActions.handleKeyDown}
                        onSend={() =>
                            void messageActions.handleSend()
                        }
                        onFileChange={event => {
                            if (event.target.files?.[0]) {
                                chatData.setError(null)
                            }
                            attachments.handleFileChange(event)
                        }}
                        onRemoveSelectedFile={
                            attachments.handleRemoveSelectedFile
                        }
                        onCancelReply={messageActions.handleCancelReply}
                        onStartRecording={() =>
                            void voiceRecording.startRecording()
                        }
                        onStopRecording={voiceRecording.stopRecording}
                    />
                </section>

                {isGroupChat && (
                    <ChatSidebar
                        key={chatId}
                        chatId={chatId}
                        currentUserId={currentUserId}
                        participants={chatData.participants}
                        onlineUsers={chatData.onlineUsers}
                        userAvatarUrls={chatData.userAvatarUrls}
                        isOwner={isOwner}
                        newParticipantContactId={newParticipantContactId}
                        onContactChange={setNewParticipantContactId}
                        onAddParticipant={() =>
                            void handleAddParticipant()
                        }
                        onRemoveParticipant={(participant: Participant) =>
                            void chatData.removeChatParticipant(participant)
                        }
                        onLeaveChat={() =>
                            void chatData.leaveCurrentChat()
                        }
                        onParticipantClick={handleParticipantClick}
                    />
                )}
            </div>

            <ForwardModal
                isOpen={Boolean(forwardingMessage)}
                onClose={() => setForwardingMessage(null)}
                onForward={handleForwardSubmit}
            />
        </div>
    )
}
