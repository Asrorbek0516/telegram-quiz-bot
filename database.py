"""
database.py
So'zlarni (savol-javob juftliklarini) SQLite bazasida saqlash va o'qish uchun funksiyalar.
Bazadagi har bir yozuv bitta foydalanuvchiga (user_id) tegishli, shuning uchun
bot bir nechta odam tomonidan ishlatilsa ham, har kimning o'z lug'ati alohida bo'ladi.
"""

import sqlite3
from contextlib import contextmanager

DB_PATH = "quiz_bot.db"


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_db():
    """Bot birinchi marta ishga tushganda jadvalni yaratadi."""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                correct_count INTEGER DEFAULT 0,
                wrong_count INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def add_word(user_id: int, question: str, answer: str) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO words (user_id, question, answer) VALUES (?, ?, ?)",
            (user_id, question.strip(), answer.strip()),
        )
        conn.commit()
        return cur.lastrowid


def get_all_words(user_id: int):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM words WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()


def count_words(user_id: int) -> int:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM words WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row["cnt"]


def get_random_word(user_id: int):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM words WHERE user_id = ? ORDER BY RANDOM() LIMIT 1",
            (user_id,),
        ).fetchone()


def get_random_distractors(user_id: int, exclude_id: int, limit: int = 3):
    """Test uchun noto'g'ri variantlar (boshqa so'zlarning javoblari)."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT answer FROM words WHERE user_id = ? AND id != ? ORDER BY RANDOM() LIMIT ?",
            (user_id, exclude_id, limit),
        ).fetchall()
        return [r["answer"] for r in rows]


def get_word_by_id(word_id: int):
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM words WHERE id = ?", (word_id,)
        ).fetchone()


def delete_word(user_id: int, word_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM words WHERE user_id = ? AND id = ?", (user_id, word_id)
        )
        conn.commit()
        return cur.rowcount > 0


def update_stats(word_id: int, correct: bool):
    with get_conn() as conn:
        if correct:
            conn.execute(
                "UPDATE words SET correct_count = correct_count + 1 WHERE id = ?",
                (word_id,),
            )
        else:
            conn.execute(
                "UPDATE words SET wrong_count = wrong_count + 1 WHERE id = ?",
                (word_id,),
            )
        conn.commit()


def get_stats_summary(user_id: int):
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_words,
                COALESCE(SUM(correct_count), 0) AS total_correct,
                COALESCE(SUM(wrong_count), 0) AS total_wrong
            FROM words WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
        return row