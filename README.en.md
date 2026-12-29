# Messenger Service

Messenger Service is a full-stack web messenger for private and group conversations. It combines a React client with an asynchronous FastAPI service backed by PostgreSQL, Redis, and WebSockets.

> The application interface is currently localized in Russian.

## Table of Contents

- [Features](#features)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Quick Start with Docker](#quick-start-with-docker)
- [Configuration](#configuration)
- [Local Development](#local-development)
- [Main API Routes](#main-api-routes)
- [WebSocket Events](#websocket-events)
- [Redis and Rate Limiting](#redis-and-rate-limiting)
- [Testing](#testing)

## Features

### Accounts and profiles

- Registration with username, phone number, password, and password confirmation.
- Login with username and password using an OAuth2-compatible form.
- JWT access and refresh tokens with automatic session renewal in the frontend.
- `USER` and `ADMIN` roles.
- Edit username, phone number, email, and profile description.
- Upload and view user avatars.
- View another user's profile and shared groups.
- Display online status and `last_seen_at`.

### Contacts

- Add a user by phone number.
- Assign a personal alias to a contact.
- Search by name, phone number, or alias.
- Edit and delete contacts.
- Quickly open or create a private chat from a contact card.
- Load contact avatars.

### Chats

- Private chats based on contacts.
- Group chats with title, description, and avatar.
- Search chats by title or private-chat participant name.
- Edit group title, description, avatar, and owner.
- Add participants from the address book.
- Search participants and remove users permitted to manage the group.
- Leave a group chat.
- Mark the active chat as read.
- Display an unread-message count for every chat.
- Dedicated admin route for deleting chats.

### Messages and attachments

- Send text messages.
- Send images, videos, regular files, and browser-recorded voice messages.
- Preview a selected file before sending.
- Edit own messages with an edit timestamp.
- Delete own messages.
- Reply to a specific message and jump back to the original item.
- Forward one message to multiple selected chats.
- Show a forwarded-message label.
- Load attachments through a dedicated endpoint and render them by MIME type:
  - images;
  - videos;
  - audio;
  - ordinary files with download links.
- Attachment filenames with non-ASCII characters use RFC 5987 `filename*` in `Content-Disposition`, with an ASCII fallback name.
- Paginate message history by timestamp and message ID.
- Search message text inside the selected chat.
- Scroll to the latest message and load older history at the top of the list.

### Real-time interface

- Two-column layout: chat list and conversation window.
- Login, registration, profile, and address-book pages.
- Update messages, chat list, participants, chat metadata, and read status over WebSocket.
- Online/offline events and last-seen formatting.
- Redis TTL-backed typing indicators delivered through Pub/Sub.
- Automatic WebSocket reconnection and re-marking of the active chat as read after reconnecting.
- Case-insensitive UUID normalization for read status and persistence of updated `last_read_at`.
- Responsive layout for desktop and mobile screen sizes.

## Tech Stack

| Layer | Technologies |
|---|---|
| Frontend | React 19, TypeScript 6, React Router, Axios, Vite 8 |
| Backend | Python 3.12, FastAPI 0.136, Pydantic 2 |
| Database | PostgreSQL 15, SQLAlchemy 2.0, asyncpg, Alembic |
| Security | JWT (python-jose), Passlib + Argon2 |
| Realtime | WebSocket, Redis Pub/Sub |
| Cache and limits | Redis 7/async Redis client |
| Production frontend | Node 20 build stage, Nginx |
| Containers | Docker and Docker Compose |

## Architecture

```text
React + TypeScript
       | HTTP REST
       | WebSocket
       v
FastAPI
├── API endpoints
├── Pydantic schemas
├── service layer
├── repository layer
├── Unit of Work
├── JWT authentication
├── Redis publisher/subscriber
└── WebSocket connection manager
       |
       +--> Redis Pub/Sub, TTL cache, and rate limiting
       |
       v
   PostgreSQL
```

The backend is split into layers:

1. **Endpoints** accept HTTP and WebSocket requests.
2. **Schemas** define Pydantic input and output models.
3. **Services** implement account, contact, chat, participant, and message rules.
4. **Repositories** execute asynchronous SQLAlchemy queries.
5. **Unit of Work** groups repositories and controls one operation's commit/rollback.
6. **Redis subscriber** consumes Pub/Sub events and forwards them over WebSocket.

REST requests persist data in PostgreSQL. Message, read-status, and participant changes are published to Redis, and the subscriber forwards events to connected users.

## Project Structure

```text
Messenger_Service/
├── backend/
│   ├── src/
│   │   ├── api/
│   │   │   ├── dependencies/
│   │   │   ├── endpoints/
│   │   │   └── schemas/
│   │   ├── auth/
│   │   ├── core/
│   │   ├── database/
│   │   ├── exception_handlers/
│   │   ├── middleware/
│   │   ├── publisher/
│   │   ├── redis/
│   │   ├── repositories/
│   │   ├── services/
│   │   ├── subscriber/
│   │   ├── transactions/
│   │   └── websocket/
│   ├── migrations/
│   ├── tests/
│   ├── avatars/
│   ├── uploads/
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/chat/
│   │   └── pages/
│   ├── package.json
│   ├── nginx.conf
│   └── Dockerfile
├── docker-compose.yml
├── README.md
└── README.en.md
```

## Quick Start with Docker

### Requirements

- Docker 20.10 or newer;
- Docker Compose v2.

### Start

```bash
git clone <repository-url>
cd Messenger_Service

cp backend/.env.example backend/.env
docker compose up --build
```

On the first start, the backend container runs `alembic upgrade head` and then starts Uvicorn.

| Service | Address |
|---|---|
| Web interface | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |

Stop and remove containers:

```bash
docker compose down
```

Remove containers and data volumes:

```bash
docker compose down -v
```

## Configuration

The environment template is `backend/.env.example`:

```dotenv
DB_HOST=db
DB_PORT=5432
DB_USER=postgres
DB_PASS=postgres
DB_NAME=chat_service_db

SECRET_KEY=your-secret-key-change-me
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7

UPLOAD_DIR=uploads
AVATAR_DIR=avatars

APP_NAME=Nexus_Core_Messenger
DEBUG=True
CORS_ORIGINS=["*"]

REDIS_URL=redis://localhost:6379/0
```

Docker Compose overrides connection variables in its `environment` section. Inside containers, use the service names `db` and `redis` instead of `localhost`.

Replace secrets and the PostgreSQL password before deployment.

The frontend build accepts `VITE_API_URL`:

```bash
VITE_API_URL=http://localhost:8000 npm run build
```

When unset, the client uses `http://localhost:8000`.

## Local Development

### Backend

From the repository root:

```bash
cd backend
python -m venv .venv
```

Windows:

```powershell
.venv\Scripts\Activate.ps1
```

Linux/macOS:

```bash
source .venv/bin/activate
```

Install and run:

```bash
pip install -r requirements.txt
cp .env.example .env

alembic upgrade head
uvicorn src.main:app --reload --host 127.0.0.1 --port 8000
```

For local database services, set `DB_HOST=localhost` and `REDIS_URL=redis://localhost:6379/0`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The Vite development server is typically available at http://localhost:5173.

Other frontend commands:

```bash
npm run build
npm run lint
npm run preview
```

## Main API Routes

Base prefix: `/api`.

### Authentication

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/api/user/register` | Register |
| `POST` | `/api/user/login` | Login via OAuth2 form |
| `POST` | `/api/user/refresh` | Refresh the access token |

### Users

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/user/profile` | Current user profile |
| `PATCH` | `/api/user/update/profile` | Update profile and avatar |
| `GET` | `/api/user/avatar` | Current user avatar |
| `GET` | `/api/user/{user_id}/profile` | Another user's profile |
| `GET` | `/api/user/{user_id}/avatar` | Another user's avatar |

### Contacts

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/api/user/contact` | Add a contact |
| `GET` | `/api/user/contact/all` | List contacts |
| `PATCH` | `/api/user/contact/{contact_id}` | Change an alias |
| `DELETE` | `/api/user/contact/{contact_id}` | Delete a contact |
| `GET` | `/api/user/contact/search?contact=...` | Search contacts |

### Chats and participants

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/api/chat/private_chat/contact/{contact_id}` | Create a private chat |
| `POST` | `/api/chat/group_chat` | Create a group |
| `GET` | `/api/chat/all` | List chats |
| `GET` | `/api/chat/{chat_id}` | Get chat details |
| `GET` | `/api/chat/search?chat_title=...` | Search chats |
| `PATCH` | `/api/chat/{chat_id}` | Update chat |
| `GET` | `/api/chat/{chat_id}/avatar` | Get chat avatar |
| `PUT` | `/api/chat/{chat_id}/read` | Mark chat as read |
| `GET` | `/api/chat/{chat_id}/unread_messages` | Get unread count |
| `GET` | `/api/user/{user_id}/chat/all` | Shared chats with a user |
| `POST` | `/api/chat/{chat_id}/contact/{contact_id}` | Add participant |
| `GET` | `/api/chat/{chat_id}/participants` | List participants |
| `GET` | `/api/chat/{chat_id}/participant/search?query=...` | Search participants |
| `DELETE` | `/api/chat/{chat_id}/participant/{participant_id}` | Remove participant |
| `DELETE` | `/api/chat/{chat_id}/leave` | Leave chat |
| `DELETE` | `/api/admin/chat/{chat_id}` | Admin chat deletion |

### Messages

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/api/chat/{chat_id}` | Send a message |
| `GET` | `/api/chat/{chat_id}/messages` | Paginated history |
| `GET` | `/api/message/{message_id}` | Get a message |
| `PUT` | `/api/chat/{chat_id}/message/{message_id}` | Edit a message |
| `DELETE` | `/api/chat/{chat_id}/message/{message_id}` | Delete a message |
| `GET` | `/api/chat/{chat_id}/message/search_message?message_text=...` | Search in a chat |
| `POST` | `/api/chat/{chat_id}/message/{message_id}/reply` | Reply with text or a file |
| `POST` | `/api/chat/message/{message_id}/forward_message` | Forward to multiple chats |
| `GET` | `/api/chat/{chat_id}/attachment/{attachment_id}` | Download or open an attachment |

The complete interactive route list is available in Swagger UI at http://localhost:8000/docs.

## WebSocket Events

Connection:

```text
ws://localhost:8000/api/ws?token=<access_token>
```

Important inbound and outbound events:

- `ping` / `pong`;
- `typing_start` / `typing_stop`;
- `message_created`;
- `message_updated`;
- `message_deleted`;
- `chat.read`;
- `chat:update`;
- `participant.add`;
- `participant.remove`;
- `participant.leave`;
- `participant.removed`;
- `user.online`;
- `user.offline`.

The Redis subscriber listens to channels named `chat:<chat_id>` and forwards events to users through their WebSocket connection. Presence events are published when a WebSocket client connects or disconnects.

## Redis and Rate Limiting

Redis is used for:

- chat Pub/Sub events;
- TTL-backed typing state with refreshed lifetime;
- TTL caching;
- counters and auxiliary state;
- request rate limiting.

Current application limits:

| Group | Limit | Window |
|---|---:|---:|
| Auth | 5 requests | 60 seconds |
| Chat | 30 requests | 60 seconds |
| Participants | 10 requests | 60 seconds |
| Messages | 40 requests | 60 seconds |
| Users | 10 requests | 60 seconds |
| Contacts | 20 requests | 60 seconds |

### Unit of Work

Service operations receive a Unit of Work factory, open an async session, and use a repository set:

- successful completion triggers `commit`;
- exceptions trigger `rollback`;
- the session closes in either case.

This keeps SQLAlchemy transactions at business-operation boundaries and reduces session leaks.

## Testing

Backend tests are located in `backend/tests`:

```bash
cd backend
pytest
```

Pytest configuration is in `backend/pyproject.toml`: tests are discovered in `tests`, and asynchronous tests plus asyncio support are enabled.

Frontend checks:

```bash
cd frontend
npm run lint
npm run build
```
