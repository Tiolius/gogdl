"use strict";
const bridge = window.chrome.webview;
const get = (id) => document.getElementById(id);
const button = (id) => get(id);
const send = (action, value) => bridge.postMessage(JSON.stringify({ action, value }));
function setIconLabel(control, name, label) {
    const icon = document.createElement("span");
    icon.classList.add("material", name + "-symbol");
    icon.setAttribute("aria-hidden", "true");
    control.replaceChildren(icon, label);
}
const search = get("search");
const matches = get("matches");
const languagePicker = get("languagePicker");
const languageButton = button("language");
const languageOptions = get("languageOptions");
const languageChoices = Array.from(languageOptions.querySelectorAll("button"));
const selected = new Set();
let selectedGame;
let games = [];
let settings;
let draft = {};
let activeTab = "Аккаунт GOG";
let lastQueue = "";
let lastLog = "";
let resumePrompt = false;
let state;
const russian = {
    "Save your settings first.": "Сначала сохраните настройки.",
    "New version available": "Доступна новая версия",
    "Catalog": "Каталог", "Games": "Игры", "GOG catalog": "Каталог GOG",
    "Add to queue": "В очередь", "Download queue": "Очередь загрузок",
    "Enter a title or game ID": "Введите название или ID игры",
    "No matches": "Совпадений нет", "Catalog is empty": "Каталог пуст",
    "Cancel": "Отмена", "Continue": "Продолжить", "OK": "ОК",
    "GOG game catalog": "Каталог игр GOG",
    "Settings": "Настройки", "Updates": "Обновления", "Refresh catalog": "Обновить каталог",
    "Refresh the catalog first": "Сначала обновите каталог", "Selected size: 0 B": "Объём выбранных: 0 Б",
    "Download selected": "Скачать выбранные", "Download one game": "Одна игра из каталога",
    "Download game": "Скачать игру", "Reading catalog…": "Чтение каталога…", "Activity log": "Журнал выполнения",
    "Open project folder": "Открыть папку проекта", "Stop": "Остановить",
    "Back": "Назад", "Settings sections": "Разделы настроек", "Interface language": "Язык интерфейса",
    "GogLibraryApp version": "Версия GogLibraryApp", "Author": "Автор", "Version date": "Дата версии", "Save": "Сохранить",
    "Update": "Обновить", "Updates list": "Список обновлений",
    "Search by title or ID": "Поиск по названию или ID", "Show games": "Показать список игр",
    "Light theme": "Светлая тема", "Dark theme": "Тёмная тема",
    "Free disk space: ": "Свободно на диске: ", "Selected size: ": "Объём выбранных: ", "Game size: ": "Объём игры: ",
    "GOG token saved": "Токен GOG сохранён", "Not signed in": "Вход ещё не выполнен",
    "In queue: ": "В очереди: ", ". Select the games to download.": ". Отметьте игры для загрузки.",
    "The download queue is empty": "Очередь загрузок пуста",
    "The previous update is incompatible. Discard it and continue?": "Предыдущее обновление несовместимо. Сбросить его и продолжить?",
    "GOG access token": "Токен доступа GOG",
    "Paste an access token or token JSON": "Вставьте токен доступа или JSON с токеном",
    "Save token": "Сохранить токен", "Remove token": "Удалить токен",
    "Remove the saved GOG token from this device?": "Удалить сохранённый токен GOG с этого устройства?",
    "Sign in with browser": "Войти через браузер", "Cancel sign-in": "Отменить вход",
    "Remove the password saved by an older version": "Удалить пароль, сохранённый в прежней версии",
    "Browse…": "Обзор…", "Stop the current operation?": "Остановить текущую операцию?",
    "Install the update from GitHub main and restart GogLibraryApp?": "Установить обновление из ветки main на GitHub и перезапустить GogLibraryApp?",
};
const english = {
    "Аккаунт GOG": "GOG account", "Каталог": "Catalog", "Загрузка": "Downloads",
    "Журнал": "Log", "Версия": "Version",
    "ОС": "Operating systems", "Исключить ОС": "Exclude operating systems",
    "Языки": "Languages", "Исключить языки": "Exclude languages",
    "Режим обновления": "Refresh mode", "Новые игры и обновления": "New games and updates",
    "Только новые игры": "New games only", "Только обновления": "Updates only", "Весь каталог": "Entire catalog",
    "Незавершённое обновление": "Incomplete refresh", "Продолжить при наличии": "Resume if available",
    "Начать заново": "Start over", "Только продолжить": "Resume only",
    "Тип установщиков": "Installer type", "Автономные": "Standalone", "Автономные и Galaxy": "Standalone and Galaxy",
    "Обновить только эти ID или slug": "Refresh only these IDs or slugs", "Исключить ID или slug": "Exclude IDs or slugs",
    "Задержка перед проверкой, ч": "Delay before refresh, hours", "Пропускать скрытые игры": "Skip hidden games",
    "Пропускать списки изменений": "Skip changelogs", "Сохранять файлы контрольных сумм MD5": "Save MD5 checksum files",
    "Сохранять статус проверки только при совпадении MD5": "Keep verification status only if MD5 matches",
    "При поиске дубликатов учитывать отсутствие MD5": "Check for missing MD5 when finding duplicates",
    "Мягкая проверка изменений установщиков": "Lenient installer change detection",
    "Строгая проверка изменений дополнительных материалов": "Strict change detection for extras",
    "Папка загрузки": "Download folder", "Исключить файлы или шаблоны через ;": "Exclude files or patterns separated by semicolons",
    "Задержка перед каждой игрой, ч": "Delay before each game, hours", "Лимит на игру, МиБ": "Limit per game, Mb",
    "Скачивать обложки": "Download covers", "Скачивать фоны": "Download backgrounds",
    "Удалять старые обложки и фоны вместо переноса в !orphaned": "Delete old covers and backgrounds instead of moving them to !orphaned",
    "Пропускать дополнительные материалы": "Skip extras", "Пропускать автономные установщики": "Skip standalone installers",
    "Пропускать установщики Galaxy": "Skip Galaxy installers", "Пропускать общие установщики": "Skip shared installers",
    "Не резервировать место под файлы заранее": "Skip file preallocation",
    "Не записывать вывод в gogrepo.log": "Disable writing to gogrepo.log", "Показывать отладочные сообщения": "Show debug messages",
    "Вход отменён": "Sign-in canceled", "Готово к запуску": "Ready",
    "Не удалось открыть браузер": "Could not open a browser",
    "Войдите в GOG в браузере. Приложение получит токен автоматически": "Sign in to GOG in your browser. GogLibraryApp will obtain the token automatically",
    "Не удалось отследить завершение входа в браузере": "Could not detect completed sign-in in the browser",
    "Время ожидания входа истекло": "Sign-in timed out",
    "Введите токен доступа GOG или JSON с токеном.": "Enter a GOG access token or token JSON.",
    "Не удалось сохранить токен GOG": "Could not save the GOG token",
    "Токен GOG сохранён": "GOG token saved", "Токен GOG удалён": "GOG token removed",
    "Не удалось удалить токен GOG": "Could not remove the GOG token",
    "Чтение каталога…": "Reading catalog…", "Сначала обновите каталог": "Refresh the catalog first",
    "Не удалось прочитать каталог": "Could not read the catalog", "недоступно": "unavailable",
    "Проверка каталога…": "Refreshing catalog…", "Загрузка…": "Downloading…",
    "Укажите полный путь к папке загрузки.": "Enter the full path to the download folder.",
    "Выберите существующую папку загрузки в настройках.": "Choose an existing download folder in Settings.",
    "Получение токена GOG…": "Obtaining GOG token…",
    "Вход в GOG выполнен": "Signed in to GOG", "Не удалось получить токен GOG": "Could not obtain GOG token",
    "Остановлено": "Stopped", "Проверяем обновление GogLibraryApp…": "Checking for a GogLibraryApp update…",
    "Обновление каталога завершено частично. Повторите обновление.": "The catalog was partially updated. Run the refresh again.",
    "Перезапускаем GogLibraryApp…": "Restarting GogLibraryApp…", "Установлена актуальная версия GogLibraryApp": "GogLibraryApp is up to date",
    "Для ОС и языков заполните либо список включения, либо список исключения.": "For each operating system or language filter, use either the inclusion or exclusion list.",
    "Для обновления заполните либо список выбранных игр, либо список исключений.": "For catalog refresh, use either the selected games or the exclusions list.",
    "Задержка должна быть неотрицательной, а лимит — положительным числом.": "Enter a nonnegative delay and a positive limit.",
    "Некорректный формат настроек": "Invalid settings format",
};
const englishPrefixes = [
    ["Не удалось отследить завершение входа в браузере · ", "Could not detect completed sign-in in the browser · "],
    ["Ошибка запуска: ", "Launch error: "],
    ["Процесс завершён · код ", "Process finished · exit code "],
    ["Не удалось прочитать настройки: ", "Could not read settings: "],
    ["Не удалось обновить GogLibraryApp: ", "Could not update GogLibraryApp: "],
    ["Неизвестные коды: ", "Unknown codes: "],
];
const sizeUnits = {
    en: ["B", "KiB", "Mb", "Gb", "TiB"],
    ru: ["Б", "КиБ", "Mb", "Gb", "ТиБ"],
};
const backendUnits = ["Б", "КиБ", "МиБ", "ГиБ", "ТиБ"];
const locale = () => settings?.language === "ru" ? "ru-RU" : "en-US";
const tr = (label) => settings?.language === "ru" ? russian[label] ?? label : label;
function translate(value) {
    const disk = /^(\d+(?:[.,]\d+)?) (Б|КиБ|МиБ|ГиБ|Mb|Gb|ТиБ)$/.exec(value);
    if (disk) {
        const units = sizeUnits[settings?.language ?? "en"];
        const unit = units.includes(disk[2]) ? disk[2] : units[backendUnits.indexOf(disk[2])];
        return Number(disk[1].replace(",", ".")).toLocaleString(locale(), { maximumFractionDigits: 2 }) + " " + unit;
    }
    if (settings?.language === "ru")
        return value.replace("Лимит на игру, МиБ", "Лимит на игру, Mb");
    if (Object.hasOwn(english, value))
        return english[value];
    for (const [prefix, label] of englishPrefixes) {
        if (value.startsWith(prefix))
            return label + translate(value.slice(prefix.length));
    }
    const fieldError = /^(Проверьте значение поля|Выберите значение для поля) «(.+)»[.]$/.exec(value);
    if (fieldError) {
        const verb = fieldError[1] === "Проверьте значение поля" ? "Check the value for" : "Choose a value for";
        return verb + ' "' + translate(fieldError[2]) + '".';
    }
    return value;
}
const appDialog = get("appDialog");
let dialogQueue = Promise.resolve();
function showDialog(message, action) {
    const result = dialogQueue.then(() => new Promise(resolve => {
        const cancel = button("dialogCancel");
        const accept = button("dialogAccept");
        get("appDialogMessage").textContent = message;
        cancel.textContent = tr("Cancel");
        cancel.hidden = !action;
        accept.textContent = tr(action ?? "OK");
        cancel.onclick = () => appDialog.close("cancel");
        accept.onclick = () => appDialog.close("accept");
        appDialog.returnValue = "";
        appDialog.onclose = () => resolve(appDialog.returnValue === "accept");
        appDialog.showModal();
        (action ? cancel : accept).focus();
    }));
    dialogQueue = result.then(() => undefined, () => undefined);
    return result;
}
function localizePage() {
    document.documentElement.lang = settings?.language ?? "en";
    languageButton.title = tr("Interface language");
    languageButton.setAttribute("aria-label", languageButton.title);
    languageOptions.setAttribute("aria-label", languageButton.title);
    for (const choice of languageChoices) {
        choice.setAttribute("aria-pressed", String(choice.dataset.language === document.documentElement.lang));
    }
    document.querySelectorAll("[data-text]").forEach(element => {
        element.textContent = tr(element.dataset.text ?? "");
    });
    for (const [id, label] of [["toggleGames", "Show games"], ["matches", "Games"], ["queue", "Updates list"], ["tabs", "Settings sections"], ["search", "Search by title or ID"]]) {
        get(id).setAttribute("aria-label", tr(label));
    }
    search.placeholder = tr("Search by title or ID");
}
function size(bytes) {
    const units = sizeUnits[settings?.language ?? "en"];
    let unit = 0;
    while (bytes >= 1024 && unit < units.length - 1) {
        bytes /= 1024;
        unit++;
    }
    return bytes.toLocaleString(locale(), { maximumFractionDigits: 2 }) + " " + units[unit];
}
function refreshSelection() {
    const total = games.reduce((sum, game) => sum + (selected.has(game[0]) ? game[3] : 0), 0);
    const free = tr("Free disk space: ") + translate(state?.free ?? "…");
    get("queueSize").textContent = tr("Selected size: ") + size(total) + " · " + free;
    get("gameSize").textContent = tr("Game size: ") + (selectedGame ? size(selectedGame[3]) : "—") + " · " + free;
    button("downloadQueue").disabled = !selected.size || !!state?.busy;
    button("enqueueGame").disabled = !selectedGame || !!state?.busy || !!state?.queue.some(([id]) => id === selectedGame?.[0]);
    button("downloadGame").disabled = !selectedGame || !!state?.busy;
}
function refreshAccount() {
    const account = document.getElementById("accountStatus");
    const login = document.querySelector("#accountLogin");
    const cancel = document.querySelector("#cancelLogin");
    if (!account || !login || !cancel)
        return;
    account.textContent = translate(state?.loginStatus ?? "") || (state?.signedIn ? tr("GOG token saved") : tr("Not signed in"));
    login.disabled = !!state?.busy;
    login.hidden = !!state?.authenticating;
    cancel.hidden = !state?.awaitingLogin;
    if (cancel.hidden)
        cancel.disabled = false;
    const remove = button("removeAccountToken");
    remove.hidden = !state?.signedIn || !!state?.authenticating;
    remove.disabled = !!state?.busy;
    const credential = get("accountCredential");
    const authenticating = !!state?.authenticating;
    get("accountCredentialLabel").hidden = authenticating;
    get("accountCredentialField").hidden = authenticating;
    if (authenticating)
        credential.value = "";
    credential.placeholder = state?.signedIn ? "••••••••" : tr("Paste an access token or token JSON");
    credential.disabled = !!state?.busy;
    button("saveAccountCredential").disabled = credential.disabled || !credential.value.trim();
}
function catalogCountLabel(count) {
    const form = new Intl.PluralRules(locale()).select(count);
    const noun = settings?.language === "ru"
        ? (form === "one" ? "игра" : form === "few" ? "игры" : "игр")
        : (form === "one" ? "game" : "games");
    return "· " + count.toLocaleString(locale()) + " " + noun;
}
function renderState(next) {
    const old = state;
    state = next;
    if (old && old.queueGeneration !== next.queueGeneration)
        selected.clear();
    get("downloadStatus").textContent = translate(next.status);
    button("update").disabled = next.busy;
    button("settings").disabled = next.busy && !next.authenticating;
    button("stop").disabled = !next.busy || next.authenticating || next.updatingApp;
    const badge = button("releaseBadge");
    const release = next.availableVersion;
    badge.hidden = !release;
    badge.disabled = button("settings").disabled;
    const notice = get("releaseNotice");
    notice.hidden = !release;
    if (release) {
        notice.textContent = tr("New version available") + " " + release;
        badge.title = notice.textContent;
        badge.setAttribute("aria-label", notice.textContent);
        get("releaseNumber").textContent = release;
    }
    button("updateApp").disabled = next.busy;
    get("appUpdateStatus").textContent = translate(next.appUpdateStatus);
    get("catalogStatus").textContent = next.catalogCount == null ? translate(next.catalogStatus) : catalogCountLabel(next.catalogCount);
    get("queueHint").textContent = next.queue.length
        ? tr("In queue: ") + next.queue.length + tr(". Select the games to download.")
        : next.catalogStatus === "Сначала обновите каталог" ? translate(next.catalogStatus) : tr("The download queue is empty");
    const signature = JSON.stringify([next.queueGeneration, next.queue]);
    if (signature !== lastQueue) {
        lastQueue = signature;
        const remaining = new Set(next.queue.map(([id]) => id));
        for (const id of selected)
            if (!remaining.has(id))
                selected.delete(id);
        get("queue").replaceChildren(...next.queue.map(([id, title]) => {
            const row = document.createElement("label");
            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.checked = selected.has(id);
            checkbox.disabled = next.busy;
            checkbox.onchange = () => {
                if (checkbox.checked)
                    selected.add(id);
                else
                    selected.delete(id);
                refreshSelection();
            };
            row.append(checkbox, title);
            return row;
        }));
    }
    else if (old?.busy !== next.busy) {
        get("queue").querySelectorAll("input").forEach(field => { field.disabled = next.busy; });
    }
    if (lastLog !== next.log) {
        const log = get("log");
        const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 25;
        lastLog = next.log;
        log.textContent = next.log.split("\n").map(translate).join("\n");
        if (follow)
            log.scrollTop = log.scrollHeight;
    }
    if (next.resume && !resumePrompt) {
        resumePrompt = true;
        void showDialog(tr("The previous update is incompatible. Discard it and continue?"), "Continue").then(confirmed => {
            if (state?.resume)
                send("resume", confirmed);
        });
    }
    else if (!next.resume) {
        resumePrompt = false;
    }
    refreshSelection();
    refreshAccount();
}
const picker = get("gamePicker");
let options = [];
let activeOption = -1;
function positionMenu() {
    if (matches.hidden)
        return;
    const box = picker.getBoundingClientRect();
    const viewport = get("home").getBoundingClientRect();
    const below = viewport.bottom - box.bottom;
    const above = box.top - viewport.top;
    const flip = below < 144 && above > below;
    picker.classList.toggle("above", flip);
    matches.style.setProperty("--room", Math.max(0, (flip ? above : below) - 4) + "px");
}
function closeMenu() {
    matches.hidden = true;
    picker.classList.remove("open", "above");
    search.setAttribute("aria-expanded", "false");
    search.removeAttribute("aria-activedescendant");
    activeOption = -1;
}
function choose(index) {
    selectedGame = options[index];
    search.value = selectedGame[1];
    closeMenu();
    search.focus();
    refreshSelection();
}
function openMenu() {
    const filter = search.value.trim().toLocaleLowerCase();
    options = games.filter(([id, title, slug]) => id.includes(filter) || title.toLocaleLowerCase().includes(filter) || slug.toLocaleLowerCase().includes(filter));
    const exact = options.findIndex(([id]) => id === filter);
    if (exact > 0)
        options.unshift(...options.splice(exact, 1));
    activeOption = -1;
    search.removeAttribute("aria-activedescendant");
    matches.replaceChildren(...options.map((game, index) => {
        const row = document.createElement("div");
        row.id = "game-option-" + index;
        row.setAttribute("role", "option");
        row.setAttribute("aria-selected", "false");
        const title = document.createElement("span");
        title.textContent = game[1];
        const amount = document.createElement("small");
        amount.textContent = size(game[3]);
        row.append(title, amount);
        row.onclick = () => choose(index);
        return row;
    }));
    if (!options.length) {
        const empty = document.createElement("p");
        empty.setAttribute("role", "status");
        empty.textContent = tr(games.length ? "No matches" : "Catalog is empty");
        matches.append(empty);
    }
    matches.hidden = false;
    matches.scrollTop = 0;
    picker.classList.add("open");
    search.setAttribute("aria-expanded", "true");
    positionMenu();
}
function renderSettings() {
    if (!settings)
        return;
    const names = ["Аккаунт GOG", ...Object.keys(settings.groups), "Версия"];
    get("tabs").replaceChildren(...names.map(name => {
        const tab = document.createElement("button");
        tab.textContent = translate(name);
        tab.setAttribute("aria-current", String(name === activeTab));
        tab.onclick = () => {
            activeTab = name;
            renderSettings();
        };
        return tab;
    }));
    const form = get("settingsForm");
    form.replaceChildren();
    const showVersion = activeTab === "Версия";
    get("versionInfo").hidden = !showVersion;
    form.hidden = showVersion;
    get("settingsFooter").hidden = showVersion;
    if (showVersion)
        return;
    if (activeTab === "Аккаунт GOG") {
        const account = document.createElement("p");
        account.id = "accountStatus";
        account.setAttribute("role", "status");
        const login = document.createElement("button");
        login.id = "accountLogin";
        login.className = "primary";
        setIconLabel(login, "login", tr("Sign in with browser"));
        login.onclick = () => {
            login.disabled = true;
            send("login");
        };
        const cancel = document.createElement("button");
        cancel.id = "cancelLogin";
        cancel.textContent = tr("Cancel sign-in");
        cancel.onclick = () => {
            cancel.disabled = true;
            send("cancelLogin");
        };
        const credentialLabel = document.createElement("label");
        credentialLabel.id = "accountCredentialLabel";
        credentialLabel.htmlFor = "accountCredential";
        credentialLabel.textContent = tr("GOG access token");
        const credential = document.createElement("input");
        credential.id = "accountCredential";
        credential.type = "password";
        credential.autocomplete = "new-password";
        const saveCredential = document.createElement("button");
        saveCredential.id = "saveAccountCredential";
        saveCredential.textContent = tr("Save token");
        saveCredential.onclick = () => {
            send("saveToken", credential.value.trim());
            credential.value = "";
            saveCredential.disabled = true;
        };
        credential.oninput = refreshAccount;
        credential.onkeydown = event => {
            if (event.key === "Enter" && !saveCredential.disabled)
                saveCredential.click();
        };
        const field = document.createElement("div");
        field.id = "accountCredentialField";
        field.className = "actions account-credential";
        field.append(credential, saveCredential);
        const remove = document.createElement("button");
        remove.id = "removeAccountToken";
        remove.textContent = tr("Remove token");
        remove.onclick = async () => {
            if (await showDialog(tr("Remove the saved GOG token from this device?"), "Remove token"))
                send("removeToken");
        };
        const actions = document.createElement("div");
        actions.className = "actions";
        actions.append(login, cancel, remove);
        form.append(account, actions, credentialLabel, field);
        refreshAccount();
        if (settings.savedLogin) {
            const forget = document.createElement("button");
            forget.textContent = tr("Remove the password saved by an older version");
            forget.onclick = () => send("forgetLogin");
            form.append(" ", forget);
        }
        return;
    }
    for (const field of settings.groups[activeTab] ?? []) {
        const row = document.createElement("label");
        const value = draft[field.key] ?? field.value;
        row.className = "setting";
        if (typeof value === "boolean") {
            const input = document.createElement("input");
            input.type = "checkbox";
            input.checked = value;
            input.onchange = () => { draft[field.key] = input.checked; };
            row.classList.add("check");
            row.append(input, translate(field.label));
        }
        else {
            const label = document.createElement("span");
            label.textContent = translate(field.label);
            const editor = field.choices.length ? document.createElement("select") : document.createElement("input");
            if (editor instanceof HTMLSelectElement) {
                for (const [name] of field.choices)
                    editor.add(new Option(translate(name), name));
            }
            editor.value = value;
            editor.oninput = () => { draft[field.key] = editor.value; };
            row.append(label);
            if (field.key === "destination") {
                const path = document.createElement("span");
                path.className = "folder";
                const browse = document.createElement("button");
                setIconLabel(browse, "folder", tr("Browse…"));
                browse.onclick = () => send("browse");
                path.append(editor, browse);
                row.append(path);
            }
            else {
                row.append(editor);
            }
        }
        form.append(row);
    }
}
let currentPage = "home";
let previousPage = "home";
const pageTitles = { home: "GOG catalog", preferences: "Settings" };
function navigate(page) {
    if (page === "preferences" && currentPage !== page)
        previousPage = currentPage;
    currentPage = page;
    get("sidebar").querySelectorAll("button").forEach(control => {
        const active = control.dataset.page === page;
        get(control.dataset.page).hidden = !active;
        if (active)
            control.setAttribute("aria-current", "page");
        else
            control.removeAttribute("aria-current");
    });
    get("pageHeading").textContent = tr(pageTitles[currentPage]);
    get("catalogStatus").hidden = page !== "home";
    if (page === "preferences")
        renderSettings();
}
get("sidebar").querySelectorAll("button").forEach(control => {
    control.onclick = () => navigate(control.dataset.page);
});
function closeSettings() {
    draft = {};
    navigate(previousPage);
    get("sidebar").querySelector('[aria-current="page"]')?.focus();
}
search.onclick = () => { if (matches.hidden)
    openMenu(); };
search.oninput = () => { selectedGame = undefined; openMenu(); refreshSelection(); };
button("toggleGames").onclick = () => {
    search.focus();
    if (matches.hidden)
        openMenu();
    else
        closeMenu();
};
matches.addEventListener("wheel", event => {
    if (!event.ctrlKey && ((event.deltaY < 0 && matches.scrollTop <= 0) ||
        (event.deltaY > 0 && Math.ceil(matches.scrollTop + matches.clientHeight) >= matches.scrollHeight))) {
        event.preventDefault();
    }
}, { passive: false });
matches.onmousedown = event => { if (event.target.closest('[role="option"]'))
    event.preventDefault(); };
picker.addEventListener("focusout", event => {
    if (!picker.contains(event.relatedTarget))
        closeMenu();
});
document.addEventListener("pointerdown", event => { if (!picker.contains(event.target))
    closeMenu(); });
window.addEventListener("resize", positionMenu);
get("home").addEventListener("scroll", positionMenu);
search.onkeydown = event => {
    if (event.isComposing)
        return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (matches.hidden)
            openMenu();
        if (!options.length)
            return;
        matches.children[activeOption]?.setAttribute("aria-selected", "false");
        const down = event.key === "ArrowDown";
        activeOption = down ? Math.min(activeOption + 1, options.length - 1)
            : activeOption < 0 ? options.length - 1 : Math.max(0, activeOption - 1);
        const row = matches.children[activeOption];
        row.setAttribute("aria-selected", "true");
        search.setAttribute("aria-activedescendant", row.id);
        const offset = row.offsetTop;
        if (offset < matches.scrollTop)
            matches.scrollTop = offset;
        else if (offset + row.offsetHeight > matches.scrollTop + matches.clientHeight)
            matches.scrollTop = offset + row.offsetHeight - matches.clientHeight;
    }
    else if (!matches.hidden && event.key === "Escape") {
        event.preventDefault();
        closeMenu();
    }
    else if (!matches.hidden && event.key === "Enter" && activeOption >= 0) {
        event.preventDefault();
        choose(activeOption);
    }
    else if (event.key === "Tab")
        closeMenu();
};
document.addEventListener("click", event => {
    if (!languageOptions.hidden && !languagePicker.contains(event.target))
        showLanguageOptions(false);
});
document.addEventListener("keydown", event => {
    if (event.key !== "Escape" || appDialog.open)
        return;
    if (!languageOptions.hidden) {
        showLanguageOptions(false);
        languageButton.focus();
    }
    else if (!get("preferences").hidden)
        closeSettings();
});
button("theme").onclick = () => send("theme");
button("releaseBadge").onclick = () => {
    activeTab = "Версия";
    button("settings").click();
};
function showLanguageOptions(open) {
    languageOptions.hidden = !open;
    languageButton.setAttribute("aria-expanded", String(open));
}
languageButton.onclick = () => showLanguageOptions(languageOptions.hidden);
languagePicker.addEventListener("focusout", event => {
    if (!languagePicker.contains(event.relatedTarget))
        showLanguageOptions(false);
});
for (const choice of languageChoices) {
    choice.onclick = () => {
        showLanguageOptions(false);
        languageButton.focus();
        const language = choice.dataset.language;
        if (language !== settings?.language)
            send("language", language);
    };
}
button("updateApp").onclick = async () => {
    if (Object.keys(draft).length) {
        void showDialog(tr("Save your settings first."));
        return;
    }
    if (await showDialog(tr("Install the update from GitHub main and restart GogLibraryApp?"), "Update") && !state?.busy) {
        button("updateApp").disabled = true;
        send("updateApplication");
    }
};
button("back").onclick = closeSettings;
button("save").onclick = () => send("settings", draft);
button("update").onclick = () => send("update");
button("openFolder").onclick = () => send("openFolder");
button("stop").onclick = async () => {
    if (await showDialog(tr("Stop the current operation?"), "Stop"))
        send("stop");
};
button("downloadQueue").onclick = () => send("queue", state?.queue.filter(([id]) => selected.has(id)).map(([id]) => id));
button("enqueueGame").onclick = () => { if (selectedGame) {
    selected.add(selectedGame[0]);
    send("enqueue", selectedGame[0]);
} };
button("downloadGame").onclick = () => { if (selectedGame)
    send("download", [selectedGame[0]]); };
bridge.addEventListener("message", event => {
    const { kind, data } = JSON.parse(event.data);
    if (kind === "state")
        renderState(data);
    else if (kind === "catalog") {
        games = data;
        if (selectedGame)
            selectedGame = games.find(game => game[0] === selectedGame?.[0]);
        if (!matches.hidden)
            openMenu();
        refreshSelection();
    }
    else if (kind === "settings" || kind === "settingsSaved") {
        settings = data;
        localizePage();
        get("pageHeading").textContent = tr(pageTitles[currentPage]);
        if (!matches.hidden)
            openMenu();
        if (state) {
            lastLog = "";
            renderState(state);
        }
        const { number, author, date } = settings.version;
        get("versionNumber").textContent = number;
        get("versionAuthor").textContent = author;
        const releaseDate = get("versionDate");
        releaseDate.dateTime = date;
        releaseDate.textContent = new Intl.DateTimeFormat(locale(), {
            dateStyle: "long", timeZone: "UTC",
        }).format(new Date(date));
        document.documentElement.dataset.theme = settings.theme;
        const theme = button("theme");
        const dark = settings.theme === "dark";
        theme.title = dark ? tr("Light theme") : tr("Dark theme");
        theme.setAttribute("aria-label", theme.title);
        if (kind === "settingsSaved")
            closeSettings();
        else if (!get("preferences").hidden)
            renderSettings();
    }
    else if (kind === "destination") {
        draft.destination = String(data);
        renderSettings();
    }
    else if (kind === "error") {
        if (!get("preferences").hidden)
            renderSettings();
        void showDialog(translate(String(data)));
    }
});
send("ready");
