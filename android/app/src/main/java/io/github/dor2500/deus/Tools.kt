package io.github.dor2500.deus

import android.Manifest
import android.app.SearchManager
import android.content.ActivityNotFoundException
import android.content.ContentUris
import android.content.Context
import android.content.Intent
import android.hardware.camera2.CameraAccessException
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.net.Uri
import android.os.BatteryManager
import android.provider.AlarmClock
import android.provider.CalendarContract
import android.provider.ContactsContract.CommonDataKinds.Phone
import android.provider.MediaStore
import android.view.KeyEvent
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZoneOffset

/** What the tools need from the screen. The functions wait for the user, so they are called from a worker thread. */
interface Stage {
    fun allow(permission: String): Boolean
    fun start(intent: Intent)
    fun picture(front: Boolean): String
}

/** The things DEUS can do on this phone. The computer learns about them with each request. */
class Tools(private val context: Context, private val reminders: Reminders, private val stage: () -> Stage?) {
    private class Tool(
        val name: String, val description: String, val properties: JSONObject, val action: Boolean, val reads: Boolean,
        val run: (JSONObject) -> JSONObject,
    )

    private val packages = context.packageManager
    private val audio = context.getSystemService(AudioManager::class.java)

    /** Whether the camera should look at the user, by the words of the request. */
    @Volatile var selfie = false

    private val tools = listOf(
        tool("phone_status", "Battery and installed apps.", action = false) {
            battery().put("apps", JSONArray(apps().keys.sorted().take(250)))
        },
        tool("open_phone_app", "Open an installed app by its name in phone_status.", "name" to text()) { openApp(it.getString("name")) },
        tool("open_on_phone", "Open a web page in the phone's browser. An https address.", "url" to text()) {
            val url = Uri.parse(it.getString("url"))
            if (url.scheme != "https" || url.host.isNullOrEmpty()) error("only an https address can be opened")
            else start(Intent(Intent.ACTION_VIEW, url).addCategory(Intent.CATEGORY_BROWSABLE))
        },
        tool("call_from_phone", "Open the dialer, ready to call. The user presses the call button. who is a contact's name or a number.", "who" to text()) {
            reach(it.getString("who")) { number -> start(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", number, null))) }
        },
        tool(
            "write_message", "Prepare a message in WhatsApp or SMS. The user presses send. to is a contact's name or a number.",
            "app" to choice("whatsapp", "sms"), "to" to text(), "text" to text(),
        ) { given ->
            reach(given.getString("to")) { number ->
                val words = given.getString("text")
                start(
                    if (given.getString("app") == "sms") Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", number, null)).putExtra("sms_body", words)
                    else Intent(Intent.ACTION_VIEW, Uri.parse("https://wa.me/${international(number)}").buildUpon().appendQueryParameter("text", words).build()),
                )
            }
        },
        tool("navigate", "Start navigation to a place or an address.", "place" to text()) {
            start(Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=${Uri.encode(it.getString("place"))}")))
        },
        tool(
            "play_on_phone", "Play a song, an artist or a playlist on the phone. query is the original name and the artist. app is the app's name in phone_status, or empty for the usual one.",
            "query" to text(), "app" to text(),
        ) { play(it.getString("query"), it.getString("app")) },
        tool("phone_media", "Control what is playing on the phone, or make it louder or quieter.", "command" to choice(*MEDIA.keys.toTypedArray())) { media(it.getString("command")) },
        tool("phone_volume", "Set the phone's media volume.", "percent" to JSONObject().put("type", "integer")) {
            val top = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
            audio.setStreamVolume(AudioManager.STREAM_MUSIC, (it.getInt("percent").coerceIn(0, 100) * top + 50) / 100, 0)
            done()
        },
        tool("flashlight", "Switch the phone's flashlight.", "on" to JSONObject().put("type", "boolean")) { light(it.getBoolean("on")) },
        tool(
            "set_phone_alarm", "Set an alarm in the phone's clock, for waking up. For a reminder or a timer use set_reminder.",
            "hour" to JSONObject().put("type", "integer"), "minute" to JSONObject().put("type", "integer"), "label" to text(),
        ) {
            start(
                Intent(AlarmClock.ACTION_SET_ALARM).putExtra(AlarmClock.EXTRA_HOUR, it.getInt("hour")).putExtra(AlarmClock.EXTRA_MINUTES, it.getInt("minute"))
                    .putExtra(AlarmClock.EXTRA_MESSAGE, it.getString("label")).putExtra(AlarmClock.EXTRA_SKIP_UI, true),
            )
        },
        tool("read_phone_calendar", "Read the events in the phone's calendar, from today and for this many days, up to 31.", "days" to JSONObject().put("type", "integer"), reads = true) {
            calendar(it.getInt("days").coerceIn(1, 31))
        },
        tool("phone_camera", "Take a picture.") { stage()?.let { seen -> look(seen) } ?: error("DEUS is not on the screen") },
        tool(
            "set_reminder", "Remind the user of something, or set a timer. For a timer or 'in ten minutes' give in_seconds and an empty at. " +
                "For a time of day give at as local time, like 2026-03-05T17:00, and in_seconds 0; a time that has already passed today means tomorrow. " +
                "text is what to say, in short Hebrew. workdays are Sunday to Thursday.",
            "text" to text(), "at" to text(), "in_seconds" to JSONObject().put("type", "integer"), "repeat" to choice(*Reminders.REPEATS.toTypedArray()),
        ) {
            stage()?.let { seen -> if (android.os.Build.VERSION.SDK_INT >= 33) seen.allow(Manifest.permission.POST_NOTIFICATIONS) }
            reminders.add(it.getString("text"), it.getString("at"), it.getInt("in_seconds"), it.getString("repeat"))
        },
        tool("list_reminders", "The user's waiting reminders and timers.", action = false) { JSONObject().put("reminders", reminders.list()) },
        tool("cancel_reminder", "Cancel a reminder or a timer by its id from list_reminders.", "id" to JSONObject().put("type", "integer")) { reminders.cancel(it.getLong("id")) },
    ).associateBy { it.name }

    /** The tools as the computer needs to see them. */
    fun describe() = JSONArray(tools.values.map {
        JSONObject().put("name", it.name).put("description", it.description).put("properties", it.properties).put("action", it.action).put("reads", it.reads)
    })

    /** Never throws. A failure is in "error". */
    fun run(name: String, arguments: JSONObject): JSONObject = try {
        if (name == "phone_battery") battery() else tools[name]?.run?.invoke(arguments) ?: error("unknown tool")
    } catch (_: ActivityNotFoundException) {
        error("no app on this phone can do that")
    } catch (problem: Exception) {
        error(problem.message ?: problem.javaClass.simpleName)
    }

    // -- Helpers -----------------------------------------------------------

    private fun tool(name: String, description: String, vararg properties: Pair<String, JSONObject>, action: Boolean = true, reads: Boolean = false, run: (JSONObject) -> JSONObject) =
        Tool(name, description, JSONObject().apply { properties.forEach { (key, value) -> put(key, value) } }, action, reads, run)

    private fun text() = JSONObject().put("type", "string")
    private fun choice(vararg values: String) = text().put("enum", JSONArray(values.toList()))
    private fun done() = JSONObject().put("done", true)
    private fun error(text: String) = JSONObject().put("error", text)

    private fun start(intent: Intent): JSONObject {
        (stage() ?: return error("DEUS is not on the screen, so Android does not let it open anything")).start(intent)
        return done()
    }

    // -- Apps --------------------------------------------------------------

    /** Names and packages of everything in the launcher. */
    fun apps(): Map<String, String> = packages
        .queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
        .filter { it.activityInfo.packageName != context.packageName }
        .associate { it.loadLabel(packages).toString() to it.activityInfo.packageName }

    fun hasApp(spoken: String) = AppNames.match(spoken, apps().keys) != null

    private fun openApp(name: String): JSONObject {
        val installed = apps()
        val found = AppNames.match(name, installed.keys) ?: return error("no such app is installed")
        return start(packages.getLaunchIntentForPackage(installed.getValue(found)) ?: return error("the app cannot be opened"))
    }

    private fun play(query: String, app: String): JSONObject {
        val intent = Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH).putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*").putExtra(SearchManager.QUERY, query)
        if (app.isNotBlank()) {
            val installed = apps()
            intent.setPackage(installed[AppNames.match(app, installed.keys) ?: return error("no such app is installed")])
        }
        return start(intent)
    }

    // -- Device ------------------------------------------------------------

    private fun battery(): JSONObject {
        val battery = context.getSystemService(BatteryManager::class.java)
        return JSONObject().put("battery_percent", battery.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)).put("charging", battery.isCharging)
    }

    private fun media(command: String): JSONObject {
        when (val key = MEDIA.getValue(command)) {
            AudioManager.ADJUST_RAISE, AudioManager.ADJUST_LOWER -> repeat(2) { audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, key, 0) }
            else -> for (action in listOf(KeyEvent.ACTION_DOWN, KeyEvent.ACTION_UP)) audio.dispatchMediaKeyEvent(KeyEvent(action, key))
        }
        return done()
    }

    private fun light(on: Boolean): JSONObject = try {
        val cameras = context.getSystemService(CameraManager::class.java)
        val id = cameras.cameraIdList.firstOrNull { cameras.getCameraCharacteristics(it)[CameraCharacteristics.FLASH_INFO_AVAILABLE] == true }
        if (id == null) error("this phone has no flashlight") else done().also { cameras.setTorchMode(id, on) }
    } catch (_: CameraAccessException) {
        error("the camera is busy in another app")
    }

    private fun look(seen: Stage): JSONObject =
        if (!seen.allow(Manifest.permission.CAMERA)) error("the user did not allow the camera")
        else JSONObject().put("picture", seen.picture(selfie))

    // -- People and calendar -------------------------------------------------

    /** Find the number of a contact and use it. The number itself is not told to the AI. */
    private fun reach(who: String, use: (String) -> JSONObject): JSONObject {
        if (NUMBER.matches(who.trim())) return use(who.trim())
        if (stage()?.allow(Manifest.permission.READ_CONTACTS) != true) return error("the user did not allow contacts")
        val found = contacts(who.trim()).ifEmpty { contacts(who.trim().removePrefix("ל")) }
        val exact = found.filterKeys { it.equals(who.trim(), true) }.ifEmpty { found }
        return when (exact.size) {
            0 -> error("no such contact")
            1 -> use(exact.values.first())
            else -> error("several contacts fit, ask which one").put("contacts", JSONArray(exact.keys.take(8)))
        }
    }

    /** Names and their preferred numbers. */
    private fun contacts(name: String): Map<String, String> {
        if (name.isEmpty()) return emptyMap()
        val found = LinkedHashMap<String, String>()
        context.contentResolver.query(
            Uri.withAppendedPath(Phone.CONTENT_FILTER_URI, Uri.encode(name)), arrayOf(Phone.DISPLAY_NAME, Phone.NUMBER), null, null,
            "${Phone.IS_SUPER_PRIMARY} DESC, ${Phone.IS_PRIMARY} DESC",
        )?.use { while (it.moveToNext()) found.putIfAbsent(it.getString(0) ?: continue, it.getString(1) ?: continue) }
        return found
    }

    private fun calendar(days: Int): JSONObject {
        if (stage()?.allow(Manifest.permission.READ_CALENDAR) != true) return error("the user did not allow the calendar")
        val zone = ZoneId.systemDefault()
        val first = LocalDate.now()
        val uri = CalendarContract.Instances.CONTENT_URI.buildUpon().also {
            ContentUris.appendId(it, first.atStartOfDay(zone).toInstant().toEpochMilli())
            ContentUris.appendId(it, first.plusDays(days.toLong()).atStartOfDay(zone).toInstant().toEpochMilli())
        }.build()
        val events = JSONArray()
        context.contentResolver.query(
            uri, arrayOf("title", "begin", "end", "allDay", "eventLocation"), "visible = 1", null, "begin",
        )?.use {
            while (it.moveToNext() && events.length() < 40) {
                val whole = it.getInt(3) == 1
                val moment = { at: Long ->
                    // Android keeps whole days in UTC.
                    Instant.ofEpochMilli(at).atZone(if (whole) ZoneOffset.UTC else zone).toLocalDateTime().let { time -> if (whole) "${time.toLocalDate()}" else "$time" }
                }
                events.put(
                    JSONObject().put("title", it.getString(0).orEmpty().take(200)).put("start", moment(it.getLong(1)))
                        .put("end", moment(it.getLong(2))).put("place", it.getString(4).orEmpty().take(200)),
                )
            }
        }
        // Invitations are written by other people.
        return JSONObject().put("events", events).put("outside", true)
    }

    companion object {
        private val NUMBER = Regex("[+*#]?[\\d\\- ()*#]{3,20}")
        private val MEDIA = mapOf(
            "play" to KeyEvent.KEYCODE_MEDIA_PLAY, "pause" to KeyEvent.KEYCODE_MEDIA_PAUSE, "next" to KeyEvent.KEYCODE_MEDIA_NEXT,
            "previous" to KeyEvent.KEYCODE_MEDIA_PREVIOUS, "up" to AudioManager.ADJUST_RAISE, "down" to AudioManager.ADJUST_LOWER,
        )

        /** WhatsApp needs the country. A number without one is Israeli. */
        fun international(number: String): String {
            val digits = number.filter(Char::isDigit)
            return when {
                number.trim().startsWith("+") -> digits
                digits.startsWith("00") -> digits.drop(2)
                digits.startsWith("0") -> "972" + digits.drop(1)
                else -> digits
            }
        }
    }
}
