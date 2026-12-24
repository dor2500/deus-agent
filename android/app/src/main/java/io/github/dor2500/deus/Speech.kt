package io.github.dor2500.deus

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.io.File
import java.util.Locale
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Hears one request through the phone's own speech recognition. Used only from the main thread. */
class Ears(private val context: Context) {
    interface Listener {
        fun level(value: Float)
        fun partly(text: String)

        /** An empty text means that nobody spoke. */
        fun heard(text: String)
        fun failed(message: String)
    }

    private var recognizer: SpeechRecognizer? = null

    fun start(listener: Listener) {
        stop()
        if (!SpeechRecognizer.isRecognitionAvailable(context)) {
            return listener.failed("אין בטלפון זיהוי דיבור. התקן את אפליקציית Google, או כתוב לי.")
        }
        val current = SpeechRecognizer.createSpeechRecognizer(context)
        recognizer = current
        current.setRecognitionListener(object : RecognitionListener {
            private fun finish(use: () -> Unit) {
                if (recognizer !== current) return
                stop()
                use()
            }

            override fun onRmsChanged(rms: Float) {
                if (recognizer === current) listener.level(((rms + 2) / 12).coerceIn(0f, 1f))
            }

            override fun onPartialResults(results: Bundle) {
                if (recognizer === current) listener.partly(first(results))
            }

            override fun onResults(results: Bundle) = finish { listener.heard(first(results)) }

            override fun onError(error: Int) = finish {
                when (error) {
                    SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> listener.heard("")
                    SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> listener.failed("אין לי הרשאה למיקרופון.")
                    SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> listener.failed("זיהוי הדיבור צריך אינטרנט. אפשר לכתוב לי.")
                    LANGUAGE_NOT_SUPPORTED, LANGUAGE_UNAVAILABLE -> listener.failed("זיהוי הדיבור בטלפון לא תומך בעברית. עדכן את אפליקציית Google.")
                    else -> listener.failed("זיהוי הדיבור לא זמין כרגע. נסה שוב.")
                }
            }

            private fun first(results: Bundle) =
                results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty().trim()

            override fun onReadyForSpeech(params: Bundle?) = Unit
            override fun onBeginningOfSpeech() = Unit
            override fun onBufferReceived(buffer: ByteArray?) = Unit
            override fun onEndOfSpeech() = Unit
            override fun onEvent(type: Int, params: Bundle?) = Unit
        })
        current.startListening(
            Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "he-IL")
                .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true),
        )
    }

    /** The user is done talking. What was said still arrives. */
    fun finish() {
        recognizer?.stopListening()
    }

    /** Drop whatever is being heard. */
    fun stop() {
        recognizer?.destroy()
        recognizer = null
    }

    private companion object {
        const val LANGUAGE_NOT_SUPPORTED = 12
        const val LANGUAGE_UNAVAILABLE = 13
    }
}

/** The answer exists, but cannot be spoken. */
class NoVoice(message: String) : Exception(message)

/** Turns sentences into sound: with the voice of DEUS on the computer, or with the phone's Hebrew voice. */
class Voice(private val context: Context, private val settings: Settings, private val computer: Computer) {
    private val waiting = ConcurrentHashMap<String, Pair<CountDownLatch, BooleanArray>>()
    private val started = CountDownLatch(1)
    @Volatile private var engine: TextToSpeech? = null
    private val opening: TextToSpeech = TextToSpeech(context) { status ->
        if (status == TextToSpeech.SUCCESS) engine = prepare()
        started.countDown()
    }

    private fun prepare(): TextToSpeech? {
        // Android's older name for Hebrew is "iw", which Locale handles.
        if (opening.setLanguage(Locale.forLanguageTag("he-IL")) < TextToSpeech.LANG_AVAILABLE) return null
        opening.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            private fun end(id: String, good: Boolean) {
                waiting.remove(id)?.let { (done, result) ->
                    result[0] = good
                    done.countDown()
                }
            }

            override fun onStart(id: String) = Unit
            override fun onDone(id: String) = end(id, true)
            @Deprecated("Deprecated in Java")
            override fun onError(id: String) = end(id, false)
            override fun onError(id: String, code: Int) = end(id, false)
        })
        return opening
    }

    /** Returns an audio file. Call from a worker thread. */
    fun synthesize(text: String): ByteArray {
        if (settings.speaker == "computer" && computer.online) {
            try {
                return computer.speak(text)
            } catch (_: Exception) {
                // The phone's voice is better than silence.
            }
        }
        return onPhone(text)
    }

    private fun onPhone(text: String): ByteArray {
        started.await(6, TimeUnit.SECONDS)
        val voice = engine ?: throw NoVoice("אין בטלפון קול עברי. אפשר להתקין אותו בהגדרות הטלפון, תחת המרת טקסט לדיבור.")
        val id = UUID.randomUUID().toString()
        val file = File(context.cacheDir, "$id.wav")
        val done = CountDownLatch(1)
        val result = BooleanArray(1)
        waiting[id] = done to result
        try {
            synchronized(this) {
                voice.setPitch(0.72f) // Closer to the voice of DEUS.
                voice.setSpeechRate(1 + settings.rate / 100f)
                voice.synthesizeToFile(text, Bundle(), file, id)
            }
            if (!done.await(20, TimeUnit.SECONDS) || !result[0]) throw NoVoice("הקול של הטלפון לא זמין כרגע.")
            return file.readBytes()
        } finally {
            waiting.remove(id)
            file.delete()
        }
    }
}
