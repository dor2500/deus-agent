package io.github.dor2500.deus

import android.Manifest
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.util.Log
import org.json.JSONObject
import java.time.LocalDateTime
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.Future
import java.util.concurrent.LinkedBlockingQueue

/**
 * Runs a conversation turn: hear, think, speak.
 *
 * Every turn has a number. Starting or cancelling a turn changes the current number, and work that belongs to an older
 * one is discarded. The state changes only on the main thread.
 */
class Agent(
    private val context: Context, private val settings: Settings, private val memory: Memory, private val computer: Computer,
    private val tools: Tools, private val emit: (JSONObject) -> Unit, private val stage: () -> Stage?,
) {
    enum class State { IDLE, LISTENING, THINKING, SPEAKING, ALERT }

    var state = State.IDLE
        private set
    private var turn = 0
    private var expects = false // The computer asked for a yes or a no.
    private var after: (() -> Unit)? = null // What to do once the answer was spoken.
    @Volatile private var cancelling: Future<*>? = null
    private val main = Handler(Looper.getMainLooper())
    private val workers = Executors.newCachedThreadPool()
    private val ears = Ears(context)
    private val voice = Voice(context, settings, computer)

    // -- Turn bookkeeping ----------------------------------------------------

    private fun event(name: String, vararg values: Pair<String, Any>) =
        emit(JSONObject().put("name", name).put("turn", turn).apply { values.forEach { (key, value) -> put(key, value) } })

    private fun begin(next: State): Int {
        turn += 1
        after = null
        ears.stop()
        if (state == State.THINKING) cancelling = workers.submit(computer::cancel)
        enter(next)
        return turn
    }

    private fun enter(next: State) {
        state = next
        event("state", "state" to next.name.lowercase())
    }

    /** Do this on the main thread, if the turn is still current. */
    private fun during(number: Int, action: () -> Unit) = main.post { if (number == turn) action() }

    private fun notice(text: String, next: State = State.IDLE) {
        enter(next)
        event("notice", "text" to text)
    }

    private fun fail(number: Int, error: Exception) {
        if (error !is DeusError) Log.e("DEUS", "Turn failed", error)
        during(number) { notice((error as? DeusError)?.message ?: "אירעה תקלה פנימית.", State.ALERT) }
    }

    // -- Commands from the page ----------------------------------------------

    fun listen() {
        if (settings.muted) {
            begin(State.IDLE)
            return notice("המיקרופון מושתק. אפשר לכתוב לי, או להדליק אותו למטה.")
        }
        val number = begin(State.LISTENING)
        workers.execute {
            val allowed = stage()?.allow(Manifest.permission.RECORD_AUDIO) == true
            during(number) { if (allowed) hear(number) else notice("כדי לדבר איתי צריך לאשר את המיקרופון. אפשר גם לכתוב.") }
        }
    }

    private fun hear(number: Int) {
        getReady()
        ears.start(object : Ears.Listener {
            override fun level(value: Float) = event("mic_level", "level" to value.toDouble())
            override fun partly(text: String) = event("partly", "text" to text)
            override fun failed(message: String) {
                if (number == turn) notice(message, State.ALERT)
            }

            override fun heard(text: String) {
                if (number != turn) return
                if (text.isEmpty()) notice("לא שמעתי דבר.") else run(number, text, true)
            }
        })
    }

    /** A question is coming: let the computer start what takes time. */
    fun getReady() {
        if (computer.online) workers.execute { computer.warm(tools.describe()) }
    }

    fun finishListening() {
        if (state == State.LISTENING) ears.finish()
    }

    fun ask(text: String) {
        val words = text.trim().take(8000)
        if (words.isNotEmpty()) run(begin(State.THINKING), words, false)
    }

    fun cancel() {
        begin(State.IDLE)
    }

    fun speechFinished(number: Int) {
        if (number != turn || state != State.SPEAKING) return
        val next = after
        after = null
        enter(State.IDLE)
        when {
            next != null -> next()
            (expects || settings.continuous) && !settings.muted && stage() != null -> listen()
        }
    }

    /** Say a reminder. False when DEUS is busy or not on the screen. */
    fun announce(text: String): Boolean {
        if (stage() == null || state !in listOf(State.IDLE, State.ALERT)) return false
        val number = begin(State.THINKING)
        event("wake")
        event("message", "role" to "assistant", "text" to text)
        workers.execute { speak(number, listOf(text)) }
        return true
    }

    // -- Worker --------------------------------------------------------------

    private class Reply(val text: String, val expects: Boolean = false, val after: (() -> Unit)? = null)

    private fun run(number: Int, text: String, spoken: Boolean) {
        if (state != State.THINKING) enter(State.THINKING)
        event("message", "role" to "user", "text" to text)
        val waiting = expects
        expects = false
        workers.execute {
            val speech = Speaker(number)
            try {
                val reply = reply(text, spoken, waiting, speech::hear)
                if (reply == null) {
                    during(number) { enter(State.IDLE) }
                    return@execute
                }
                during(number) {
                    memory.add("user", text)
                    memory.add("assistant", reply.text)
                    expects = reply.expects
                    after = reply.after
                    event("message", "role" to "assistant", "text" to reply.text)
                }
                try {
                    speech.finish(reply.text)
                } catch (problem: NoVoice) {
                    during(number) { silently(reply, problem) }
                }
            } catch (error: Exception) {
                fail(number, error)
            } finally {
                speech.close()
            }
        }
    }

    /** Show an answer that has no voice, and carry on as if it was spoken. */
    private fun silently(reply: Reply, problem: NoVoice) {
        notice("${reply.text}\n(${problem.message})")
        reply.after?.let { main.postDelayed(it, 1500) }
    }

    private fun reply(text: String, spoken: Boolean, waiting: Boolean, onText: (String) -> Unit): Reply? {
        // A yes or a no belongs to whoever asked.
        if (!waiting) quick(text)?.let { return Reply(it) }
        if (computer.paired) {
            if (!computer.online) computer.check()
            if (computer.online) {
                cancelling?.get() // Otherwise the computer would drop this question instead of the last one.
                tools.selfie = SELFIE.containsMatchIn(text)
                for (attempt in 1..2) {
                    if (!computer.online) break
                    try {
                        val answer = computer.ask(text, spoken, tools.describe(), onText, tools::run) ?: return null
                        return Reply(answer.text, answer.expects)
                    } catch (_: Unreachable) {
                        computer.check() // Perhaps it only has a new address.
                    }
                }
            }
            if (computer.refused) throw DeusError("המחשב כבר לא מכיר את הטלפון הזה. חבר אותו מחדש בהגדרות.")
        }
        return handOff(text)
    }

    /** Simple requests, which the phone does alone. */
    private fun quick(text: String): String? = when (val command = Shortcuts.find(text, LocalDateTime.now(), tools::hasApp)) {
        null -> null
        is Command.Say -> command.text
        is Command.Run -> {
            val result = tools.run(command.tool, JSONObject(command.arguments))
            when {
                !result.has("error") -> if (command.tool == "phone_battery") battery(result) else command.said
                // The AI may understand better who or what was meant.
                computer.online -> null
                else -> PROBLEMS[result.getString("error")] ?: "לא הצלחתי לבצע את זה."
            }
        }
    }

    private fun battery(status: JSONObject): String {
        val percent = status.getInt("battery_percent").coerceIn(0, 100)
        return "הסוללה על ${Numbers.say(percent)} אחוז${if (status.getBoolean("charging")) ", והטלפון נטען" else ""}."
    }

    /** Without the computer, the question goes to an AI app where the user is already signed in. */
    private fun handOff(text: String): Reply {
        val why = if (computer.paired) "המחשב לא זמין" else "עוד לא חיברת אותי למחשב"
        val apps = assistants()
        val chosen = if (settings.handoff == "auto") apps.keys.firstOrNull() else settings.handoff.takeIf(apps::containsKey)
            ?: return Reply("$why, ולכן אני יכול כרגע רק לבצע פקודות פשוטות בטלפון.")
        if (chosen == null) return Reply("$why, ולכן אני יכול כרגע רק לבצע פקודות פשוטות בטלפון.")
        return Reply("$why. מעביר את השאלה ל-${apps[chosen]}.", after = {
            stage()?.start(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text).setPackage(chosen))
        })
    }

    /** The installed AI apps that take a question from another app: package and name. */
    fun assistants(): Map<String, String> {
        val open = context.packageManager.queryIntentActivities(Intent(Intent.ACTION_SEND).setType("text/plain"), 0).map { it.activityInfo.packageName }.toSet()
        return ASSISTANTS.filterKeys(open::contains)
    }

    private fun speak(number: Int, sentences: List<String>) {
        val speech = Speaker(number)
        try {
            speech.finish(sentences.joinToString("\n"))
        } catch (_: NoVoice) {
            during(number) { notice(sentences.joinToString(" ")) }
        } catch (error: Exception) {
            fail(number, error)
        } finally {
            speech.close()
        }
    }

    /** Speaks one answer. Sentences are prepared in parallel and delivered in order, the first ones before the rest exists. */
    private inner class Speaker(private val number: Int) {
        private inner class Part(val text: String, val sound: Future<ByteArray>, val last: Boolean)

        private val pool = Executors.newFixedThreadPool(2)
        private val parts = LinkedBlockingQueue<Part>()
        private var count = 0
        private var delivery: Future<*>? = null

        /** The answer so far. Its last sentence may still grow, so it waits. */
        fun hear(text: String) = add(Sentences.split(text).drop(count).dropLast(1), false)

        fun finish(text: String) {
            val sentences = Sentences.split(text)
            if (sentences.isEmpty()) return during(number) { enter(State.IDLE) }.let { }
            add(sentences.drop(count).ifEmpty { sentences.takeLast(1) }, true)
            try {
                delivery?.get()
            } catch (error: java.util.concurrent.ExecutionException) {
                throw error.cause as? Exception ?: error
            }
        }

        private fun add(sentences: List<String>, ends: Boolean) {
            sentences.forEachIndexed { index, sentence ->
                parts += Part(sentence, pool.submit(Callable { voice.synthesize(sentence) }), ends && index == sentences.lastIndex)
            }
            count += sentences.size
            if (delivery == null && sentences.isNotEmpty()) delivery = workers.submit(::deliver)
        }

        private fun deliver() {
            while (true) {
                val part = parts.take()
                val sound = try {
                    part.sound.get()
                } catch (error: java.util.concurrent.ExecutionException) {
                    throw error.cause as? Exception ?: error
                }
                val data = Base64.encodeToString(sound, Base64.NO_WRAP)
                during(number) {
                    if (state != State.SPEAKING) enter(State.SPEAKING)
                    event("speech", "audio" to data, "text" to part.text, "last" to part.last)
                }
                if (part.last) return
            }
        }

        fun close() {
            pool.shutdownNow()
            delivery?.cancel(true)
        }
    }

    private companion object {
        val SELFIE = Regex("אותי|אני נרא|אני לובש|עלי")
        val ASSISTANTS = linkedMapOf(
            "com.anthropic.claude" to "Claude", "com.google.android.apps.bard" to "Gemini", "com.openai.chatgpt" to "ChatGPT",
        )
        val PROBLEMS = mapOf(
            "no such contact" to "לא מצאתי איש קשר כזה.",
            "the user did not allow contacts" to "כדי לחייג לפי שם צריך לאשר גישה לאנשי הקשר.",
            "several contacts fit, ask which one" to "יש כמה אנשי קשר מתאימים. אמור את השם המלא.",
            "no app on this phone can do that" to "אין בטלפון אפליקציה שיכולה לעשות את זה.",
            "this phone has no flashlight" to "אין לטלפון הזה פנס.",
        )
    }
}
