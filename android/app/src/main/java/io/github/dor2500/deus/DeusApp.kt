package io.github.dor2500.deus

import android.app.Application
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.service.quicksettings.TileService
import org.json.JSONObject

/** Holds what lives as long as the app does. */
class DeusApp : Application() {
    val settings by lazy { Settings(this) }
    val memory by lazy { Memory(this) }
    val reminders by lazy { Reminders(this, memory).also { it.speak = { text -> stage != null && agent.announce(text) } } }
    val computer by lazy { Computer(settings) { page?.computerChanged() } }
    val agent: Agent by lazy { Agent(this, settings, memory, computer, tools, { page?.emit(it) }, { stage }) }
    private val tools by lazy { Tools(this, reminders) { stage } }

    /** The window, and the same window while the user can see it. */
    @Volatile var page: MainActivity? = null
    @Volatile var stage: MainActivity? = null
}

val Context.deus get() = applicationContext as DeusApp

/** A button in the quick settings that opens DEUS and listens. */
class TalkTile : TileService() {
    override fun onClick() {
        val intent = Intent(this, MainActivity::class.java).setAction(MainActivity.TALK).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(PendingIntent.getActivity(this, 0, intent, PendingIntent.FLAG_IMMUTABLE))
        } else {
            @Suppress("DEPRECATION", "StartActivityAndCollapseDeprecated")
            startActivityAndCollapse(intent)
        }
    }
}
