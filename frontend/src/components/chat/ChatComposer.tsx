import type { ChangeEvent, RefObject } from 'react'
import { useCallback, useEffect, useRef } from 'react'
import type { Message } from './chat.types'
import { formatFileSize, formatRecordingTime } from './chat.utils'

type ChatComposerProps = {
    text: string
    selectedFile: File | null
    replyingTo: Message | null
    sending: boolean
    error: string | null
    isRecording: boolean
    recordingTime: number
    imageInputRef: RefObject<HTMLInputElement | null>
    videoInputRef: RefObject<HTMLInputElement | null>
    fileInputRef: RefObject<HTMLInputElement | null>
    onTextChange: (value: string) => void
    onTypingStart: () => void
    onTypingStop: () => void
    onKeyDown: (event: React.KeyboardEvent<HTMLInputElement>) => void
    onSend: () => void
    onFileChange: (event: ChangeEvent<HTMLInputElement>) => void
    onRemoveSelectedFile: () => void
    onCancelReply: () => void
    onStartRecording: () => void
    onStopRecording: () => void
}

export default function ChatComposer({
    text,
    selectedFile,
    replyingTo,
    sending,
    error,
    isRecording,
    recordingTime,
    imageInputRef,
    videoInputRef,
    fileInputRef,
    onTextChange,
    onTypingStart,
    onTypingStop,
    onKeyDown,
    onSend,
    onFileChange,
    onRemoveSelectedFile,
    onCancelReply,
    onStartRecording,
    onStopRecording,
}: ChatComposerProps) {
    const TYPING_THROTTLE_MS = 2000
    const TYPING_IDLE_MS = 2500
    const lastTypingSentRef = useRef(0)
    const typingIdleTimerRef = useRef<number | null>(null)
    const isTypingActiveRef = useRef(false)
    const onTypingStopRef = useRef(onTypingStop)

    onTypingStopRef.current = onTypingStop

    const stopTypingNow = useCallback(() => {
        if (typingIdleTimerRef.current !== null) {
            window.clearTimeout(typingIdleTimerRef.current)
            typingIdleTimerRef.current = null
        }
        if (isTypingActiveRef.current) {
            isTypingActiveRef.current = false
            onTypingStop()
        }
    }, [onTypingStop])

    const handleTextChange = useCallback((value: string) => {
        onTextChange(value)

        if (!value.trim()) {
            stopTypingNow()
            return
        }

        const now = Date.now()
        if (
            !isTypingActiveRef.current ||
            now - lastTypingSentRef.current >= TYPING_THROTTLE_MS
        ) {
            lastTypingSentRef.current = now
            isTypingActiveRef.current = true
            onTypingStart()
        }

        if (typingIdleTimerRef.current !== null) {
            window.clearTimeout(typingIdleTimerRef.current)
        }
        typingIdleTimerRef.current = window.setTimeout(() => {
            stopTypingNow()
        }, TYPING_IDLE_MS)
    }, [onTextChange, onTypingStart, stopTypingNow])

    useEffect(() => {
        return () => {
            if (typingIdleTimerRef.current !== null) {
                window.clearTimeout(typingIdleTimerRef.current)
            }
            if (isTypingActiveRef.current) {
                isTypingActiveRef.current = false
                onTypingStopRef.current()
            }
        }
    }, [])

    const handleKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
        if (event.key === 'Enter' && !event.shiftKey) {
            stopTypingNow()
        }
        onKeyDown(event)
    }

    const handleSend = () => {
        stopTypingNow()
        onSend()
    }

    return (
        <>
            <input
                ref={imageInputRef}
                type="file"
                accept="image/*"
                hidden
                onChange={onFileChange}
            />
            <input
                ref={videoInputRef}
                type="file"
                accept="video/*"
                hidden
                onChange={onFileChange}
            />
            <input
                ref={fileInputRef}
                type="file"
                hidden
                onChange={onFileChange}
            />

            {replyingTo && (
                <div className="reply-composer-preview">
                    <div className="reply-composer-content">
                        <strong>
                            Ответ для {replyingTo.sender.username || replyingTo.sender.phone_number}
                        </strong>
                        <span>
                            {replyingTo.text || replyingTo.attachments[0]?.file_name || 'Вложение'}
                        </span>
                    </div>
                    <button type="button" onClick={onCancelReply} aria-label="Отменить ответ">
                        ×
                    </button>
                </div>
            )}

            {selectedFile && (
                <div className="selected-file">
                    <div className="selected-file-info">
                        <span className="selected-file-name">
                            {selectedFile.name}
                        </span>
                        <span className="selected-file-size">
                            {formatFileSize(selectedFile.size)}
                        </span>
                    </div>
                    <button
                        type="button"
                        onClick={onRemoveSelectedFile}
                        className="selected-file-remove"
                    >
                        ×
                    </button>
                </div>
            )}

            {isRecording && (
                <div className="recording-panel">
                    <span>
                        Запись: {formatRecordingTime(recordingTime)}
                    </span>
                    <button type="button" onClick={onStopRecording}>
                        Остановить
                    </button>
                </div>
            )}

            <div className="chat-input-row">
                <div className="attachment-buttons">
                    <button
                        type="button"
                        className="attachment-button"
                        onClick={() => imageInputRef.current?.click()}
                    >
                        Фото
                    </button>
                    <button
                        type="button"
                        className="attachment-button"
                        onClick={() => videoInputRef.current?.click()}
                    >
                        Видео
                    </button>
                    <button
                        type="button"
                        className="attachment-button"
                        onClick={() => fileInputRef.current?.click()}
                    >
                        Файл
                    </button>
                    {!isRecording ? (
                        <button
                            type="button"
                            className="attachment-button"
                            onClick={onStartRecording}
                        >
                            Аудио
                        </button>
                    ) : (
                        <button
                            type="button"
                            className="attachment-button"
                            onClick={onStopRecording}
                        >
                            Стоп
                        </button>
                    )}
                </div>

                <input
                    className="message-input"
                    placeholder="Напишите сообщение..."
                    value={text}
                    onChange={event => handleTextChange(event.target.value)}
                    onKeyDown={handleKeyDown}
                />
                <button
                    type="button"
                    className="send-button"
                    onClick={handleSend}
                    disabled={sending || (!text.trim() && !selectedFile)}
                >
                    {sending ? '...' : 'Отправить'}
                </button>
            </div>
            {error && <div className="chat-error">{error}</div>}
        </>
    )
}
