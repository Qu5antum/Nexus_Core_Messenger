# Messenger Service

Полнофункциональный мессенджер на **FastAPI + React**, поддерживающий приватные и групповые чаты, обмен текстовыми и медиа-сообщениями, пересылку, поиск, статус прочтения и WebSocket-события в реальном времени.

> Интерфейс приложения на русском языке.

## Содержание

- [Возможности](#возможности)
- [Технологический стек](#технологический-стек)
- [Архитектура](#архитектура)
- [Структура проекта](#структура-проекта)
- [Быстрый запуск в Docker](#быстрый-запуск-в-docker)
- [Конфигурация](#конфигурация)
- [Локальная разработка](#локальная-разработка)
- [Основные API-маршруты](#основные-api-маршруты)
- [Redis и кеширование](#redis-и-кеширование)
- [Ограничение частоты запросов](#ограничение-частоты-запросов)
- [Unit of Work](#unit-of-work)
- [WebSocket и realtime-события](#websocket-и-realtime-события)
- [Модель данных](#модель-данных)
- [Проверка и отладка](#проверка-и-отладка)

## Возможности

### Аккаунт и пользователи

- Регистрация и вход по имени пользователя и паролю.
- Вход выполняется через OAuth2-compatible form body.
- JWT access-токен и refresh-токен.
- Роли `USER` и `ADMIN`.
- Просмотр и редактирование профиля: имя пользователя, описание и номер телефона.
- Загрузка аватара пользователя и получение аватара по идентификатору.
- Отслеживание `last_seen_at` и online/offline-события через WebSocket.
- Поиск пользователя по номеру телефона.
- Просмотр общих групп с другим пользователем.

### Чаты

- Приватные чаты по номеру телефона собеседника.
- Групповые чаты с названием, описанием и аватаром.
- Редактирование параметров чата и передача права владельца.
- Добавление и удаление участников по номеру телефона/UUID.
- Просмотр состава участников.
- Выход участника из чата.
- Удаление чата обычным пользователем с проверкой прав либо администратором через отдельный маршрут.
- Список чатов с количеством непрочитанных сообщений.
- Отдельная отметка чата как прочитанного.
- Поиск по названию групп и имени собеседника в приватных чатах.

### Сообщения

- Текстовые сообщения.
- Изображения, видео, обычные файлы и голосовые записи браузера.
- Редактирование собственных сообщений.
- Удаление собственных сообщений.
- Поиск по тексту в пределах выбранного чата.
- Пересылка одного сообщения сразу в несколько чатов.
- Метка пересланного сообщения и время последнего редактирования.
- Статусы отправки и прочтения в интерфейсе.
- Связанные вложения загружаются через отдельный attachment endpoint.

### Интерфейс

- Адаптивная двухколоночная структура: список чатов и окно переписки.
- Страница входа, регистрации и профиля.
- Поиск чата в сайдбаре.
- Создание приватного или группового чата.
- Редактирование и удаление чата из интерфейса.
- Предпросмотр выбранного файла.
- Запись голоса через `MediaRecorder` с таймером длительности.
- Отображение изображений, видео, аудио и ссылок для скачивания файлов.
- Автоматическая прокрутка к последнему сообщению.

### Инфраструктура

- PostgreSQL 15 для постоянных данных.
- Redis 7 с Pub/Sub, TTL-кешем и счётчиками.
- Rate limiter на Redis для ограничения частоты чувствительных API-запросов.
- Alembic-миграции запускаются автоматически при старте backend-контейнера.
- Docker Compose для запуска всего приложения.
- Nginx для отдачи собранного React-приложения.
- HTTP middleware для логирования запросов.
- Структурированные обработчики ошибок FastAPI.

## Технологический стек

### Backend

- Python 3.12 в Docker-образе
- FastAPI 0.136
- SQLAlchemy 2.0 с асинхронным `asyncpg`
- PostgreSQL 15
- Pydantic 2 и Pydantic Settings
- python-jose для JWT
- Passlib + Argon2 для паролей
- Redis 8 async-клиент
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
- Nginx для production-сборки

### DevOps

- Docker
- Docker Compose
- PostgreSQL 15 Alpine
- Redis 7 Alpine

## Архитектура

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
        +-----------------> Redis Pub/Sub и кеш
        |
        v
   PostgreSQL
```

Backend разделён на слои:

1. **Endpoints** принимают HTTP/WebSocket-запросы и валидируют параметры.
2. **Schemas** описывают входные и выходные Pydantic-модели.
3. **Services** содержат бизнес-логику: чаты, сообщения, участники, файлы и профиль.
4. **Repositories** инкапсулируют асинхронные операции SQLAlchemy.
5. **Unit of Work** предоставляет репозитории в рамках одной асинхронной сессии и управляет транзакцией.
6. **Redis/WebSocket** распространяют realtime-события и поддерживают online-состояние.

REST-запрос сохраняет данные в PostgreSQL. События сообщений публикуются в Redis; подписчик передает их подключенным WebSocket-клиентам.
Сервисы получают фабрику Unit of Work и создают отдельную единицу работы для операции. При успешном выходе из контекста выполняется commit, при исключении — rollback; сессия закрывается в обоих случаях.

## Структура проекта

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

## Быстрый запуск в Docker

### Требования

- Docker 20.10+
- Docker Compose 2.0+

### Запуск

```bash
git clone <repository-url>
cd Messenger_Service

# Создайте файл .env на основе примера ниже
docker compose up --build
```

Адреса сервисов:

| Сервис | Адрес |
|---|---|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |

При запуске backend-контейнер сначала выполнит `alembic upgrade head`, затем запустит Uvicorn.

## Конфигурация

Файл `.env` читается Docker Compose. Минимальный пример:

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

Compose задает значения по умолчанию, поэтому `.env` необязателен для локального прототипа. Для production обязательно замените пароль БД и `SECRET_KEY`, ограничьте CORS и скройте административные учетные данные.

Frontend при сборке может получать внешний API-адрес через `VITE_API_URL`. По умолчанию используется `http://localhost:8000`.

```bash
VITE_API_URL=http://localhost:8000 docker compose up --build
```

## Локальная разработка

### Backend

Backend использует переменную `DB_HOST`. Для локального запуска без Docker обычно следует установить `DB_HOST=localhost`.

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

Vite dev-сервер обычно доступен на порту 5173. Production-сборка выполняется командами:

```bash
npm run lint
npm run build
npm run preview
```

## Основные API-маршруты

Все защищенные маршруты требуют заголовок `Authorization: Bearer <access_token>`.

### Аутентификация

| Метод | Маршрут | Назначение |
|---|---|---|
| `POST` | `/api/user/register` | Регистрация |
| `POST` | `/api/user/login` | Вход |
| `POST` | `/api/user/refresh` | Обновление токена; JSON-тело `{"token": "<refresh_token>"}` |

Регистрация использует JSON:

```json
{
  "username": "alice",
  "phone_number": "+1234567890",
  "password": "secure-password",
  "confirm_password": "secure-password",
  "role": "user"
}
```

Вход принимает form fields `username` и `password`.

### Пользователи

| Метод | Маршрут | Назначение |
|---|---|---|
| `GET` | `/api/user/profile` | Профиль текущего пользователя |
| `PUT` | `/api/user/update/profile` | Обновление профиля и аватара |
| `GET` | `/api/user` | Пользователь по номеру телефона |
| `GET` | `/api/user/{user_id}/profile` | Профиль пользователя |
| `GET` | `/api/user/avatar` | Аватар текущего пользователя |
| `GET` | `/api/user/{user_id}/avatar` | Аватар другого пользователя |

Обновление профиля принимает `multipart/form-data`:
`username`, `phone_number`, `description`, `avatar_upload_file`.

### Чаты

| Метод | Маршрут | Назначение |
|---|---|---|
| `POST` | `/api/chat/private_chat/create?phone_number=...` | Создать приватный чат |
| `POST` | `/api/chat/group_chat/create` | Создать группу |
| `GET` | `/api/chat/all` | Список чатов |
| `GET` | `/api/chat/search?chat_title=...` | Поиск групп по названию и приватных чатов по имени собеседника |
| `GET` | `/api/chat/{chat_id}` | Данные чата |
| `PATCH` | `/api/chat/{chat_id}/chat_update` | Редактировать чат |
| `DELETE` | `/api/chat/{chat_id}/delete` | Удалить чат |
| `GET` | `/api/user/{user_id}/chat/all` | Общие чаты с пользователем |
| `PUT` | `/api/chat/{chat_id}/read` | Отметить чат прочитанным |
| `GET` | `/api/chat/{chat_id}/unread_messages` | Количество непрочитанных |
| `GET` | `/api/chat/{chat_id}/avatar` | Аватар чата |

Создание и редактирование чата используют `multipart/form-data`: `title`, `description`, `owner_id`, `file`.

### Участники

| Метод | Маршрут | Назначение |
|---|---|---|
| `POST` | `/api/chat/{chat_id}/add_participant?phone_number=...` | Добавить участника |
| `GET` | `/api/chat/{chat_id}/participants` | Состав чата |
| `DELETE` | `/api/chat/{chat_id}/participant/{participant_id}/remove_participant` | Удалить участника |
| `DELETE` | `/api/chat/{chat_id}/leave` | Покинуть чат |

### Сообщения и вложения

| Метод | Маршрут | Назначение |
|---|---|---|
| `POST` | `/api/chat/{chat_id}/message/send` | Отправить текст или файл |
| `GET` | `/api/chat/{chat_id}/messages` | Получить сообщения |
| `GET` | `/api/message/{message_id}` | Получить сообщение |
| `PUT` | `/api/chat/{chat_id}/message/{message_id}/update` | Редактировать |
| `DELETE` | `/api/chat/{chat_id}/message/{message_id}/delete` | Удалить |
| `GET` | `/api/chat/{chat_id}/message/search_message?messageText=...` | Поиск |
| `POST` | `/api/chat/message/{message_id}/forward_message` | Переслать в другие чаты |
| `GET` | `/api/chat/{chat_id}/attachment/{attachment_id}` | Скачать вложение |

Отправка использует `multipart/form-data`:

```text
message=<текст>
file=<изображение, видео, аудио или файл>
```

Пересылка принимает JSON с UUID чатов:

```json
{
  "chat_ids": ["550e8400-e29b-41d4-a716-446655440000"]
}
```

### Администрирование

| Метод | Маршрут | Назначение |
|---|---|---|
| `DELETE` | `/api/admin/chat/{chat_id}` | Удалить любой чат пользователем с ролью `ADMIN` |

Полный актуальный список доступен в Swagger UI: `/docs`.

## Redis и кеширование

Redis выполняет в приложении две связанные роли:

1. **Кеширование результатов чтения.** Сервисные классы сохраняют JSON-представления пользователей, чатов, участников и сообщений с TTL 300 секунд.
2. **Pub/Sub-транспорт realtime-событий.** При создании сообщения backend публикует событие в канал вида `chat:<chat_id>`, а фоновый подписчик передает его подключенным WebSocket-клиентам.

`RedisService` использует асинхронный пул redis-py и лениво устанавливает соединение при первом обращении. В Docker Redis запускается с AOF-персистентностью, а backend подключается по адресу `redis://redis:6379/0`.

### Кешируемые данные

| Ключ | Назначение | TTL |
|---|---|---:|
| `chat:<chat_id>:messages` | Список сообщений чата | 300 секунд |
| `message:<message_id>` | Сообщение по идентификатору | 300 секунд |
| `chat:<chat_id>:user:<user_id>` | Данные приватного или общего для пользователя чата | 300 секунд |
| `chats:<user_id>` | Список чатов пользователя | 300 секунд |
| `participants:<chat_id>` | Состав участников чата | 300 секунд |
| `user:<user_id>` | Профиль пользователя | 300 секунд |
| `common_chats:<current_user_id>` | Общие с пользователем чаты | 300 секунд |

Cache-aside-алгоритм используется для чтения:

```text
1. Сервис формирует ключ по типу сущности и её ID.
2. Redis проверяется методом GET.
3. При попадании JSON валидируется Pydantic-схемой и возвращается клиенту.
4. При промахе данные запрашиваются из PostgreSQL.
5. Результат сериализуется в JSON и сохраняется в Redis на 300 секунд.
```

При изменении данных кеш инвалидируется по затронутым ключам. Отправка, редактирование, удаление или пересылка сообщения удаляют кеш сообщений чата. Обновление профиля удаляет кеш профиля пользователя. Добавление, удаление или выход участника удаляют кеш участников и списки затронутых чатов. Обновление чата удаляет кеш его данных и списки пользователей.

Redis не является источником постоянной истины: PostgreSQL хранит все сущности и используется при промахе кеша. Кеш после перезапуска Redis может быть восстановлен только повторным чтением из базы.

## Ограничение частоты запросов

`RateLimiter` хранит счётчики в Redis и применяет фиксированные временные окна. Ключ учитывает категорию лимитера, путь запроса, IP-адрес клиента и номер окна. Поэтому лимиты считаются отдельно для каждого пути и IP.

| Категория | Лимит | Защищённые операции |
|---|---:|---|
| Аутентификация | 5 запросов в минуту | Регистрация, вход и обновление токена |
| Чаты | 30 запросов в минуту | Создание, поиск, редактирование и удаление чатов |
| Участники | 10 запросов в минуту | Добавление, удаление и выход из чата |
| Сообщения | 40 запросов в минуту | Отправка, редактирование, удаление, поиск и пересылка |
| Профиль пользователя | 10 запросов в минуту | Обновление профиля |

При превышении лимита API возвращает `429 Too Many Requests` и заголовок `Retry-After` с количеством секунд до следующей попытки. Лимиты задаются при создании приложения в `src/main.py`.

## Unit of Work

`get_uow_factory` передаёт сервисам вызываемую фабрику, создающую новый `UnitOfWork` для каждой операции. Единица работы создаёт асинхронную сессию и связанные репозитории: пользователей, чатов, участников, сообщений и вложений.

Контекстный менеджер фиксирует транзакцию при успешном завершении и выполняет rollback при исключении. После завершения транзакции сессия закрывается. Такой подход держит границы транзакции в сервисном слое и не передаёт уже созданный объект сессии между операциями.

### Формат Pub/Sub-события

Канал создается для конкретного чата:

```text
chat:<chat_id>
```

Событие кодируется в JSON перед публикацией:

```json
{
  "type": "message_created",
  "chat_id": "550e8400-e29b-41d4-a716-446655440000",
  "data": {
    "id": "6c2bb0d2-2be9-4b78-a835-e61e2b6ff8fd",
    "chat_id": "550e8400-e29b-41d4-a716-446655440000",
    "sender_id": "29b82698-f5ee-475a-bdec-8d7a3795f3cb",
    "text": "Привет!",
    "sent_at": "2026-12-01T18:47:06Z"
  }
}
```

Подписчик пересылает события `message_created`, `message_updated`, `message_deleted`, `chat.read`, `participant.add`, `participant.remove` и `participant.leave`. Событие `typing` пока не пересылается.

## WebSocket и realtime-события

### Подключение

Подключение выполняется с access-токеном в query-параметре:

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

`WebSocketService` проверяет токен и вызывает `ConnectionManager.connect()`. Затем FastAPI добавляет этот пользовательский сокет в набор активных соединений:

```text
user_id -> set[WebSocket]
```

Один пользователь может иметь несколько активных вкладок или устройств. Отключение считается реальным только после закрытия последнего сокета пользователя.

### Входящие события клиента

| Событие | Назначение | Действие backend |
|---|---|---|
| `send_message` | Отправка сообщения | Проверка чата и участника, сохранение в PostgreSQL, публикация в Redis |
| `ping` | Проверка соединения | Ответ `pong` |

Неизвестные или неполные события возвращают JSON с типом `error`.

Пример отправки сообщения через WebSocket:

```json
{
  "type": "send_message",
  "chat_id": "550e8400-e29b-41d4-a716-446655440000",
  "payload": {
    "text": "Привет!"
  }
}
```

Отправка текстового сообщения через REST и WebSocket приводит к одной и той же последовательности в `MessageService`. Через WebSocket в текущей реализации нельзя передать multipart-вложение.

### Исходящие события сервера

| Событие | Назначение |
|---|---|
| `message_created` | Новое сообщение участникам чата |
| `message_updated` | Изменённое сообщение участникам чата |
| `message_deleted` | Удалённое сообщение участникам чата |
| `chat.read` | Обновление статуса прочтения в чате |
| `participant.add` | Добавление участника |
| `participant.remove` | Удаление участника и уведомление удалённого пользователя |
| `participant.leave` | Выход участника из чата |
| `user.online` | Пользователь подключился к первому активному сокету |
| `user.offline` | Пользователь отключил все активные сокеты |
| `pong` | Ответ на входящий `ping` |
| `error` | Некорректный тип события или параметр |

При новом WebSocket-соединении пользователь считается online только если это первое активное соединение этого пользователя. Событие online отправляется связанным пользователям. При последнем отключении backend обновляет `last_seen_at`, очищает кеш участников затронутых чатов и уведомляет связанных пользователей об offline-статусе. События изменения состава чата рассылаются участникам, а удалённому пользователю дополнительно отправляется `participant.removed`.

### Полный поток нового сообщения

```text
REST или WebSocket
       |
       v
FastAPI Endpoint / WebSocketService
       |
       v
MessageService
       |
       +--> проверка существования чата
       +--> проверка участия пользователя
       +--> сохранение файла при наличии
       |
       v
PostgreSQL
       |
       v
Redis Pub/Sub publish: chat:<chat_id>
       |
       v
ChatSubscriber в backend-приложении
       |
       v
Получение участников чата из PostgreSQL
       |
       v
ConnectionManager.send_to_user(...)
       |
       v
Активные WebSocket-сокеты участников
```

Клиент фильтрует событие по `chat_id` и добавляет сообщение только один раз. Подписчик ищет всех участников чата в базе данных и отправляет событие каждому активному пользовательскому сокету.

### Масштабирование и ограничения

- `ConnectionManager` хранит активные сокеты в памяти каждого backend-процеса.
- Redis Pub/Sub связывает приложение и realtime-события, но Pub/Sub не сохраняет непрочитанные сообщения для офлайн-клиентов.
- Для нескольких экземпляров backend нужен один общий Redis и их единая Pub/Sub-топология. Текущая конфигурация запускает один backend-контейнер.
- При разрыве WebSocket-клиент должен переподключиться и повторно загрузить данные через REST или кешироваться на уровне интерфейса.
- Неработающие сокеты удаляются из `ConnectionManager` при ошибке отправки.

## Модель данных

Основные сущности PostgreSQL:

- `users` — профиль, пароль, роль, аватар и время последнего входа.
- `chats` — приватный или групповой чат, владелец, название, описание и аватар.
- `chat_participants` — связь пользователя с чатом, дата вступления и `last_read_at`.
- `messages` — текст, тип сообщения, отправитель, чат, пересылка и даты отправки/редактирования.
- `message_attachments` — имя файла, MIME-тип, размер, длительность и уникальный ключ файла.

Каждый объект использует UUID как первичный ключ. Сообщения и вложения удаляются каскадно вместе с родительскими сущностями.

## Проверка и отладка

Проверка статуса контейнеров:

```bash
docker compose ps
docker compose logs -f backend
docker compose logs -f frontend
docker compose logs -f db
docker compose logs -f redis
```

Проверка backend health:

```bash
curl http://localhost:8000/_info
```

Backend unit-тесты запускаются из каталога `backend`:

```bash
python -m pytest -v
```

GitHub Actions запускает тестовый suite при push и pull request в `main`.

Типичные проверки:

- При ошибке БД проверьте, что контейнер `db` healthy и переменные `.env` совпадают.
- При проблемах с WebSocket проверьте access-токен в query-параметре и доступность Redis.
- При проблемах с загрузкой файлов проверьте volume/mount каталога `backend` и папки `uploads`/`avatars`.
- При ошибке 401 проверьте срок access-токена и заголовок Authorization.
- При старте backend проверьте Alembic-миграции:

  ```bash
  docker compose exec backend alembic upgrade head
  ```

Останавливает и удаляет контейнеры и данные Compose:

```bash
docker compose down
docker compose down -v
```
