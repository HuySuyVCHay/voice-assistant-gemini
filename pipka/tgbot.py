"""Telegram-бот: управление ПИПКОЙ с телефона из любой сети.
Бот отвечает только одному привязанному чату (владельцу).

При запуске бот сам настраивает свой профиль: имя, описание, «О боте» и меню команд."""

import hmac
import html
import os
import secrets
import threading
import time
from datetime import datetime

import requests

from pipka import ai, extras, keystore
from pipka.phone import PhoneAssistant
from pipka.system import uptime_seconds

API = "https://api.telegram.org"
MAX_PARTS = 3500
MAX_WRONG_CODES = 5

# ---------- профиль бота в Telegram ----------
BOT_NAME = "ПИПКА 🎲"
SHORT_DESCRIPTION = "🎰 Голосовой помощник-крупье: управляю твоим компьютером с телефона."
DESCRIPTION = (
    "🎰 ПИПКА — голосовой помощник, который живёт на твоём компьютере.\n\n"
    "С телефона я могу:\n"
    "🎮 открыть игру или программу\n"
    "📁 найти и открыть файл или папку\n"
    "🔊 сделать громче, тише или поставить на паузу\n"
    "📸 прислать скриншот экрана\n"
    "⏰ напомнить о чём-нибудь\n"
    "🎲 сыграть в кубик, слоты и рулетку на фишки\n"
    "💬 ответить на вопрос\n\n"
    "Я слушаюсь только своего хозяина. Нажми «Старт» и отправь код из окна ПИПКИ."
)
COMMANDS = [
    ("start", "🎰 Главное меню"),
    ("help", "❓ Что я умею"),
    ("status", "🖥 Как дела у компьютера"),
    ("screenshot", "📸 Скриншот экрана"),
    ("weather", "🌦 Погода"),
    ("dice", "🎲 Бросить кубик (6 = +50 фишек)"),
    ("slots", "🎰 Слот-машина (ставка 20)"),
    ("roulette", "🎡 Рулетка на красное"),
    ("balance", "♦ Мои фишки"),
    ("unpair", "🔓 Отвязать этот телефон"),
]

WELCOME = (
    "🎰 <b>Добро пожаловать за стол ПИПКИ!</b>\n\n"
    "Я живу на твоём компьютере и слушаюсь только тебя.\n\n"
    "<b>Что умею</b>\n"
    "🎮 игры и программы — <i>открой стим</i>\n"
    "📁 файлы и папки — <i>открой папку папа</i>\n"
    "❌ закрыть — <i>закрой майнкрафт</i>\n"
    "🔊 звук — <i>громче, тише, пауза</i>\n"
    "▶️ YouTube — <i>включи на ютубе котиков</i>\n"
    "⏰ напоминания — <i>напомни через 10 минут попить воды</i>\n"
    "📸 скриншот, 🌦 погода, 🕒 время\n"
    "🎲 кубик, 🎰 слоты, 🎡 рулетка — на фишки\n"
    "💬 любой вопрос — отвечу как ИИ\n\n"
    "Жми кнопки внизу или пиши как другу 👇"
)

# Кнопки под полем ввода в Telegram: текст кнопки -> команда
BUTTONS = {
    "🎮 Steam": "открой стим",
    "⛏️ Minecraft": "открой майнкрафт",
    "🎒 eMaktab": "открой emaktab",
    "▶️ YouTube": "открой ютуб",
    "📸 Скриншот": "сделай скриншот",
    "🌦️ Погода": "какая погода",
    "🔊 Громче": "громче",
    "🔉 Тише": "тише",
    "⏯️ Пауза": "пауза",
    "🎲 Кубик": "/dice",
    "🎰 Слоты": "/slots",
    "🎡 Рулетка": "/roulette",
    "♦ Фишки": "/balance",
    "🖥 Статус": "/status",
    "❓ Помощь": "/help",
}
KEYBOARD = {
    "keyboard": [
        [{"text": "🎮 Steam"}, {"text": "⛏️ Minecraft"}, {"text": "🎒 eMaktab"}],
        [{"text": "▶️ YouTube"}, {"text": "📸 Скриншот"}, {"text": "🌦️ Погода"}],
        [{"text": "🔊 Громче"}, {"text": "🔉 Тише"}, {"text": "⏯️ Пауза"}],
        [{"text": "🎲 Кубик"}, {"text": "🎰 Слоты"}, {"text": "🎡 Рулетка"}],
        [{"text": "♦ Фишки"}, {"text": "🖥 Статус"}, {"text": "❓ Помощь"}],
    ],
    "resize_keyboard": True,
    "input_field_placeholder": "Например: открой стим",
}

# Слот-машина Telegram: значение 1..64 — это три барабана по 4 символа
SLOT_SYMBOLS = ["BAR", "🍇", "🍋", "7️⃣"]
SLOT_BET = 20
SLOT_JACKPOT = 500
SLOT_TRIPLE = 150
DICE_SIX_BONUS = 50


def split_text(text, size=MAX_PARTS):
    text = str(text)
    parts = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        if cut < size // 2:
            cut = text.rfind(" ", 0, size)
        if cut < size // 2:
            cut = size
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text or not parts:
        parts.append(text)
    return parts


def slot_reels(value):
    """Значение слот-машины Telegram (1..64) -> три символа на барабанах."""
    index = value - 1
    return [SLOT_SYMBOLS[(index >> shift) & 3] for shift in (0, 2, 4)]


def format_uptime(seconds):
    if seconds is None:
        return "неизвестно"
    hours, rest = divmod(int(seconds), 3600)
    days, hours = divmod(hours, 24)
    minutes = rest // 60
    if days:
        return f"{days} д {hours} ч"
    return f"{hours} ч {minutes} мин" if hours else f"{minutes} мин"


class TelegramBot:
    def __init__(self, on_event=None):
        self.token = keystore.get_telegram_token()
        self.owner = keystore.get_telegram_owner()
        self.pair_code = str(secrets.randbelow(900000) + 100000)
        self.on_event = on_event or (lambda message: None)
        self.assistant = PhoneAssistant()
        self.wrong_codes = 0
        self.username = ""
        self._stop = threading.Event()
        self._thread = None
        self._last_error = ""

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if not self.token:
            raise ValueError("Нет токена бота.")
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    # ---------- работа с Telegram ----------
    def _call(self, method, params, timeout=(5, 15)):
        try:
            response = requests.post(
                f"{API}/bot{self.token}/{method}", json=params, timeout=timeout
            )
        except requests.Timeout as exc:
            raise ConnectionError("Telegram не ответил вовремя.") from exc
        except requests.RequestException as exc:
            raise ConnectionError("Нет связи с Telegram (проверь интернет).") from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise ConnectionError("Telegram вернул непонятный ответ.") from exc

        if not data.get("ok"):
            code = data.get("error_code")
            if code == 401:
                raise PermissionError("Telegram не принял токен бота. Проверь его в ⚙ Настройках.")
            if code == 409:
                raise BlockingIOError("Бот уже запущен в другом месте.")
            raise ConnectionError(f"Ошибка Telegram {code}: {str(data.get('description', ''))[:120]}")

        return data.get("result")

    def send(self, chat_id, text, keyboard=True, html_mode=False):
        for part in split_text(text):
            payload = {"chat_id": chat_id, "text": part}
            if html_mode:
                payload["parse_mode"] = "HTML"
            if keyboard:
                payload["reply_markup"] = KEYBOARD
            try:
                self._call("sendMessage", payload)
            except ConnectionError as exc:
                self._report(str(exc))
                return

    def send_photo(self, chat_id, path):
        """Отправляет картинку (скриншот). Большие снимки — файлом, без сжатия."""
        try:
            with open(path, "rb") as file:
                response = requests.post(
                    f"{API}/bot{self.token}/sendPhoto",
                    data={"chat_id": chat_id},
                    files={"photo": (os.path.basename(path), file, "image/png")},
                    timeout=(5, 60),
                )
            if response.ok and response.json().get("ok"):
                return
            with open(path, "rb") as file:
                requests.post(
                    f"{API}/bot{self.token}/sendDocument",
                    data={"chat_id": chat_id},
                    files={"document": (os.path.basename(path), file, "image/png")},
                    timeout=(5, 120),
                )
        except (OSError, requests.RequestException, ValueError) as exc:
            self._report(f"Не удалось отправить скриншот в Telegram: {exc}")

    def _report(self, message):
        if message != self._last_error:
            self._last_error = message
            self.on_event(message)

    # ---------- профиль ----------
    def _setup_profile(self):
        """Имя, описание, «О боте» и меню команд. Меняем только то, что отличается:
        Telegram ограничивает, как часто можно переименовывать бота."""
        wanted = [
            ("getMyName", "name", BOT_NAME, "setMyName"),
            ("getMyDescription", "description", DESCRIPTION, "setMyDescription"),
            ("getMyShortDescription", "short_description", SHORT_DESCRIPTION, "setMyShortDescription"),
        ]
        changed = []
        for getter, field, value, setter in wanted:
            try:
                current = (self._call(getter, {}) or {}).get(field, "")
                if current != value:
                    self._call(setter, {field: value})
                    changed.append(field)
            except ConnectionError:
                continue
        commands = [{"command": c, "description": d} for c, d in COMMANDS]
        try:
            if (self._call("getMyCommands", {}) or []) != commands:
                self._call("setMyCommands", {"commands": commands})
                changed.append("commands")
        except ConnectionError:
            pass
        if changed:
            self.on_event("Обновила профиль бота в Telegram: имя, описание и меню команд.")

    def _loop(self):
        try:
            me = self._call("getMe", {})
            self.username = (me or {}).get("username", "")
            self.on_event(f"Telegram-бот @{self.username} запущен.")
            if self.owner is None:
                self.on_event(
                    f"Код привязки: {self.pair_code}. Открой в Telegram бота @{self.username}, "
                    f"нажми «Старт» и отправь ему этот код."
                )
            self._last_error = ""
            self._setup_profile()
        except PermissionError as exc:
            self.on_event(str(exc))
            return
        except (ConnectionError, BlockingIOError) as exc:
            self._report(str(exc))
            self.username = ""

        offset = None

        while not self._stop.is_set():
            try:
                if offset is None:
                    # старые сообщения не выполняем: берём только то, что придёт после запуска
                    pending = self._call("getUpdates", {"offset": -1, "timeout": 0}) or []
                    offset = pending[-1]["update_id"] + 1 if pending else 0

                updates = self._call(
                    "getUpdates",
                    {"offset": offset, "timeout": 25, "allowed_updates": ["message"]},
                    timeout=(5, 40),
                ) or []
                self._last_error = ""

                for update in updates:
                    offset = update["update_id"] + 1
                    try:
                        self.handle_update(update)
                    except Exception as exc:  # одно плохое сообщение не должно ронять бота
                        self.on_event(f"Ошибка при обработке сообщения: {exc}")

            except PermissionError as exc:
                self.on_event(str(exc))
                return
            except BlockingIOError:
                self._stop.wait(3)
            except ConnectionError as exc:
                self._report(str(exc))
                self._stop.wait(5)
            except Exception as exc:
                self._report(f"Сбой Telegram-бота: {exc}")
                self._stop.wait(5)

    # ---------- обработка сообщений ----------
    def handle_update(self, update):
        message = update.get("message") or {}
        text = message.get("text")
        chat = message.get("chat") or {}

        if not text or chat.get("type") != "private":
            return

        chat_id = chat.get("id")
        text = text.strip()

        if self.owner is None:
            self._handle_pairing(chat_id, text)
            return

        if chat_id != self.owner:
            return  # чужим не отвечаем

        text = BUTTONS.get(text, text)
        command = text.split()[0].lower().split("@")[0] if text.startswith("/") else ""

        handlers = {
            "/start": lambda: self.send(chat_id, WELCOME, html_mode=True),
            "/help": lambda: self.send(chat_id, WELCOME, html_mode=True),
            "/status": lambda: self.send(chat_id, self.status_text(), html_mode=True),
            "/dice": lambda: self.play_dice(chat_id),
            "/slots": lambda: self.play_slots(chat_id),
            "/balance": lambda: self.send(chat_id, f"♦ У тебя <b>{extras.chips()}</b> фишек.",
                                          html_mode=True),
            "/screenshot": lambda: self.reply_command(chat_id, "сделай скриншот"),
            "/weather": lambda: self.reply_command(chat_id, "какая погода"),
            "/roulette": lambda: self.reply_command(chat_id, "рулетка на красное"),
            "/unpair": lambda: self.unpair(chat_id),
        }
        if command in handlers:
            handlers[command]()
        elif text:
            self.reply_command(chat_id, text)

    def reply_command(self, chat_id, text):
        self.send(chat_id, self.assistant.reply(text))
        if self.assistant.last_photo:
            self.send_photo(chat_id, self.assistant.last_photo)

    def status_text(self):
        timers = sum(1 for t in extras._timers if t["timer"].is_alive())
        return (
            "🖥 <b>Компьютер на связи</b>\n\n"
            f"🕒 Время на компьютере: <b>{datetime.now().strftime('%H:%M')}</b>\n"
            f"⏱ Включён уже: <b>{format_uptime(uptime_seconds())}</b>\n"
            f"♦ Фишки: <b>{extras.chips()}</b>\n"
            f"⏰ Напоминаний ждёт: <b>{timers}</b>\n"
            f"💬 ИИ: <b>{'Gemini подключён' if ai.has_key() else 'нет ключа Gemini'}</b>"
        )

    def unpair(self, chat_id):
        keystore.clear_telegram_owner()
        self.owner = None
        self.pair_code = str(secrets.randbelow(900000) + 100000)
        self.send(
            chat_id,
            "Чат отвязан. Чтобы привязать снова, выключи и включи Telegram-бот "
            "в ПИПКЕ: появится новый код.",
            keyboard=False,
        )
        self.on_event("Телефон отвязан от Telegram-бота.")

    # ---------- игры с анимацией Telegram ----------
    def _send_dice(self, chat_id, emoji):
        result = self._call("sendDice", {"chat_id": chat_id, "emoji": emoji,
                                         "reply_markup": KEYBOARD})
        time.sleep(3)  # ждём, пока анимация докрутится, чтобы не спойлерить результат
        return (result or {}).get("dice", {}).get("value", 0)

    def play_dice(self, chat_id):
        try:
            value = self._send_dice(chat_id, "🎲")
        except ConnectionError as exc:
            self._report(str(exc))
            return
        if value == 6:
            balance = extras.change_chips(DICE_SIX_BONUS)
            text = f"🎲 Шестёрка! <b>Джекпот +{DICE_SIX_BONUS}</b> фишек. Теперь их {balance}."
        elif value == 1:
            text = "🎲 Единица — змеиный глаз. Бросаем ещё?"
        else:
            text = f"🎲 Выпало <b>{value}</b>. За шестёрку дам +{DICE_SIX_BONUS} фишек."
        self.send(chat_id, text, html_mode=True)

    def play_slots(self, chat_id):
        bonus = extras.ensure_chips()
        if extras.chips() < SLOT_BET:
            self.send(chat_id, f"Нужно хотя бы {SLOT_BET} фишек.")
            return
        extras.change_chips(-SLOT_BET)
        try:
            value = self._send_dice(chat_id, "🎰")
        except ConnectionError as exc:
            extras.change_chips(SLOT_BET)
            self._report(str(exc))
            return
        reels = slot_reels(value)
        line = " | ".join(html.escape(r) for r in reels)
        if value == 64:
            balance = extras.change_chips(SLOT_JACKPOT + SLOT_BET)
            verdict = f"💥 <b>ДЖЕКПОТ 777! +{SLOT_JACKPOT}</b>"
        elif len(set(reels)) == 1:
            balance = extras.change_chips(SLOT_TRIPLE + SLOT_BET)
            verdict = f"🎉 Три в ряд! <b>+{SLOT_TRIPLE}</b>"
        else:
            balance = extras.chips()
            verdict = f"Мимо, −{SLOT_BET}."
        prefix = html.escape(bonus) if bonus else ""
        self.send(chat_id, f"{prefix}🎰 {line}\n{verdict} Фишек: <b>{balance}</b>.", html_mode=True)

    # ---------- привязка ----------
    def _handle_pairing(self, chat_id, text):
        parts = text.split(maxsplit=1)
        command = parts[0].lower() if parts else ""

        # Можно прислать просто код из 6 цифр, без /pair
        if command.isdigit() and len(command) == 6:
            parts = ["/pair", command]
            command = "/pair"

        if command != "/pair":
            self.send(
                chat_id,
                "🎰 <b>Привет! Я ПИПКА.</b>\n\nЧтобы я начал слушаться тебя, отправь "
                "<b>код из 6 цифр</b> — он написан в окне ПИПКИ на компьютере.",
                keyboard=False,
                html_mode=True,
            )
            return

        if self.wrong_codes >= MAX_WRONG_CODES:
            self.send(
                chat_id,
                "Слишком много неверных попыток. Выключи и снова включи бота в ПИПКЕ.",
                keyboard=False,
            )
            return

        supplied = parts[1].strip() if len(parts) > 1 else ""

        if hmac.compare_digest(supplied.encode("utf-8"), self.pair_code.encode("utf-8")):
            keystore.save_telegram_owner(chat_id)
            self.owner = chat_id
            self.send(chat_id, "✅ <b>Готово, телефон привязан!</b>\n\n" + WELCOME, html_mode=True)
            self.on_event("Телефон привязан к Telegram-боту.")
        else:
            self.wrong_codes += 1
            self.send(chat_id, "❌ Неверный код.", keyboard=False)
