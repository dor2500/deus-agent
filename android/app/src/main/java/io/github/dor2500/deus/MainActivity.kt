package io.github.dor2500.deus

import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.Network
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewCompat
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.CompletableFuture
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException

/** The window: a page with the eye, and the connection between the page and the rest of the app. */
class MainActivity : ComponentActivity(), Stage {
    private lateinit var web: WebView
    private val main = Handler(Looper.getMainLooper())
    private val worker = Executors.newScheduledThreadPool(2)
    private val watcher = Executors.newSingleThreadExecutor()
    private var checks: ScheduledFuture<*>? = null
    private var proxy: JavaScriptReplyProxy? = null
    private var pageReady = false
    private var talkWhenReady = false

    private val permissionLock = Any()
    private var permission: CompletableFuture<Boolean>? = null
    private val askPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { permission?.complete(it) }
    private var scan: ((String?) -> Unit)? = null
    private val scanner = registerForActivityResult(ScanContract()) { scan?.invoke(it.contents); scan = null }

    @Volatile private var picture: CompletableFuture<JSONObject>? = null
    private var pictureNumber = 0

    // -- Window ----------------------------------------------------------------

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(state: Bundle?) {
        enableEdgeToEdge(SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT))
        super.onCreate(state)
        volumeControlStream = AudioManager.STREAM_MUSIC
        web = WebView(this).apply {
            setBackgroundColor(BACKGROUND)
            isVerticalScrollBarEnabled = false
            settings.javaScriptEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.textZoom = 100
            webViewClient = OwnFiles()
            webChromeClient = CameraOnly()
        }
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        WebViewCompat.addWebMessageListener(web, "deusBridge", setOf(ORIGIN)) { _, message, _, mainFrame, reply ->
            if (mainFrame) message.data?.let { receive(JSONObject(it), reply) }
        }
        val frame = FrameLayout(this).apply {
            setBackgroundColor(BACKGROUND)
            addView(web)
        }
        setContentView(frame)
        ViewCompat.setOnApplyWindowInsetsListener(frame) { view, insets ->
            val space = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            view.setPadding(space.left, space.top, space.right, space.bottom)
            WindowInsetsCompat.CONSUMED
        }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() = web.evaluateJavascript("window.deus?.back() ?? false") { if (it != "true") moveTaskToBack(true) }
        })
        deus.page = this
        talkWhenReady = state == null && isTalk(intent)
        web.loadUrl("$ORIGIN/ui/index.html")
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (isTalk(intent)) {
            if (pageReady) talk() else talkWhenReady = true
        }
    }

    private fun isTalk(intent: Intent) = intent.action == TALK || intent.action == Intent.ACTION_ASSIST

    private fun talk() {
        if (deus.settings.terms == terms() && deus.agent.state != Agent.State.LISTENING) deus.agent.listen()
    }

    override fun onStart() {
        super.onStart()
        deus.stage = this
        checks = worker.scheduleWithFixedDelay({ if (deus.settings.terms == terms()) deus.computer.check() }, 0, 20, TimeUnit.SECONDS)
        getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(networks)
    }

    override fun onStop() {
        deus.stage = null
        checks?.cancel(false)
        getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(networks)
        // The microphone belongs to whoever is on the screen now. An answer may go on.
        if (deus.agent.state == Agent.State.LISTENING) deus.agent.cancel()
        super.onStop()
    }

    override fun onDestroy() {
        if (deus.page === this) {
            deus.page = null
            deus.agent.cancel()
        }
        permission?.complete(false)
        worker.shutdownNow()
        watcher.shutdownNow()
        web.destroy()
        super.onDestroy()
    }

    private val networks = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            if (!worker.isShutdown) worker.execute { if (deus.settings.terms == terms()) deus.computer.check() }
        }
    }

    /** Shows only the files inside the app. */
    private inner class OwnFiles : WebViewClient() {
        private val files = WebViewAssetLoader.Builder().addPathHandler("/", WebViewAssetLoader.AssetsPathHandler(this@MainActivity)).build()

        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
            files.shouldInterceptRequest(request.url)

        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
    }

    /** The page may use the camera only while DEUS asked it for a picture. */
    private inner class CameraOnly : WebChromeClient() {
        override fun onPermissionRequest(request: PermissionRequest) {
            val video = PermissionRequest.RESOURCE_VIDEO_CAPTURE
            if (picture != null && request.origin.toString().trimEnd('/') == ORIGIN && request.resources.contentEquals(arrayOf(video))) {
                request.grant(arrayOf(video))
            } else {
                request.deny()
            }
        }
    }

    // -- Page ------------------------------------------------------------------

    fun emit(event: JSONObject) = runOnUiThread { proxy?.postMessage(JSONObject().put("event", event).toString()) }

    fun computerChanged() = emit(computerState().put("name", "computer"))

    private fun computerState(): JSONObject = deus.computer.run {
        JSONObject().put("paired", paired).put("online", online).put("ready", ready).put("refused", refused)
            .put("title", deus.settings.computer?.name.orEmpty())
    }

    private fun receive(message: JSONObject, reply: JavaScriptReplyProxy) {
        proxy = reply
        val number = message.getInt("id")
        val arguments = message.getJSONArray("arguments")
        val answer = { value: Any? -> runOnUiThread { reply.postMessage(JSONObject().put("id", number).put("value", value ?: JSONObject.NULL).toString()) } }
        // Before the terms are accepted, the page can only show them.
        if (deus.settings.terms != terms() && message.getString("name") !in listOf("ready", "accept_terms", "close")) return answer(null)
        when (message.getString("name")) {
            "ready" -> {
                deus.memory.dropOlder(deus.settings.keepDays)
                answer(JSONObject().put("settings", pageSettings()).put("history", deus.memory.recent(200)))
                pageReady = true
                if (talkWhenReady) talk()
                talkWhenReady = false
            }
            "accept_terms" -> {
                deus.settings.terms = terms()
                answer(null)
            }
            "listen" -> answer(deus.agent.listen().let { null })
            "finish_listening" -> answer(deus.agent.finishListening().let { null })
            "ask" -> answer(deus.agent.ask(arguments.getString(0)).let { null })
            "get_ready" -> answer(deus.agent.getReady().let { null })
            "cancel" -> answer(deus.agent.cancel().let { null })
            "speech_finished" -> answer(deus.agent.speechFinished(arguments.getInt(0)).let { null })
            "get_settings" -> answer(pageSettings())
            "save_settings" -> {
                deus.settings.update(arguments.getJSONObject(0))
                deus.memory.dropOlder(deus.settings.keepDays)
                if (deus.settings.muted && deus.agent.state == Agent.State.LISTENING) deus.agent.cancel()
                answer(pageSettings())
            }
            "delete_reminder" -> {
                deus.reminders.cancel(arguments.getLong(0))
                answer(null)
            }
            "clear_history" -> answer(deus.memory.clear().let { null })
            "scan_code" -> {
                scan = { text -> if (text == null) answer(JSONObject().put("cancelled", true)) else connect(text, answer) }
                scanner.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE).setPrompt("סרוק את הקוד שמוצג בדאוס שבמחשב").setBeepEnabled(false).setOrientationLocked(false))
            }
            "pair" -> connect(arguments.getString(0), answer)
            "forget_computer" -> {
                deus.computer.forget()
                answer(pageSettings())
            }
            "camera_picture" -> {
                if (arguments.getInt(0) == pictureNumber) picture?.complete(arguments.getJSONObject(1))
                answer(null)
            }
            "erase_everything" -> {
                deus.agent.cancel()
                deus.memory.erase()
                deus.reminders.schedule()
                deus.computer.forget()
                deus.settings.erase()
                cacheDir.listFiles()?.forEach { it.delete() }
                finishAndRemoveTask()
            }
            "close" -> finishAndRemoveTask()
            else -> answer(null)
        }
    }

    private fun connect(text: String, answer: (Any?) -> Unit) {
        val code = PairingCode.read(text) ?: return answer(JSONObject().put("error", "זה לא קוד חיבור של דאוס."))
        worker.execute {
            answer(
                try {
                    JSONObject().put("title", deus.computer.pair(code))
                } catch (error: Exception) {
                    JSONObject().put("error", (error as? DeusError)?.message ?: "החיבור נכשל. נסה שוב.")
                },
            )
        }
    }

    private fun pageSettings(): JSONObject = deus.settings.toJson()
        .put("computer", computerState())
        .put("reminders", JSONArray(deus.memory.reminders().map { JSONObject().put("id", it.id).put("text", it.text).put("at", it.at).put("repeat", it.repeat) }))
        .put("assistants", JSONArray(deus.agent.assistants().map { (id, name) -> JSONObject().put("id", id).put("title", name) }))
        .put("messages", deus.memory.count())
        .put("version", BuildConfig.VERSION_NAME)
        .put("terms_accepted", deus.settings.terms == terms())

    /** The date of the bundled text. A new date asks the user again. */
    private fun terms() = termsVersion

    private val termsVersion by lazy {
        val text = assets.open("assets/terms.txt").use { String(it.readBytes()) }
        Regex("\\d{4}-\\d{2}-\\d{2}").find(text)!!.value
    }

    // -- What the tools need. Called from worker threads. ------------------------

    override fun allow(permission: String): Boolean {
        if (ContextCompat.checkSelfPermission(this, permission) == PackageManager.PERMISSION_GRANTED) return true
        synchronized(permissionLock) {
            val answer = CompletableFuture<Boolean>()
            main.post {
                this.permission = answer
                askPermission.launch(permission)
            }
            return try {
                answer.get(60, TimeUnit.SECONDS)
            } catch (_: TimeoutException) {
                false
            }
        }
    }

    override fun start(intent: Intent) = startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))

    override fun picture(front: Boolean): String {
        val answer = CompletableFuture<JSONObject>()
        try {
            main.post {
                picture = answer
                emit(JSONObject().put("name", "camera").put("id", ++pictureNumber).put("front", front))
            }
            val result = answer.get(20, TimeUnit.SECONDS)
            return result.optString("data").ifEmpty { throw IllegalStateException(result.optString("problem", "the camera sent no picture")) }
        } catch (_: TimeoutException) {
            throw IllegalStateException("the camera did not answer")
        } finally {
            picture = null
        }
    }

    companion object {
        const val TALK = "io.github.dor2500.deus.TALK"
        private const val ORIGIN = "https://appassets.androidplatform.net"
        private const val BACKGROUND = 0xFF03080C.toInt()
    }
}
