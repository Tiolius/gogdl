# GOGDL

## English

GOGDL is a Windows app for updating your GOG catalog and downloading games you own.

GOGDL requires Microsoft Edge WebView2 Runtime. Install it if it is missing.

- **Portable build.** Download `GOGDL-Windows-x64.zip` from [Releases](https://github.com/Tiolius/gogdl/releases), extract it and run `GOGDL.exe`. Python is included.
- **Run from source.** Install Python 3.11 or newer. Run `Setup-GOGDL.cmd`, then `Start-GOGDL.cmd`.

1. Open **Settings → GOG account → Sign in with browser**. GOGDL opens Chrome if available or uses your default browser and saves the token automatically after sign-in. You can also enter a token in **GOG access token** and click **Save token**.
2. Set the download folder in **Settings → Downloads**.
3. Click **Refresh catalog**, then select games in the update queue or search for a game by title or ID.

Open the globe menu in the toolbar and choose **English** or **Русский**. English is the default.

**Settings → Version → Update** installs changes from GitHub’s `main` branch and restarts GOGDL. If Python dependencies change in a source installation, run `Setup-GOGDL.cmd` again.

## Русский

GOGDL — приложение для Windows, которое обновляет каталог GOG и скачивает купленные игры.

Для работы GOGDL нужен Microsoft Edge WebView2 Runtime. Установите его, если он отсутствует.

- **Портативная сборка.** Скачайте `GOGDL-Windows-x64.zip` из [Releases](https://github.com/Tiolius/gogdl/releases), распакуйте и запустите `GOGDL.exe`. Python уже входит в сборку.
- **Запуск из исходников.** Установите Python 3.11 или новее. Запустите `Setup-GOGDL.cmd`, затем `Start-GOGDL.cmd`.

1. Откройте **Настройки → Аккаунт GOG → Войти через браузер**. GOGDL откроет Chrome, если он доступен, или браузер по умолчанию и автоматически сохранит токен после входа. Токен также можно указать вручную в поле **Токен доступа GOG** и нажать **Сохранить токен**.
2. Выберите папку загрузки в **Настройки → Загрузка**.
3. Нажмите **Обновить каталог**, затем отметьте игры в очереди обновлений или найдите игру по названию либо ID.

Нажмите на значок глобуса в верхней панели и выберите **Русский** или **English**. По умолчанию используется английский.

**Настройки → Версия → Обновить** устанавливает изменения из ветки `main` на GitHub и перезапускает GOGDL. Если при запуске из исходников изменились зависимости Python, снова запустите `Setup-GOGDL.cmd`.

## License

Includes a modified version of [gogrepoc](https://github.com/Kalanyr/gogrepoc) under [GPL-3.0-or-later](LICENSE-gogrepoc.txt).
