# Messenger Service

Messenger Service — полнофункциональный веб-мессенджер для личных и групповых разговоров. Проект состоит из React-интерфейса и асинхронного FastAPI-сервиса с PostgreSQL, Redis и WebSocket-связью.

> Интерфейс приложения сейчас локализован на русский язык.

## Содержание

- [Возможности](#возможности)
- [Технологический стек](#технологический-стек)
- [Архитектура](#архитектура)
- [Структура проекта](#структура-проекта)
- [Быстрый запуск в Docker](#быстрый-запуск-в-docker)
- [Конфигурация](#конфигурация)
- [Локальная разработка](#локальная-разработка)
- [Основные API-маршруты](#основные-api-маршруты)
- [WebSocket-события](#websocket-события)
- [Redis и ограничения запросов](#redis-и-ограничения-запросов)
- [Тестирование](#тестирование)

## Возможности

### Аккаунт и профиль

- Регистрация с именем пользователя, телефоном, паролем и подтверждением пароля.
- Вход по имени пользователя и паролю через OAuth2-совместимую форму.
- JWT access-токен и refresh-токен с автоматическим обновлением сессии во фронтенде.
- Роли `USER` и `ADMIN`.
- Редактирование имени пользователя, телефона, email и описания.
- Загрузка и просмотр аватара.
- Просмотр чужого профиля и общих групповых чатов.
- Отображение статуса пользователя в сети и времени `last_seen_at`.

### Контакты

- Добавление пользователя по номеру телефона.
- Персональный псевдоним для контакта.
- Поиск по имени, телефону или псевдониму.
- Изменение и удаление контакта.
- Быстрое создание личного чата из карточки контакта.
- Просмотр аватара контакта.

### Чаты

- Личные чаты на основе контактов.
- Групповые чаты с названием, описанием и аватаром.
- Поиск чатов по названию или имени собеседника.
- Редактирование названия, описания, аватара и владельца группового чата.
- Добавление участников из адресной книги.
- Поиск и удаление участников только владельцем или имеющим разрешение участником.
- Выход из группового чата.
- Отметка активного чата как прочитанного.
- Счетчик непрочитанных сообщений для каждого чата.
- Административное удаление чата отдельным endpoint.

### Сообщения и вложения

- Отправка текстовых сообщений.
- Изображения, видео, обычные файлы и браузерные голосовые записи.
- Предпросмотр выбранного файла до отправки.
- Редактирование собственных сообщений с отметкой времени.
- Удаление собственных сообщений.
- Ответы на конкретное сообщение с переходом к исходному элементу.
- Пересылка одного сообщения в несколько выбранных чатов.
- Метка пересланного сообщения.
- Вложения загружаются отдельным endpoint и отображаются в зависимости от MIME-типа:
  - изображения;
  - видео;
  - аудио;
  - файлы со ссылкой для скачивания.
- Для вложений с не-ASCII именами в `Content-Disposition` используется RFC 5987 (`filename*`) с ASCII-резервным именем.
- Пагинация истории сообщений по времени и идентификатору.
- Поиск сообщений внутри выбранного чата.
- Автопрокрутка к новым сообщениям и загрузка более старой истории при прокрутке вверх.

### Интерфейс в реальном времени

- Двухколоночный интерфейс: список чатов и окно переписки.
- Страницы входа, регистрации, профиля и общей адресной книги.
- Обновление сообщений, списка чатов, участников, статусов чата и read-status через WebSocket.
- Online/offline-события и форматирование времени последнего выхода пользователя.
- Индикатор набора текста с TTL-состоянием в Redis и публикацией событий через Pub/Sub.
- Автоматическое переподключение WebSocket и повторная отметка активного чата как прочитанного после восстановления соединения.
- Нормализация UUID при сравнении статуса прочтения и сохранение обновлённого `last_read_at`.
- Адаптивный интерфейс для настольных и мобильных размеров экрана.

## Технологический стек

| Слой | Технологии |
|---|---|
| Frontend | React 19, TypeScript 6, React Router, Axios, Vite 8 |
| Backend | Python 3.12, FastAPI 0.136, Pydantic 2 |
| База данных | PostgreSQL 15, SQLAlchemy 2.0, asyncpg, Alembic |
| Безопасность | JWT (python-jose), Passlib + Argon2 |
| Realtime | WebSocket, Redis Pub/Sub |
| Кеш и лимиты | Redis 7/async Redis client |
| Production frontend | Node 20 build stage, Nginx |
| Контейнеры | Docker и Docker Compose |

## Архитектура

```text
React + TypeScript
       | HTTP REST
       | WebSocket
       v
FastAPI
├── API endpoints
├── Pydantic schemas
├── service-слой
├── repository-слой
├── Unit of Work
├── JWT-аутентификация
├── Redis publisher/subscriber
└── WebSocket connection manager
       |
       +--> Redis Pub/Sub, TTL-кеш и rate limiting
       |
       v
   PostgreSQL
```

Backend использует слоистую структуру:

1. **Endpoints** принимают HTTP и WebSocket-запросы.
2. **Schemas** определяют входные и выходные Pydantic-модели.
3. **Services** реализуют правила для пользователей, контактов, чатов, участников и сообщений.
4. **Repositories** выполняют асинхронные SQLAlchemy-запросы.
5. **Unit of Work** объединяет репозитории и контролирует commit/rollback одной операции.
6. **Redis subscriber** принимает события из Pub/Sub и доставляет их через WebSocket.

REST-запросы сохраняют данные в PostgreSQL. Изменения сообщений, статусов и состава участников публикуются в Redis; подписчик ретранслирует события подключенным пользователям.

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

## Быстрый запуск в Docker

### Требования

- Docker 20.10 или новее;
- Docker Compose v2.

### Запуск

```bash
git clone <repository-url>
cd Messenger_Service

cp backend/.env.example backend/.env
docker compose up --build
```

При первом запуске backend-контейнер выполнит `alembic upgrade head`, затем запустит Uvicorn.

| Сервис | Адрес |
|---|---|
| Веб-интерфейс | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |

Остановка и удаление контейнеров:

```bash
docker compose down
```

Чтобы удалить и базы данных с Redis вместе с томами:

```bash
docker compose down -v
```

## Конфигурация

Основной шаблон находится в `backend/.env.example`:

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

Для Docker Compose переменные подключения могут переопределяться в секции `environment` compose-файла. В частности, используйте внутренние имена сервисов `db` и `redis`, а не `localhost`, для сетевого взаимодействия контейнеров.

Секретные значения и пароль PostgreSQL необходимо заменить перед развертыванием.

Frontend принимает переменную сборки `VITE_API_URL`:

```bash
VITE_API_URL=http://localhost:8000 npm run build
```

Если переменная не задана, клиент использует `http://localhost:8000`.

## Локальная разработка

### Backend

Из корня проекта:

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

Установка и запуск:

```bash
pip install -r requirements.txt
cp .env.example .env

alembic upgrade head
uvicorn src.main:app --reload --host 127.0.0.1 --port 8000
```

Для локального запуска установите `DB_HOST=localhost` и `REDIS_URL=redis://localhost:6379/0`, если PostgreSQL и Redis запущены на хосте.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Vite development-сервер обычно доступен по адресу http://localhost:5173.

Другие команды:

```bash
npm run build
npm run lint
npm run preview
```

## Основные API-маршруты

Базовый префикс: `/api`.

### Аутентификация

| Метод | Маршрут | Назначение |
|---|---|---|
| `POST` | `/api/user/register` | Регистрация |
| `POST` | `/api/user/login` | Вход через OAuth2 form |
| `POST` | `/api/user/refresh` | Обновление access-токена |

### Пользователи

| Метод | Маршрут | Назначение |
|---|---|---|
| `GET` | `/api/user/profile` | Профиль текущего пользователя |
| `PATCH` | `/api/user/update/profile` | Обновление профиля и аватара |
| `GET` | `/api/user/avatar` | Аватар текущего пользователя |
| `GET` | `/api/user/{user_id}/profile` | Профиль другого пользователя |
| `GET` | `/api/user/{user_id}/avatar` | Аватар другого пользователя |

### Контакты

| Метод | Маршрут | Назначение |
|---|---|---|
| `POST` | `/api/user/contact` | Добавить контакт |
| `GET` | `/api/user/contact/all` | Список контактов |
| `PATCH` | `/api/user/contact/{contact_id}` | Изменить псевдоним |
| `DELETE` | `/api/user/contact/{contact_id}` | Удалить контакт |
| `GET` | `/api/user/contact/search?contact=...` | Поиск контактов |

### Чаты и участники

| Метод | Маршрут | Назначение |
|---|---|---|
| `POST` | `/api/chat/private_chat/contact/{contact_id}` | Создать личный чат |
| `POST` | `/api/chat/group_chat` | Создать группу |
| `GET` | `/api/chat/all` | Список чатов |
| `GET` | `/api/chat/{chat_id}` | Данные чата |
| `GET` | `/api/chat/search?chat_title=...` | Поиск чатов |
| `PATCH` | `/api/chat/{chat_id}` | Изменить чат |
| `GET` | `/api/chat/{chat_id}/avatar` | Аватар чата |
| `PUT` | `/api/chat/{chat_id}/read` | Отметить чат прочитанным |
| `GET` | `/api/chat/{chat_id}/unread_messages` | Количество непрочитанных |
| `GET` | `/api/user/{user_id}/chat/all` | Общие чаты с пользователем |
| `POST` | `/api/chat/{chat_id}/contact/{contact_id}` | Добавить участника |
| `GET` | `/api/chat/{chat_id}/participants` | Состав чата |
| `GET` | `/api/chat/{chat_id}/participant/search?query=...` | Поиск участников |
| `DELETE` | `/api/chat/{chat_id}/participant/{participant_id}` | Удалить участника |
| `DELETE` | `/api/chat/{chat_id}/leave` | Выйти из чата |
| `DELETE` | `/api/admin/chat/{chat_id}` | Административное удаление чата |

### Сообщения

| Метод | Маршрут | Назначение |
|---|---|---|
| `POST` | `/api/chat/{chat_id}` | Отправить сообщение |
| `GET` | `/api/chat/{chat_id}/messages` | История с пагинацией |
| `GET` | `/api/message/{message_id}` | Получить сообщение |
| `PUT` | `/api/chat/{chat_id}/message/{message_id}` | Редактировать сообщение |
| `DELETE` | `/api/chat/{chat_id}/message/{message_id}` | Удалить сообщение |
| `GET` | `/api/chat/{chat_id}/message/search_message?message_text=...` | Поиск в чате |
| `POST` | `/api/chat/{chat_id}/message/{message_id}/reply` | Ответить с текстом или файлом |
| `POST` | `/api/chat/message/{message_id}/forward_message` | Переслать в несколько чатов |
| `GET` | `/api/chat/{chat_id}/attachment/{attachment_id}` | Скачать или открыть вложение |

Полный интерактивный список доступен в Swagger UI: http://localhost:8000/docs.

## WebSocket-события

Подключение:

```text
ws://localhost:8000/api/ws?token=<access_token>
```

Основные входящие и исходящие события:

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

Redis-подписчик слушает каналы чатов вида `chat:<chat_id>` и пересылает события пользователям через единый WebSocket-соединение. Пользовательские presence-события публикуются при подключении и отключении WebSocket-клиента.

## Redis и ограничения запросов

Redis используется для:

- Pub/Sub-событий чатов;
- TTL-состояний индикатора набора текста с автоматическим обновлением времени жизни;
- TTL-кеширования данных;
- счётчиков и вспомогательных состояний;
- ограничения частоты запросов.

Текущие лимиты в приложении:

| Группа | Лимит | Окно |
|---|---:|---:|
| Auth | 5 запросов | 60 секунд |
| Chat | 30 запросов | 60 секунд |
| Participants | 10 запросов | 60 секунд |
| Messages | 40 запросов | 60 секунд |
| Users | 10 запросов | 60 секунд |
| Contacts | 20 запросов | 60 секунд |

### Unit of Work

Операции сервисного слоя получают фабрику Unit of Work, открывают асинхронную сессию и используют набор репозиториев:

- успешное завершение операции вызывает `commit`;
- исключение вызывает `rollback`;
- сессия закрывается в любом исходе.

Это удерживает SQLAlchemy-транзакции на границах бизнес-операций и уменьшает утечку сессий.

## Тестирование

Backend-тесты находятся в `backend/tests`:

```bash
cd backend
pytest
```

Конфигурация pytest включена в `backend/pyproject.toml`: поиск тестов выполняется в `tests`, включены асинхронные тесты и автоматическая поддержка asyncio.

Проверка frontend:

```bash
cd frontend
npm run lint
npm run build
```
