# Messenger Service

A full-stack messaging application built with **FastAPI + React**, supporting private and group chats, text and media messages, forwarding, search, read status, and real-time WebSocket events.

> The application interface is currently in Russian.

## Table of Contents

- [Features](#features)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Quick Start with Docker](#quick-start-with-docker)
- [Configuration](#configuration)
- [Local Development](#local-development)
- [Main API Routes](#main-api-routes)
- [Redis and Caching](#redis-and-caching)
- [Rate Limiting](#rate-limiting)
- [Unit of Work](#unit-of-work)
- [WebSocket and Real-time Events](#websocket-and-real-time-events)
- [Data Model](#data-model)
- [Testing and Troubleshooting](#testing-and-troubleshooting)

## Features

### Accounts and users

- Registration and login by username and password.
- OAuth2-compatible form body for login.
- JWT access and refresh tokens.
- `USER` and `ADMIN` roles.
- View and edit a profile: username, description, and phone number.
- Upload a user avatar and fetch avatars by user ID.
- Track `last_seen_at` and receive online/offline events through WebSocket.
- Find users by phone number.
- View common group chats with another user.

### Chats

- Private chats created by the other user's phone number.
- Group chats with title, description, and avatar.
- Edit chat properties and transfer ownership.
- Add and remove participants by phone number or participant UUID.
- View chat participants.
- Leave a chat.
- Delete a chat through owner/user permissions or a dedicated admin route.
- Chat list with an unread-message count.
- Mark individual chats as read.
- Search groups by title and private chats by the other participant's username.

### Messages

- Text messages.
- Images, videos, regular files, and browser voice recordings.
- Edit and delete messages created by the current user.
- Search message text within a chat.
- Forward one message to multiple chats.
- Forwarded-message label and edit timestamp.
- Sending and read indicators in the UI.
- Attachment downloads through a dedicated endpoint.

### Interface

- Two-column layout: chat list and conversation area.
- Login, registration, and profile pages.
- Chat search in the sidebar.
- Private and group chat creation.
- Edit and delete chat controls.
- Selected-file preview.
- Voice recording with `MediaRecorder` and a duration timer.
- Render images, video, audio, and file download links.
- Automatic scroll to the latest message.

### Infrastructure

- PostgreSQL 15 for persistent data.
- Redis 7 for Pub/Sub, TTL caching, and counters.
- Redis-backed rate limiting for sensitive API operations.
- Automatic Alembic migrations at backend container startup.
- Docker Compose for the complete application.
- Nginx for the built React application.
- HTTP request logging middleware.
- Structured FastAPI exception handlers.

## Tech Stack

### Backend

- Python 3.12 in the Docker image
- FastAPI 0.136
- SQLAlchemy 2.0 with async `asyncpg`
- PostgreSQL 15
- Pydantic 2 and Pydantic Settings
- python-jose for JWT
- Passlib + Argon2 for passwords
- Redis 8 async client
- Alembic
- Uvicorn
- WebSockets

### Frontend

- React 19
- TypeScript 6
- React Router 6
- Axios
- Vite 8
- Node.js 20
- Nginx for the production build

### DevOps

- Docker
- Docker Compose
- PostgreSQL 15 Alpine
- Redis 7 Alpine

## Architecture

```text
React / TypeScript / Vite
        | HTTP REST
        | WebSocket
        v
FastAPI
  |- API endpoints
  |- services
  |- repositories
  |- auth / JWT
  |- WebSocket manager
  |- Redis publisher/subscriber
        |
        +-----------------> Redis Pub/Sub and cache
        |
        v
   PostgreSQL
```

The backend is divided into layers:

1. **Endpoints** accept HTTP/WebSocket requests and validate parameters.
2. **Schemas** define Pydantic input and response models.
3. **Services** implement chat, message, participant, file, and profile business logic.
4. **Repositories** encapsulate async SQLAlchemy database operations.
5. **Unit of Work** provides repositories within one async session and manages the transaction.
6. **Redis/WebSocket** distribute real-time events and maintain online presence.

REST requests persist data in PostgreSQL. Message events are published to Redis, while a subscriber forwards them to connected WebSocket clients.
Services receive a Unit of Work factory and create a separate unit for each operation. A successful context commits the transaction; an exception triggers rollback. The session closes in either case.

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
│   ├── requirements.txt
│   ├── Dockerfile
│   └── alembic.ini
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/chat/
│   │   └── pages/
│   ├── public/
│   ├── package.json
│   └── nginx.conf
├── uploads/
│   ├── images/
│   ├── videos/
│   └── voices/
├── docker-compose.yml
├── README.md
└── README.en.md
```

## Quick Start with Docker

### Requirements

- Docker 20.10+
- Docker Compose 2.0+

### Start

```bash
git clone <repository-url>
cd Messenger_Service

# Create a .env file using the example below
docker compose up --build
```

Service URLs:

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |

The backend container runs `alembic upgrade head` before starting Uvicorn.

## Configuration

Docker Compose reads `.env`. Minimal example:

```env
DB_HOST=db
DB_PORT=5432
DB_USER=postgres
DB_PASS=postgres
DB_NAME=chat_sevice

REDIS_URL=redis://redis:6379/0

SECRET_KEY=replace-this-with-a-long-random-secret
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7

APP_NAME=Chat_service
DEBUG=True
```

Compose has default values, so `.env` is optional for a local prototype. In production, replace the database password and `SECRET_KEY`, restrict CORS, and protect administrative credentials.

The frontend build can receive an external API URL through `VITE_API_URL`. The default is `http://localhost:8000`.

```bash
VITE_API_URL=http://localhost:8000 docker compose up --build
```

## Local Development

### Backend

The backend uses `DB_HOST`. For a local run outside Docker, set `DB_HOST=localhost`.

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

set DB_HOST=localhost
set DB_PORT=5432
set DB_USER=postgres
set DB_PASS=postgres
set DB_NAME=chat_sevice
set REDIS_URL=redis://localhost:6379/0
set SECRET_KEY=local-development-secret

alembic upgrade head
uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The Vite development server normally uses port 5173. Production build commands:

```bash
npm run lint
npm run build
npm run preview
```

## Main API Routes

All protected routes require:
`Authorization: Bearer <access_token>`.

### Authentication

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/api/user/register` | Register |
| `POST` | `/api/user/login` | Login |
| `POST` | `/api/user/refresh` | Refresh token; JSON body: `{"token": "<refresh_token>"}` |

Registration uses JSON:

```json
{
  "username": "alice",
  "phone_number": "+1234567890",
  "password": "secure-password",
  "confirm_password": "secure-password",
  "role": "user"
}
```

Login accepts form fields `username` and `password`.

### Users

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/user/profile` | Current-user profile |
| `PUT` | `/api/user/update/profile` | Update profile and avatar |
| `GET` | `/api/user` | Find a user by phone number |
| `GET` | `/api/user/{user_id}/profile` | User profile |
| `GET` | `/api/user/avatar` | Current-user avatar |
| `GET` | `/api/user/{user_id}/avatar` | Another user's avatar |

Profile updates accept `multipart/form-data`:
`username`, `phone_number`, `description`, `avatar_upload_file`.

### Chats

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/api/chat/private_chat/create?phone_number=...` | Create private chat |
| `POST` | `/api/chat/group_chat/create` | Create group |
| `GET` | `/api/chat/all` | Chat list |
| `GET` | `/api/chat/search?chat_title=...` | Search groups by title and private chats by the other participant's username |
| `GET` | `/api/chat/{chat_id}` | Chat details |
| `PATCH` | `/api/chat/{chat_id}/chat_update` | Edit chat |
| `DELETE` | `/api/chat/{chat_id}/delete` | Delete chat |
| `GET` | `/api/user/{user_id}/chat/all` | Common chats with a user |
| `PUT` | `/api/chat/{chat_id}/read` | Mark chat as read |
| `GET` | `/api/chat/{chat_id}/unread_messages` | Unread count |
| `GET` | `/api/chat/{chat_id}/avatar` | Chat avatar |

Chat creation and editing accept `multipart/form-data`:
`title`, `description`, `owner_id`, `file`.

### Participants

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/api/chat/{chat_id}/add_participant?phone_number=...` | Add participant |
| `GET` | `/api/chat/{chat_id}/participants` | Participant list |
| `DELETE` | `/api/chat/{chat_id}/participant/{participant_id}/remove_participant` | Remove participant |
| `DELETE` | `/api/chat/{chat_id}/leave` | Leave chat |

### Messages and attachments

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/api/chat/{chat_id}/message/send` | Send text or file |
| `GET` | `/api/chat/{chat_id}/messages` | Get messages |
| `GET` | `/api/message/{message_id}` | Get a message |
| `PUT` | `/api/chat/{chat_id}/message/{message_id}/update` | Edit message |
| `DELETE` | `/api/chat/{chat_id}/message/{message_id}/delete` | Delete message |
| `GET` | `/api/chat/{chat_id}/message/search_message?messageText=...` | Search |
| `POST` | `/api/chat/message/{message_id}/forward_message` | Forward to chats |
| `GET` | `/api/chat/{chat_id}/attachment/{attachment_id}` | Download attachment |

Sending accepts `multipart/form-data`:

```text
message=<text>
file=<image, video, audio, or regular file>
```

Forwarding accepts a JSON array of chat UUIDs:

```json
{
  "chat_ids": ["550e8400-e29b-41d4-a716-446655440000"]
}
```

### Administration

| Method | Route | Purpose |
|---|---|---|
| `DELETE` | `/api/admin/chat/{chat_id}` | Delete any chat as an `ADMIN` |

The complete live route list is available in Swagger UI at `/docs`.

## Redis and Caching

Redis has two related responsibilities in the application:

1. **Caching read results.** Service classes store JSON representations of users, chats, participants, and messages with a 300-second TTL.
2. **Pub/Sub transport for real-time events.** After a message is created, the backend publishes an event to a channel named `chat:<chat_id>`. A background subscriber forwards the event to connected WebSocket clients.

`RedisService` uses an asynchronous redis-py connection pool and initializes the connection lazily on the first Redis operation. In Docker, Redis listens on `redis://redis:6379/0` and starts with AOF persistence.

### Cached data

| Key | Purpose | TTL |
|---|---|---:|
| `chat:<chat_id>:messages` | Chat message list | 300 seconds |
| `message:<message_id>` | Message by ID | 300 seconds |
| `chat:<chat_id>:user:<user_id>` | Chat data specific to a user | 300 seconds |
| `chats:<user_id>` | User chat list | 300 seconds |
| `participants:<chat_id>` | Chat participant list | 300 seconds |
| `user:<user_id>` | User profile | 300 seconds |
| `common_chats:<current_user_id>` | Chats common with another user | 300 seconds |

Read operations use a cache-aside pattern:

```text
1. The service builds a key from the entity type and ID.
2. Redis is queried with GET.
3. On a hit, JSON is validated through a Pydantic schema and returned.
4. On a miss, PostgreSQL is queried.
5. The result is serialized to JSON and stored in Redis for 300 seconds.
```

Mutating operations invalidate affected cache keys. Sending, editing, deleting, or forwarding a message removes the chat-message cache. Profile updates remove the user-profile cache. Participant changes remove participant and affected chat-list caches. Chat updates remove chat and affected user-chat caches.

Redis is not the system of record. PostgreSQL stores all entities and is queried after cache misses. A Redis restart removes cached values but cannot lose persistent application data.

## Rate Limiting

`RateLimiter` stores request counters in Redis and uses fixed time windows. Each key includes the limiter category, request path, client IP address, and window number. Limits are therefore tracked separately for each path and IP address.

| Category | Limit | Protected operations |
|---|---:|---|
| Authentication | 5 requests per minute | Registration, login, and token refresh |
| Chats | 30 requests per minute | Create, search, update, and delete chats |
| Participants | 10 requests per minute | Add, remove, and leave chat |
| Messages | 40 requests per minute | Send, edit, delete, search, and forward messages |
| User profile | 10 requests per minute | Update profile |

Exceeding a limit returns `429 Too Many Requests` with a `Retry-After` header containing the seconds until another request can be made. Limits are configured when the application is created in `src/main.py`.

## Unit of Work

`get_uow_factory` provides services with a callable factory that creates a new `UnitOfWork` for each operation. The unit creates an async session and repositories for users, chats, participants, messages, and attachments.

The context manager commits on successful completion and rolls back when an exception occurs. It closes the session after the transaction. This keeps transaction boundaries in the service layer and avoids sharing an already-created session across operations.

### Pub/Sub event format

The channel is specific to a chat:

```text
chat:<chat_id>
```

Events are JSON-encoded before publication:

```json
{
  "type": "message_created",
  "chat_id": "550e8400-e29b-41d4-a716-446655440000",
  "data": {
    "id": "6c2bb0d2-2be9-4b78-a835-e61e2b6ff8fd",
    "chat_id": "550e8400-e29b-41d4-a716-446655440000",
    "sender_id": "29b82698-f5ee-475a-bdec-8d7a3795f3cb",
    "text": "Hello!",
    "sent_at": "2026-12-01T18:47:06Z"
  }
}
```

The subscriber forwards `message_created`, `message_updated`, `message_deleted`, `chat.read`, `participant.add`, `participant.remove`, and `participant.leave` events. The `typing` event is not currently forwarded.

## WebSocket and Real-time Events

### Connection

Connect with the access token as a query parameter:

```javascript
const token = localStorage.getItem("access_token");
const socket = new WebSocket(
  `${location.protocol === "https:" ? "wss:" : "ws:"}//localhost:8000/api/ws?token=${token}`
);

socket.onmessage = (event) => {
  const payload = JSON.parse(event.data);
  console.log(payload);
};
```

`WebSocketService` validates the token and calls `ConnectionManager.connect()`. FastAPI then registers the socket in an in-memory set grouped by user:

```text
user_id -> set[WebSocket]
```

A user may have several active tabs or devices. A user is considered offline only after the final active WebSocket has disconnected.

### Incoming client events

| Event | Purpose | Backend action |
|---|---|---|
| `send_message` | Send a message | Validate the chat and participant, persist in PostgreSQL, publish to Redis |
| `ping` | Check the connection | Return `pong` |

Unknown or incomplete events return a JSON payload with type `error`.

Example incoming message payload:

```json
{
  "type": "send_message",
  "chat_id": "550e8400-e29b-41d4-a716-446655440000",
  "payload": {
    "text": "Hello!"
  }
}
```

Sending a text message through REST or WebSocket uses the same `MessageService` workflow. The current WebSocket implementation cannot send multipart file attachments.

### Outgoing server events

| Event | Purpose |
|---|---|
| `message_created` | Deliver a new message to chat participants |
| `message_updated` | Deliver an edited message to chat participants |
| `message_deleted` | Notify chat participants that a message was deleted |
| `chat.read` | Update the read status in a chat |
| `participant.add` | Notify about a participant joining |
| `participant.remove` | Notify chat participants and the removed user |
| `participant.leave` | Notify about a participant leaving |
| `user.online` | A user connected its first active socket |
| `user.offline` | A user disconnected its final active socket |
| `pong` | Response to an incoming `ping` |
| `error` | Invalid event type or parameters |

On the first connection for a user, the server publishes a related-user online event. On the final disconnection, it updates `last_seen_at`, removes affected participant caches, and sends an offline event to related users. Participant changes are broadcast to chat members; a removed user also receives a `participant.removed` notification.

### Complete new-message flow

```text
REST or WebSocket
       |
       v
FastAPI Endpoint / WebSocketService
       |
       v
MessageService
       |
       +--> validate chat existence
       +--> validate chat membership
       +--> save an attachment if present
       |
       v
PostgreSQL
       |
       v
Redis Pub/Sub publish: chat:<chat_id>
       |
       v
ChatSubscriber in the backend application
       |
       v
Read chat participants from PostgreSQL
       |
       v
ConnectionManager.send_to_user(...)
       |
       v
Participants' active WebSocket sockets
```

The frontend filters events by `chat_id` and prevents duplicate message IDs from being added twice. The subscriber reads every chat participant from PostgreSQL and sends the event to each active socket for that user.

### Scaling and limitations

- `ConnectionManager` stores active sockets in the memory of each backend process.
- Redis Pub/Sub provides realtime fan-out but does not persist unread messages for offline clients.
- Multiple backend instances require shared Redis and an appropriate Pub/Sub topology. The current Compose configuration runs one backend container.
- When a WebSocket disconnects, the client must reconnect and reload the latest state through REST.
- Broken sockets are removed from `ConnectionManager` after a delivery error.

## Data Model

Primary PostgreSQL entities:

- `users` — profile, password, role, avatar, and last-seen timestamp.
- `chats` — private or group chat, owner, title, description, and avatar.
- `chat_participants` — user/chat association, joined date, and `last_read_at`.
- `messages` — text, message type, sender, chat, forwarding data, and sent/edited timestamps.
- `message_attachments` — file name, MIME type, size, duration, and unique file key.

Every entity uses UUID as a primary key. Messages and attachments are deleted cascade-style with their parent entities.

## Testing and Troubleshooting

Check container status:

```bash
docker compose ps
docker compose logs -f backend
docker compose logs -f frontend
docker compose logs -f db
docker compose logs -f redis
```

Check backend health:

```bash
curl http://localhost:8000/_info
```

Run backend unit tests from the `backend` directory:

```bash
python -m pytest -v
```

GitHub Actions runs the test suite on pushes and pull requests to `main`.

Common checks:

- For database errors, verify that the `db` container is healthy and `.env` values match.
- For WebSocket issues, verify the access token in the query parameter and Redis availability.
- For file-upload issues, verify the `backend` mount and the `uploads`/`avatars` directories.
- For 401 errors, verify the access-token lifetime and `Authorization` header.
- To apply migrations manually:

  ```bash
  docker compose exec backend alembic upgrade head
  ```

Stop containers and remove application data:

```bash
docker compose down
docker compose down -v
```
