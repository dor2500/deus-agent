package io.github.dor2500.deus

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import org.json.JSONArray
import org.json.JSONObject

data class Reminder(val id: Long, val text: String, val at: Long, val repeat: String)

/** The conversation as it was on this phone, and the reminders. What DEUS knows about the user stays on the computer. */
class Memory(context: Context) : SQLiteOpenHelper(context, "deus.db", null, 1) {
    override fun onConfigure(db: SQLiteDatabase) {
        // Deleted words are overwritten, not only marked as free.
        db.rawQuery("PRAGMA secure_delete = ON", null).use { it.moveToFirst() }
    }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE messages (id INTEGER PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, created INTEGER NOT NULL)")
        db.execSQL("CREATE TABLE reminders (id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, at INTEGER NOT NULL, repeat TEXT NOT NULL)")
    }

    override fun onUpgrade(db: SQLiteDatabase, from: Int, to: Int) = Unit

    private fun <T> list(query: String, read: (Cursor) -> T): List<T> =
        readableDatabase.rawQuery(query, null).use { rows -> List(rows.count) { rows.moveToPosition(it); read(rows) } }

    fun add(role: String, text: String) {
        writableDatabase.insert("messages", null, ContentValues().apply {
            put("role", role)
            put("content", text)
            put("created", System.currentTimeMillis())
        })
    }

    fun recent(limit: Int): JSONArray = JSONArray(
        list("SELECT role, content FROM messages ORDER BY id DESC LIMIT $limit") {
            JSONObject().put("role", it.getString(0)).put("content", it.getString(1))
        }.reversed(),
    )

    fun count(): Int = list("SELECT COUNT(*) FROM messages") { it.getInt(0) }.first()

    fun clear() {
        writableDatabase.delete("messages", null, null)
    }

    /** Delete messages older than this. Zero keeps all of them. */
    fun dropOlder(days: Int) {
        if (days > 0) {
            writableDatabase.delete("messages", "created < ?", arrayOf("${System.currentTimeMillis() - days * 86_400_000L}"))
        }
    }

    /** The next one first. */
    fun reminders(): List<Reminder> = list("SELECT id, content, at, repeat FROM reminders ORDER BY at, id") {
        Reminder(it.getLong(0), it.getString(1), it.getLong(2), it.getString(3))
    }

    fun addReminder(text: String, at: Long, repeat: String) {
        writableDatabase.insert("reminders", null, ContentValues().apply {
            put("content", text)
            put("at", at)
            put("repeat", repeat)
        })
    }

    fun moveReminder(id: Long, at: Long) {
        writableDatabase.update("reminders", ContentValues().apply { put("at", at) }, "id = ?", arrayOf("$id"))
    }

    fun deleteReminder(id: Long) {
        writableDatabase.delete("reminders", "id = ?", arrayOf("$id"))
    }

    fun erase() {
        writableDatabase.delete("messages", null, null)
        writableDatabase.delete("reminders", null, null)
        writableDatabase.execSQL("VACUUM")
    }
}
