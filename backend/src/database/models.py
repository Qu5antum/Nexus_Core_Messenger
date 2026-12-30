from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, func, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, DeclarativeBase, relationship
from sqlalchemy import Enum as SQLEnum, Index
from sqlalchemy.dialects.postgresql import UUID
import uuid
import datetime
from enum import Enum
from typing import Optional


class UserRole(str, Enum):
    USER = 'user'
    ADMIN = 'admin'

class MessageType(str, Enum):
    TEXT = "text"
    IMAGE = "image"
    VIDEO = "video"
    VOICE = "voice"
    FILE = "file"

class ChatRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class Base(DeclarativeBase):
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class User(Base):
    __tablename__ = "users"

    username: Mapped[str] = mapped_column(
        unique=True,
        nullable=False,
        index=True
    )

    description: Mapped[str] = mapped_column(nullable=True)

    email: Mapped[str] = mapped_column(
        unique=True, 
        nullable=True, 
        index=True
    )

    phone_number: Mapped[str] = mapped_column(
        unique=True,
        nullable=False,
        index=True
    )

    is_active: Mapped[bool] = mapped_column(default=True, nullable=True)

    avatar_url: Mapped[str] = mapped_column(nullable=True)

    role: Mapped[UserRole] = mapped_column(default=UserRole.USER)
    password: Mapped[str] = mapped_column(nullable=False)

    last_seen_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    participation_in_chats: Mapped[list['ChatParticipant']] = relationship(back_populates="user")
    messages: Mapped[list["Message"]] = relationship(back_populates="sender")

    contacts: Mapped[list["UserContact"]] = relationship(
        foreign_keys="[UserContact.owner_id]",
        back_populates="owner",
        cascade="all, delete-orphan",
    )

    contact_of: Mapped[list["UserContact"]] = relationship(
        foreign_keys="[UserContact.contact_user_id]",
        back_populates="contact_user",
    )


class UserContact(Base):
    __tablename__ = "user_contacts"

    __table_args__ = (
        UniqueConstraint("owner_id", "contact_user_id", name="uq_user_contacts_owner_contact"),
        CheckConstraint("owner_id != contact_user_id", name="ck_user_contacts_no_self"),
    )

    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
    )

    owner: Mapped["User"] = relationship(
        foreign_keys=[owner_id],
        back_populates="contacts",
    )

    contact_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
    )

    contact_user: Mapped["User"] = relationship(
        foreign_keys=[contact_user_id],
        back_populates="contact_of",
    )

    alias: Mapped[str | None] = mapped_column(nullable=True, default=None)


class Chat(Base):
    __tablename__ = "chats"

    is_group: Mapped[bool] = mapped_column(default=False)
    title: Mapped[str | None] = mapped_column(default=None)
    chat_avatar_url: Mapped[str | None] = mapped_column(default=None)
    description: Mapped[str | None] = mapped_column(default=None)

    chat_participants: Mapped[list['ChatParticipant']] = relationship(
        back_populates="chat",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    
    chat_messages: Mapped[list['Message']] = relationship(back_populates="chat", cascade="all, delete-orphan")


class ChatParticipant(Base):
    __tablename__ = "chat_participants"

    __table_args__ = (
        UniqueConstraint("chat_id", "user_id"),
    )

    chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"))
    chat: Mapped['Chat'] = relationship(back_populates="chat_participants")

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    user: Mapped['User'] = relationship(back_populates="participation_in_chats")

    role: Mapped[ChatRole] = mapped_column(
        default=ChatRole.MEMBER,
        nullable=False,
    )

    joined_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), 
        server_default=func.now(),
        default=lambda: datetime.datetime.now(datetime.UTC),
        nullable=False 
    )

    last_read_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    muted_until: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    left_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    is_hidden: Mapped[bool] = mapped_column(
        default=False,
        nullable=False,
    )


class Message(Base):
    __tablename__ = "messages"

    __table_args__ = (
        Index("ix_messages_chat_id_sent_at_id", "chat_id", "sent_at", "id"),
    )
    
    chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chats.id"), index=True)
    chat: Mapped['Chat'] = relationship(back_populates="chat_messages")

    sender_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    sender: Mapped['User'] = relationship(back_populates="messages")

    text: Mapped[Optional[str]] = mapped_column(nullable=True)

    message_type: Mapped[MessageType] = mapped_column(
        SQLEnum(
            MessageType,
            name="messagetype",
            values_callable=lambda enum_cls: [
                item.value for item in enum_cls
            ],
        ),
        default=MessageType.TEXT,
        server_default=MessageType.TEXT.value,
        nullable=False,
        index=True,
    )

    attachments: Mapped[list["MessageAttachment"]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan"
    )

    forwarded_from_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
        default=None
    )

    reply_to_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
        default=None,
    )

    reply_to_message: Mapped[Optional["Message"]] = relationship(
        remote_side="Message.id",
        foreign_keys=[reply_to_message_id],
        lazy="raise"
    )

    sent_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True
    )

    edited_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None
    )

class MessageAttachment(Base):
    __tablename__ = "message_attachments"

    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"),
        index=True,
        nullable=False
    )

    message: Mapped["Message"] = relationship(
        back_populates="attachments"
    )

    file_name: Mapped[str] = mapped_column(
        nullable=False
    )

    file_key: Mapped[str] = mapped_column(
        nullable=False,
        unique=False,
        index=True
    )

    mime_type: Mapped[str] = mapped_column(
        nullable=False
    )

    size: Mapped[int] = mapped_column(
        nullable=False
    )

    duration: Mapped[float | None] = mapped_column(
        nullable=True
    )
