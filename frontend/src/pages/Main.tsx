import { Link } from 'react-router-dom'

export function Main() {
  return (
    <div className="welcome-page">
      <header className="welcome-header">
        <Link to="/main" className="welcome-brand" aria-label="Nexus Messenger — главная">
          <span className="welcome-brand-mark" aria-hidden="true">N</span>
          <span>Nexus Messenger</span>
        </Link>
        <nav className="welcome-auth-links" aria-label="Аккаунт">
          <Link to="/login" className="btn-secondary">Войти</Link>
          <Link to="/register" className="btn-primary">Регистрация</Link>
        </nav>
      </header>

      <main className="welcome-main">
        <section className="welcome-hero">
          <div className="welcome-copy">
            <div className="welcome-eyebrow"><span aria-hidden="true" /> Простое общение каждый день</div>
            <h1>Ближе друг к другу — <span>в каждом сообщении</span></h1>
            <p className="welcome-subtitle">
              Личные диалоги и общие чаты в одном удобном месте. Начните разговор — важное не потеряется.
            </p>
            <div className="welcome-cta">
              <Link to="/register" className="btn-primary">Создать аккаунт <span aria-hidden="true">→</span></Link>
              <Link to="/login" className="btn-secondary">У меня уже есть аккаунт</Link>
            </div>
            <div className="welcome-note"><span aria-hidden="true">✓</span> Быстрый старт — регистрация займёт минуту</div>
          </div>

          <div className="welcome-preview" aria-label="Предварительный вид переписки">
            <div className="preview-glow" aria-hidden="true" />
            <div className="preview-window">
              <div className="preview-topbar">
                <div className="preview-window-dots" aria-hidden="true"><i /><i /><i /></div>
                <span>Ваши сообщения</span>
                <span className="preview-menu-dots" aria-hidden="true">•••</span>
              </div>
              <div className="preview-chat-header">
                <div className="preview-avatar preview-avatar-blue">А</div>
                <div className="preview-contact"><strong>Аня</strong><span><i /> В сети</span></div>
                <span className="preview-header-icon" aria-hidden="true">⌕</span>
              </div>
              <div className="preview-messages">
                <div className="preview-day">СЕГОДНЯ</div>
                <div className="preview-bubble preview-bubble-in">Привет! Как прошёл день?<small>14:32</small></div>
                <div className="preview-bubble preview-bubble-out">Отлично, спасибо! Уже рассказываю :)<small>14:33&nbsp; ✓✓</small></div>
                <div className="preview-bubble preview-bubble-in preview-bubble-short">Здорово, я слушаю!<small>14:34</small></div>
              </div>
              <div className="preview-composer"><span aria-hidden="true">＋</span><div>Напишите сообщение...</div><span className="preview-send" aria-hidden="true">↑</span></div>
            </div>
            <div className="preview-float preview-float-top"><span className="preview-float-icon">✓</span><span><strong>Сообщение доставлено</strong><small>Всё на своих местах</small></span></div>
            <div className="preview-float preview-float-bottom"><div className="preview-avatar preview-avatar-lilac">М</div><span><strong>Мария</strong><small>Отправила фото</small></span><span className="preview-photo">▧</span></div>
          </div>
        </section>

        <section className="welcome-highlights" aria-label="Возможности Messenger">
          <article className="highlight-item">
            <span className="highlight-icon highlight-icon-blue" aria-hidden="true">↗</span>
            <div><h2>Личные диалоги</h2><p>Общайтесь один на один — быстро и без лишнего шума.</p></div>
          </article>
          <article className="highlight-item">
            <span className="highlight-icon highlight-icon-violet" aria-hidden="true">◎</span>
            <div><h2>Общие группы</h2><p>Соберите друзей, семью или команду в одном чате.</p></div>
          </article>
          <article className="highlight-item">
            <span className="highlight-icon highlight-icon-mint" aria-hidden="true">◉</span>
            <div><h2>Ваш профиль</h2><p>Добавьте фото и информацию, чтобы вас узнавали.</p></div>
          </article>
        </section>
        <footer className="welcome-footer">Общение, которое всегда рядом.</footer>
      </main>
    </div>
  )
}
