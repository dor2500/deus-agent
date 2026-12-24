package io.github.dor2500.deus

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.RingtoneManager
import androidx.core.app.NotificationCompat
import org.json.JSONArray
import org.json.JSONObject
import java.time.DayOfWeek
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.time.temporal.ChronoUnit

/** Reminders and timers. The phone wakes up for them, also when DEUS is closed. */
class Reminders(private val context: Context, private val memory: Memory) {
    private val alarms = context.getSystemService(AlarmManager::class.java)
    private val notices = context.getSystemService(NotificationManager::class.java)

    /** Says a reminder aloud when DEUS is on the screen. False when it cannot. */
    var speak: (String) -> Boolean = { false }

    fun list() = JSONArray(memory.reminders().map {
        JSONObject().put("id", it.id).put("text", it.text).put("at", local(it.at).truncatedTo(ChronoUnit.MINUTES).toString()).put("repeat", it.repeat.ifEmpty { "once" })
    })

    fun add(text: String, at: String, seconds: Int, repeat: String): JSONObject {
        val words = text.trim().split(Regex("\\s+")).joinToString(" ").take(150)
        if (words.isEmpty() || repeat !in REPEATS) return error("a text and a valid repeat are needed")
        if (memory.reminders().size >= 50) return error("there are too many reminders; the user can delete some in the settings")
        val now = System.currentTimeMillis()
        val due = if (seconds > 0) now + seconds * 1000L else try {
            LocalDateTime.parse(at).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
        } catch (_: DateTimeParseException) {
            return error("at must be a local time such as 2026-03-05T17:00")
        }
        if (due <= now) return error("that time has passed").put("now", local(now).truncatedTo(ChronoUnit.MINUTES).toString())
        memory.addReminder(words, due, if (repeat == "once") "" else repeat)
        schedule()
        return JSONObject().put("set_for", local(due).truncatedTo(ChronoUnit.SECONDS).toString())
    }

    fun cancel(id: Long): JSONObject {
        if (memory.reminders().none { it.id == id }) return error("no such reminder").put("reminders", list())
        memory.deleteReminder(id)
        schedule()
        return JSONObject().put("done", true)
    }

    /** Set the phone's alarm for the next reminder. */
    fun schedule() {
        val intent = PendingIntent.getBroadcast(
            context, 0, Intent(context, ReminderReceiver::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val next = memory.reminders().firstOrNull() ?: return alarms.cancel(intent)
        if (android.os.Build.VERSION.SDK_INT < 31 || alarms.canScheduleExactAlarms()) {
            alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next.at, intent)
        } else {
            alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next.at, intent)
        }
    }

    /** Announce what is due, and set the next alarm. */
    fun announceDue() {
        val now = System.currentTimeMillis()
        for (reminder in memory.reminders().filter { it.at <= now }) {
            val late = now - reminder.at > 180_000
            val text = if (late) "הייתה לך תזכורת לשעה ${local(reminder.at).format(HOUR)}: ${reminder.text}." else "תזכורת: ${reminder.text}."
            if (!speak(text)) notify(reminder, text)
            val again = next(local(reminder.at), reminder.repeat, local(now))
            if (again == null) memory.deleteReminder(reminder.id)
            else memory.moveReminder(reminder.id, again.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli())
        }
        schedule()
    }

    private fun notify(reminder: Reminder, text: String) {
        val sound = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build()
        notices.createNotificationChannel(NotificationChannel(CHANNEL, "תזכורות", NotificationManager.IMPORTANCE_HIGH).apply {
            setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION), sound)
            enableVibration(true)
        })
        val open = PendingIntent.getActivity(
            context, reminder.id.toInt(), Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        notices.notify(
            reminder.id.toInt(),
            NotificationCompat.Builder(context, CHANNEL).setSmallIcon(R.drawable.ic_eye).setContentTitle("דאוס").setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text)).setCategory(NotificationCompat.CATEGORY_REMINDER)
                .setContentIntent(open).setAutoCancel(true).build(),
        )
    }

    companion object {
        val REPEATS = listOf("once", "daily", "workdays", "weekly")
        private const val CHANNEL = "reminders"
        private val HOUR = DateTimeFormatter.ofPattern("HH:mm")
        private val WEEKEND = setOf(DayOfWeek.FRIDAY, DayOfWeek.SATURDAY)

        private fun local(at: Long) = LocalDateTime.ofInstant(Instant.ofEpochMilli(at), ZoneId.systemDefault())

        private fun error(text: String) = JSONObject().put("error", text)

        /** The first repetition after now, at the same time of day. Null when it does not repeat. */
        fun next(at: LocalDateTime, repeat: String, now: LocalDateTime): LocalDateTime? {
            if (repeat.isEmpty()) return null
            var next = at
            do next = next.plusDays(if (repeat == "weekly") 7 else 1)
            while (!next.isAfter(now) || (repeat == "workdays" && next.dayOfWeek in WEEKEND))
            return next
        }
    }
}

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = context.deus.reminders.announceDue()
}

/** Android forgets alarms when the phone restarts, when the app is updated and when the clock changes. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = context.deus.reminders.schedule()
}
