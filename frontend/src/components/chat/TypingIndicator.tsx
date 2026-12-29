import type { TypingUser } from './chat.types'
import './TypingIndicator.css'

type TypingIndicatorProps = {
    typingUsers: TypingUser[]
    isGroup: boolean
}

export default function TypingIndicator({
    typingUsers,
    isGroup,
}: TypingIndicatorProps) {
    if (typingUsers.length === 0) {
        return null
    }

    let label = 'печатает'
    if (isGroup) {
        if (typingUsers.length === 1) {
            label = `${typingUsers[0].name} печатает`
        } else if (typingUsers.length <= 3) {
            label = `${typingUsers.map(user => user.name).join(', ')} печатают`
        } else {
            label = 'Несколько человек печатают'
        }
    }

    return (
        <div className="typing-indicator" aria-live="polite">
            <span className="typing-indicator__label">{label}</span>
            <span className="typing-indicator__dots" aria-hidden="true">
                <span />
                <span />
                <span />
            </span>
        </div>
    )
}
