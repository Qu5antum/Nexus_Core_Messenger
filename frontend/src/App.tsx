import './App.css'
import { BrowserRouter, Routes, Route, Outlet, Navigate, Link, NavLink } from 'react-router-dom'
import { AuthProvider, useAuth } from './AuthContext'
import Login from './pages/Login'
import Register from './pages/Register'
import Chat from './pages/Chat'
import ChatDetails from './pages/ChatDetails'
import ChatsList from './pages/ChatsList'
import RequireAuth from './components/RequireAuth'
import UserProfile from './pages/UserProfile'
import { GuestOnly } from './components/GuestOnly'
import { Main } from './pages/Main'
import Contacts from './pages/Contacts'

/* 1. Компонент двухколоночного каркаса (Sidebar + Контент чата) */
function MainLayout() {
  const { logout, username } = useAuth()

  return (
    <div className="app-container">
      {/* Левая колонка: Сайбар с профилем и списком чатов */}
      <aside className="sidebar">
        <header className="sidebar-header">
          <Link to="/profile" className="user-profile profile-user-link" aria-label="Мой профиль" title="Мой профиль">
            <div className="user-avatar">
              {username ? username[0].toUpperCase() : 'G'}
            </div>
            <div className="user-info">
              <span className="user-name">{username || 'Гость'}</span>
            </div>
          </Link>
          <div id="sidebar-menu-slot" className="sidebar-menu-slot" />
        </header>

        <NavLink
          to="/contacts"
          className={({ isActive }) => `sidebar-contacts-link${isActive ? ' active' : ''}`}
        >
          <span className="sidebar-contacts-icon" aria-hidden="true">☎</span>
          <span>Контакты</span>
        </NavLink>

        {/* Компонент с поиском, созданием и списком чатов */}
        <ChatsList onLogout={logout} />
      </aside>

      {/* Правая колонка: Окно выбранного чата или Заглушка */}
      <main className="main-chat-area">
        <Outlet />
      </main>
    </div>
  )
}

/* 2. Компонент-заглушка, когда чат не выбран */
function EmptyChatWelcome() {
  return (
    <div className="empty-chat-welcome">
      <div className="welcome-icon">💬</div>
      <h2>Веб-версия Мессенджера</h2>
      <p>
        Отправляйте и получайте сообщения без необходимости держать телефон включенным.
        Выберите диалог слева, чтобы начать общение.
      </p>
    </div>
  )
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <div className="app">
          <Routes>
            <Route
              path="/"
              element={
                <RequireAuth>
                  <MainLayout />
                </RequireAuth>
              }
            >
              <Route index element={<EmptyChatWelcome />} />
              <Route path="chat/:chatId" element={<Chat />} />
              <Route path="chat/:chatId/details" element={<ChatDetails />} />
              <Route path="contacts" element={<Contacts />} />
            </Route>

            <Route
              path="/main"
              element={
                <GuestOnly>
                  <Main />
                </GuestOnly>
              }
            />
            <Route
              path="/login"
              element={
                <GuestOnly>
                  <Login />
                </GuestOnly>
              }
            />
            <Route
              path="/register"
              element={
                <GuestOnly>
                  <Register />
                </GuestOnly>
              }
            />

            <Route
              path="/profile"
              element={
                <RequireAuth>
                  <UserProfile />
                </RequireAuth>
              }
            />
            <Route
              path="/profile/:userId"
              element={
                <RequireAuth>
                  <UserProfile />
                </RequireAuth>
              }
            />

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </div>
      </AuthProvider>
    </BrowserRouter>
  )
}

export default App
