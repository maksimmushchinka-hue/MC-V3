# Вход через Google: настройка (один раз)

Приложение открывает браузер, пользователь выбирает аккаунт Google, и возвращается в MC studio.
Для этого нужны **Client ID** и **Client secret** от Google (бесплатно, 5 минут).

1. Откройте https://console.cloud.google.com/ → создайте проект (любое имя).
2. **APIs & Services → OAuth consent screen**: тип *External*, название `MC studio`, ваш e-mail.
   Пока приложение в режиме *Testing*, добавьте в **Test users** e-mail'ы, которые будут входить
   (либо нажмите *Publish app* — тогда войти сможет любой аккаунт Google).
3. **APIs & Services → Credentials → Create credentials → OAuth client ID**,
   тип приложения — **Desktop app**. Скопируйте Client ID и Client secret.

## Куда вставить ключи — на выбор

* **В самом приложении.** Нажмите «Войти через Google» — если ключей нет, откроется окно настройки.
  Ключи сохраняются в `%APPDATA%\MCStudio\google.json`.
* **В сборку на GitHub (чтобы у всех работало сразу).** Репозиторий → *Settings → Secrets and variables →
  Actions → New repository secret*: создайте `GOOGLE_CLIENT_ID` и `GOOGLE_CLIENT_SECRET`.
  Workflow сам вошьёт их в `.exe`. Не добавляйте ключи в код и не коммитьте `google_config.json`.
* **Переменные окружения** `MC_GOOGLE_CLIENT_ID` и `MC_GOOGLE_CLIENT_SECRET` (удобно для разработки).

> Для приложений «Desktop app» Google не считает client secret настоящим секретом — его можно вшивать в
> программу. Данные пользователей он не открывает: вход защищён PKCE и подтверждением в браузере.
