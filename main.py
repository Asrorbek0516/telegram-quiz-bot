"""
bot.py
Shaxsiy lug'at-quiz Telegram boti.

Yangi buyruq:
- /clear - barcha so'zlarni to'liq o'chirib tashlash.
"""

import logging
import os
import random

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Poll, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    PollAnswerHandler,
    filters,
)

import database as db

import os
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

# Render bepul servisi uchun port tinglagich (Health Check)
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is live!")

def start_health_server():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    server.serve_forever()

# Fon rejimida veb-portni ishga tushiramiz
threading.Thread(target=start_health_server, daemon=True).start()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# So'z va tarjimani ajratish uchun ruxsat etilgan ajratkichlar
DELIMITERS = [" - ", " – ", " — ", "="]

QUIZ_LENGTH = 20  # bitta test sessiyasidagi savollar soni
MIN_WORDS_FOR_QUIZ = 2  # test boshlanishi uchun kamida shuncha so'z kerak
QUESTION_TIME = 30  # har bir savol uchun soniyada vaqt (Telegram poll timeri)

POLL_OPTION_MAX_LEN = 100  # Telegram cheklovi: poll variant matni 100 belgidan oshmasin
POLL_QUESTION_MAX_LEN = 300  # Telegram cheklovi: poll savol matni 300 belgidan oshmasin
MAX_MISTAKES_TO_SHOW = 10  # Natijada ko'rsatish uchun maksimal xatolar soni


def clean_text(text: str) -> str:
    """Matnni tozalaydi va agar ko'p qatorli bo'lsa, faqat 1-qatorni oladi."""
    if not text:
        return ""
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    return lines[0] if lines else ""


def truncate(text: str, max_len: int) -> str:
    """Matnni Telegram cheklovidan oshib ketmasligi uchun qisqartiradi."""
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"


def parse_word_pair(text: str):
    """'apple - olma' kabi matnni (savol, javob) juftligiga ajratadi."""
    for delim in DELIMITERS:
        if delim in text:
            parts = text.split(delim, 1)
            if len(parts) == 2 and parts[0].strip() and parts[1].strip():
                q = clean_text(parts[0])
                a = clean_text(parts[1])
                if q and a:
                    return q, a
    return None


def sanitize_db_words(user_id: int = None):
    """Bazada oldin buzilib saqlanib qolgan (ko'p qatorli) so'zlarni avtomatik tozalaydi."""
    try:
        words = db.get_all_words(user_id) if user_id else []
        for w in words:
            q = clean_text(w["question"])
            a = clean_text(w["answer"])
            if q != w["question"] or a != w["answer"]:
                db.delete_word(w.get("user_id", user_id), w["id"])
                db.add_word(w.get("user_id", user_id), q, a)
    except Exception as e:
        logger.warning(f"Baza tozalashda kichik ogohlantirish: {e}")


# ---------------------------------------------------------------------------
# Oddiy buyruqlar
# ---------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "Salom! 👋 Men sizning shaxsiy lug'at-quiz botingizman.\n\n"
        "📌 So'z qo'shish uchun menga shunday yozing:\n"
        "   <code>apple - olma</code>\n\n"
        "📌 Bir nechtasini birdan qo'shish uchun har birini alohida qatorga yozing:\n"
        "   <code>apple - olma\ndog - it\ncat - mushuk</code>\n\n"
        f"📌 Test boshlash uchun: /quiz ({QUIZ_LENGTH} ta savol, har biriga "
        f"{QUESTION_TIME} soniya, 4 variantli)\n"
        "📌 Barcha so'zlaringiz: /list\n"
        "📌 So'zni o'chirish: /delete &lt;id&gt;\n"
        "📌 Barcha so'zlarni tozalash: /clear\n"
        "📌 Statistika: /stats\n"
        "📌 Testni to'xtatish: /stop\n\n"
        "Avval bir nechta so'z qo'shib ko'ring, keyin /quiz buyrug'ini yuboring!"
    )
    await update.message.reply_html(text)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


async def list_words(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    words = db.get_all_words(user_id)
    if not words:
        await update.message.reply_text(
            "Hozircha so'zlaringiz yo'q. Qo'shish uchun: <code>apple - olma</code>",
            parse_mode="HTML",
        )
        return

    lines = ["📚 <b>Sizning lug'atingiz:</b>\n"]
    for w in words:
        q = clean_text(w['question'])
        a = clean_text(w['answer'])
        lines.append(
            f"#{w['id']} <b>{q}</b> — {a} "
            f"(✅{w['correct_count']} ❌{w['wrong_count']})"
        )
    await update.message.reply_html("\n".join(lines))


async def delete_word_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not context.args:
        await update.message.reply_text(
            "Iltimos, o'chirmoqchi bo'lgan so'zning ID raqamini yozing.\n"
            "Masalan: /delete 3\n\n"
            "ID raqamlarini /list orqali ko'rishingiz mumkin."
        )
        return
    try:
        word_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID raqam bo'lishi kerak. Masalan: /delete 3")
        return

    ok = db.delete_word(user_id, word_id)
    if ok:
        await update.message.reply_text(f"✅ #{word_id} so'z o'chirildi.")
    else:
        await update.message.reply_text("Bunday ID topilmadi.")


async def clear_all_words_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Foydalanuvchining barcha so'zlarini o'chirib tashlaydi."""
    user_id = update.effective_user.id
    words = db.get_all_words(user_id)
    if not words:
        await update.message.reply_text("Lug'atingiz allaqachon bo'sh!")
        return

    count = 0
    for w in words:
        if db.delete_word(user_id, w["id"]):
            count += 1

    await update.message.reply_text(f"🗑 Barcha {count} ta so'z muvaffaqiyatli o'chirildi!")


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    row = db.get_stats_summary(user_id)
    total_words = row["total_words"]
    total_correct = row["total_correct"]
    total_wrong = row["total_wrong"]
    total_answers = total_correct + total_wrong
    accuracy = (total_correct / total_answers * 100) if total_answers else 0

    text = (
        "📊 <b>Statistika</b>\n\n"
        f"Jami so'zlar: <b>{total_words}</b>\n"
        f"To'g'ri javoblar: ✅ {total_correct}\n"
        f"Noto'g'ri javoblar: ❌ {total_wrong}\n"
        f"Aniqlik: <b>{accuracy:.0f}%</b>"
    )
    await update.message.reply_html(text)


async def stop_quiz(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["quiz_active"] = False
    context.user_data["quiz_words"] = []
    await update.message.reply_text("Test to'xtatildi. Davom etish uchun /quiz yozing.")


# ---------------------------------------------------------------------------
# Quiz logikasi
# ---------------------------------------------------------------------------

async def quiz_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    sanitize_db_words(user_id)

    all_words = db.get_all_words(user_id)
    total_words = len(all_words)

    if total_words < MIN_WORDS_FOR_QUIZ:
        await update.message.reply_text(
            f"Test uchun kamida {MIN_WORDS_FOR_QUIZ} ta so'z kerak "
            f"(hozir {total_words} ta bor). Yana so'z qo'shing:\n"
            "Masalan: <code>apple - olma</code>",
            parse_mode="HTML",
        )
        return

    quiz_words = list(all_words)
    random.shuffle(quiz_words)
    quiz_words = quiz_words[:QUIZ_LENGTH]

    context.user_data["quiz_active"] = False
    context.user_data["quiz_words"] = quiz_words
    context.user_data["quiz_current_index"] = 0
    context.user_data["quiz_correct"] = 0
    context.user_data["quiz_total"] = 0
    context.user_data["quiz_mistakes"] = []

    num_questions = len(quiz_words)

    text = (
        f"🎯 <b>Lug'at testiga tayyorlaning</b>\n\n"
        f"✏️ {num_questions} ta savol\n"
        f"⏱ Har bir savol uchun {QUESTION_TIME} soniya\n\n"
        "Tayyor bo'lganingizda tugmani bosing.\n"
        "Uni to'xtatish uchun /stop buyrug'ini yuboring."
    )
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("🚀 Boshlash", callback_data="quiz_launch")]]
    )
    await update.message.reply_html(text, reply_markup=keyboard)


async def quiz_launch(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data["quiz_active"] = True
    user_id = update.effective_user.id
    await query.edit_message_text("Boshladik! 🔥")
    await send_quiz_poll(query.message.chat_id, user_id, context)


async def send_quiz_poll(chat_id: int, user_id: int, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("quiz_active"):
        return

    quiz_words = context.user_data.get("quiz_words", [])
    current_idx = context.user_data.get("quiz_current_index", 0)

    if current_idx >= len(quiz_words):
        await finish_quiz(chat_id, context)
        return

    word = quiz_words[current_idx]

    raw_distractors = db.get_random_distractors(user_id, word["id"], limit=3)
    clean_distractors = [clean_text(d) for d in raw_distractors if clean_text(d)]

    if len(clean_distractors) < 3:
        other_answers = [
            clean_text(w["answer"]) for w in quiz_words
            if w["id"] != word["id"] and clean_text(w["answer"]) not in clean_distractors
        ]
        random.shuffle(other_answers)
        clean_distractors.extend(other_answers[: 3 - len(clean_distractors)])

    clean_word_answer = clean_text(word["answer"])

    raw_options = clean_distractors + [clean_word_answer]
    tagged = [
        (truncate(opt, POLL_OPTION_MAX_LEN), opt == clean_word_answer)
        for opt in raw_options
    ]
    random.shuffle(tagged)
    options = [text for text, _ in tagged]
    correct_option_id = next(i for i, (_, is_ans) in enumerate(tagged) if is_ans)

    total_q = len(quiz_words)
    question_number = current_idx + 1
    clean_question = clean_text(word["question"])
    question_text = truncate(
        f"[{question_number}/{total_q}] {clean_question}", POLL_QUESTION_MAX_LEN
    )

    message = await context.bot.send_poll(
        chat_id=chat_id,
        question=question_text,
        options=options,
        type=Poll.QUIZ,
        correct_option_id=correct_option_id,
        is_anonymous=False,
        open_period=QUESTION_TIME,
    )

    poll_info = {
        "chat_id": chat_id,
        "message_id": message.message_id,
        "user_id": user_id,
        "word_id": word["id"],
        "question": clean_question,
        "answer": clean_word_answer,
        "correct_option_id": correct_option_id,
    }

    job = context.job_queue.run_once(
        poll_timeout,
        QUESTION_TIME + 2,
        data={"poll_id": message.poll.id},
        chat_id=chat_id,
        user_id=user_id,
        name=f"poll_timeout_{message.poll.id}",
    )
    poll_info["job"] = job

    context.bot_data.setdefault("polls", {})[message.poll.id] = poll_info


async def finish_quiz(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    """Test yakunida natijalarni ko'rsatadi."""
    correct = context.user_data.get("quiz_correct", 0)
    total = context.user_data.get("quiz_total", 0)
    mistakes = context.user_data.get("quiz_mistakes", [])
    accuracy = (correct / total * 100) if total else 0

    context.user_data["quiz_active"] = False

    lines = [
        "🏁 <b>Test yakunlandi!</b>\n",
        f"To'g'ri javoblar: ✅ {correct}/{total}",
        f"Aniqlik: <b>{accuracy:.0f}%</b>",
    ]

    if mistakes:
        lines.append("\n📌 <b>Xato qilingan so'zlar:</b>")
        seen = set()
        count = 0
        for q, a in mistakes:
            cq = clean_text(q)
            ca = clean_text(a)
            key = (cq, ca)
            if key in seen:
                continue
            seen.add(key)
            count += 1
            if count <= MAX_MISTAKES_TO_SHOW:
                lines.append(f"• <b>{cq}</b> — {ca}")

        if len(seen) > MAX_MISTAKES_TO_SHOW:
            lines.append(f"<i>...va yana {len(seen) - MAX_MISTAKES_TO_SHOW} ta so'z</i>")
    else:
        lines.append("\n🎉 Barcha savollarga to'g'ri javob berdingiz!")

    lines.append("\nYana boshlash uchun /quiz yozing.")

    await context.bot.send_message(chat_id, "\n".join(lines), parse_mode="HTML")


async def handle_poll_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    poll_answer = update.poll_answer
    poll_id = poll_answer.poll_id

    polls = context.bot_data.get("polls", {})
    info = polls.pop(poll_id, None)
    if info is None:
        return

    job = info.get("job")
    if job is not None:
        job.schedule_removal()

    try:
        await context.bot.stop_poll(chat_id=info["chat_id"], message_id=info["message_id"])
    except Exception:
        pass

    chosen_ids = poll_answer.option_ids
    is_correct = bool(chosen_ids) and chosen_ids[0] == info["correct_option_id"]
    db.update_stats(info["word_id"], is_correct)

    context.user_data["quiz_total"] = context.user_data.get("quiz_total", 0) + 1
    if is_correct:
        context.user_data["quiz_correct"] = context.user_data.get("quiz_correct", 0) + 1
    else:
        context.user_data.setdefault("quiz_mistakes", []).append(
            (info["question"], info["answer"])
        )

    context.user_data["quiz_current_index"] = context.user_data.get("quiz_current_index", 0) + 1

    if context.user_data.get("quiz_active"):
        await send_quiz_poll(info["chat_id"], info["user_id"], context)


async def poll_timeout(context: ContextTypes.DEFAULT_TYPE):
    """Foydalanuvchi vaqtida javob bermasa, avtomatik keyingi savolga o'tadi."""
    data = context.job.data
    poll_id = data["poll_id"]

    polls = context.bot_data.get("polls", {})
    info = polls.pop(poll_id, None)
    if info is None:
        return

    try:
        await context.bot.stop_poll(chat_id=info["chat_id"], message_id=info["message_id"])
    except Exception:
        pass

    db.update_stats(info["word_id"], False)
    context.user_data["quiz_total"] = context.user_data.get("quiz_total", 0) + 1
    context.user_data.setdefault("quiz_mistakes", []).append(
        (info["question"], info["answer"])
    )

    context.user_data["quiz_current_index"] = context.user_data.get("quiz_current_index", 0) + 1

    quiz_words = context.user_data.get("quiz_words", [])
    current_idx = context.user_data.get("quiz_current_index", 0)
    is_last = current_idx >= len(quiz_words)

    if not is_last:
        await context.bot.send_message(
            info["chat_id"],
            f"⏰ Vaqt tugadi! To'g'ri javob: <b>{info['answer']}</b>",
            parse_mode="HTML",
        )

    if context.user_data.get("quiz_active"):
        await send_quiz_poll(info["chat_id"], info["user_id"], context)


async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Yangi so'z(lar) qo'shish uchun ishlatiladi."""
    user_id = update.effective_user.id
    raw_text = update.message.text.strip()
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]

    added = []
    skipped = []

    for line in lines:
        pair = parse_word_pair(line)
        if pair is None:
            skipped.append(line)
            continue
        question, answer = pair
        word_id = db.add_word(user_id, question, answer)
        added.append((word_id, question, answer))

    if not added and not skipped:
        return

    if not added:
        await update.message.reply_text(
            "Tushunmadim 🤔\n\n"
            "Yangi so'z qo'shish uchun shu formatda yozing:\n"
            "<code>apple - olma</code>\n\n"
            "Bir nechta so'zni bitta xabarda, har birini alohida qatorda ham "
            "yuborishingiz mumkin.\nYoki /help buyrug'ini yuboring.",
            parse_mode="HTML",
        )
        return

    if len(added) == 1:
        word_id, question, answer = added[0]
        text = f"✅ Qo'shildi: <b>{question}</b> — {answer} (#{word_id})\n"
    else:
        lines_out = [f"✅ {len(added)} ta so'z qo'shildi:\n"]
        for word_id, question, answer in added:
            lines_out.append(f"• <b>{question}</b> — {answer} (#{word_id})")
        text = "\n".join(lines_out) + "\n"

    if skipped:
        text += f"\n⚠️ {len(skipped)} ta qator tushunilmadi (format noto'g'ri edi)."

    text += "\nTestni boshlash uchun /quiz yozing."
    await update.message.reply_html(text)


# ---------------------------------------------------------------------------
# Ishga tushirish
# ---------------------------------------------------------------------------

def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit(
            "XATOLIK: TELEGRAM_BOT_TOKEN muhit o'zgaruvchisi topilmadi.\n"
            "BotFather'dan olgan tokeningizni quyidagicha o'rnating:\n"
            "  export TELEGRAM_BOT_TOKEN='sizning_tokeningiz'\n"
            "yoki .env faylida saqlang (README.md ga qarang)."
        )

    db.init_db()

    application = Application.builder().token(token).build()

    if application.job_queue is None:
        raise SystemExit(
            "XATOLIK: JobQueue topilmadi.\n"
            "Buni o'rnatish uchun terminalda shuni yozing:\n"
            '  pip install "python-telegram-bot[job-queue]"==21.4'
        )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("quiz", quiz_start))
    application.add_handler(CommandHandler("stop", stop_quiz))
    application.add_handler(CommandHandler("list", list_words))
    application.add_handler(CommandHandler("delete", delete_word_cmd))
    application.add_handler(CommandHandler("clear", clear_all_words_cmd))
    application.add_handler(CommandHandler("stats", stats))
    application.add_handler(CallbackQueryHandler(quiz_launch, pattern=r"^quiz_launch$"))
    application.add_handler(PollAnswerHandler(handle_poll_answer))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))

    logger.info("Bot ishga tushdi...")
    application.run_polling()


if __name__ == "__main__":
    main()