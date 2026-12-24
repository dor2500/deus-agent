package io.github.dor2500.deus

import android.annotation.SuppressLint
import android.os.Build
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URL
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager
import kotlin.concurrent.thread

/** What the pairing code on the computer's screen says. */
data class PairingCode(val hosts: List<String>, val port: Int, val fingerprint: String, val secret: String) {
    companion object {
        private val HOST = Regex("\\d{1,3}(?:\\.\\d{1,3}){3}")

        fun read(text: String): PairingCode? {
            val parts = text.trim().split("|")
            if (parts.size != 5 || parts[0] != "deus1") return null
            val hosts = parts[1].split(",").filter(HOST::matches)
            val port = parts[2].toIntOrNull()?.takeIf { it in 1..65535 } ?: return null
            if (hosts.isEmpty() || !parts[3].matches(Regex("[0-9a-f]{64}")) || parts[4].isEmpty()) return null
            return PairingCode(hosts, port, parts[3], parts[4])
        }
    }
}

/** The message is Hebrew and may be shown to the user. */
class DeusError(message: String, cause: Throwable? = null) : Exception(message, cause)

/** The computer did not get the request, so it is safe to do something else with it. */
class Unreachable(cause: Throwable? = null) : Exception(cause)

/** The paired computer, which answers with the accounts, the memory and the voice of DEUS there. */
class Computer(private val settings: Settings, private val onChange: () -> Unit) {
    data class Answer(val text: String, val expects: Boolean)

    @Volatile var online = false
        private set
    @Volatile var ready = true
        private set
    @Volatile var refused = false
        private set
    @Volatile private var asking: HttpURLConnection? = null
    @Volatile private var trusted: Pair<String, SSLContext>? = null

    val paired get() = settings.computer != null

    fun pair(code: PairingCode): String {
        val link = Settings.Link(code.hosts, code.port, code.fingerprint, "", "")
        val request = JSONObject().put("secret", code.secret).put("name", "${Build.MANUFACTURER} ${Build.MODEL}")
        for (host in nearest(code.hosts, code.port)) {
            val connection = try {
                open(link, host, "/pair", request)
            } catch (_: IOException) {
                continue
            }
            val answer = try {
                if (connection.responseCode != 200) throw DeusError("הקוד פג או שכבר השתמשו בו. צור קוד חדש במחשב.")
                read(connection)
            } catch (error: IOException) {
                throw DeusError("החיבור למחשב נקטע. נסה שוב.", error)
            } finally {
                connection.disconnect()
            }
            settings.computer = link.copy(hosts = listOf(host) + (code.hosts - host), key = answer.getString("key"), name = answer.optString("name"))
            update(answer)
            return answer.optString("name")
        }
        throw DeusError("לא מצאתי את המחשב. ודא ששניהם באותה רשת, ושחומת האש של המחשב מאשרת את דאוס.")
    }

    fun forget() {
        settings.computer = null
        online = false
        refused = false
        onChange()
    }

    /** Find out whether the computer can answer now. Blocks for up to a few seconds. */
    fun check() {
        val link = settings.computer ?: return
        val hosts = nearest(link.hosts, link.port).ifEmpty { listOfNotNull(search(link)) }
        for (host in hosts) {
            if (settings.computer?.key != link.key) return // Paired with another one meanwhile.
            settings.computer = link.copy(hosts = (listOf(host) + link.hosts).distinct().take(6))
            try {
                return update(post("/status", JSONObject()))
            } catch (_: Unreachable) {
                // Something else has this address now.
            } catch (_: Exception) {
                break
            }
        }
        lost()
    }

    /** The addresses that answer now, the fastest first. All are tried at the same time. */
    private fun nearest(hosts: List<String>, port: Int): List<String> {
        val found = LinkedBlockingQueue<String>()
        val tries = hosts.map { host ->
            thread {
                try {
                    Socket().use { it.connect(InetSocketAddress(host, port), 1500) }
                    found += host
                } catch (_: IOException) {
                }
            }
        }
        val first = found.poll(1700, TimeUnit.MILLISECONDS) ?: return emptyList()
        tries.forEach { it.join(50) }
        return listOf(first) + found
    }

    private fun update(status: JSONObject) {
        val changed = !online || refused || ready != status.optBoolean("ready", true)
        online = true
        refused = false
        ready = status.optBoolean("ready", true)
        if (changed) onChange()
    }

    private fun lost() {
        val changed = online
        online = false
        if (changed || refused) onChange()
    }

    /** Ask the whole network for the computer with this certificate, in case its address changed. */
    private fun search(link: Settings.Link): String? = try {
        DatagramSocket().use { socket ->
            socket.broadcast = true
            socket.soTimeout = 1200
            val question = "DEUS? ${link.fingerprint.take(16)}".toByteArray()
            socket.send(DatagramPacket(question, question.size, InetAddress.getByName("255.255.255.255"), link.port))
            val answer = DatagramPacket(ByteArray(64), 64)
            socket.receive(answer)
            // Whoever answers still has to show the certificate.
            answer.address.hostAddress.takeIf { String(answer.data, 0, answer.length) == "DEUS! ${link.fingerprint.take(16)}" }
        }
    } catch (_: IOException) {
        null
    }

    fun warm(tools: JSONArray) {
        try {
            post("/warm", JSONObject().put("tools", tools))
        } catch (_: Exception) {
        }
    }

    fun speak(text: String): ByteArray = connect("/speak", JSONObject().put("text", text), 25_000) { connection ->
        connection.inputStream.readBytes()
    }

    /**
     * Ask, run the phone's tools that the answer needs, and return the answer. Null when it was cancelled.
     * [onText] gets the beginning of the answer while the rest is still being written.
     */
    fun ask(text: String, spoken: Boolean, tools: JSONArray, onText: (String) -> Unit, run: (String, JSONObject) -> JSONObject): Answer? {
        val body = JSONObject().put("text", text).put("spoken", spoken).put("tools", tools)
        try {
            return connect("/ask", body, 15_000) { connection ->
                asking = connection
                for (line in connection.inputStream.bufferedReader().lineSequence()) {
                    val event = JSONObject(line)
                    when {
                        event.has("text") -> onText(event.getString("text"))
                        event.has("call") -> {
                            val result = run(event.getString("name"), event.getJSONObject("arguments"))
                            post("/result", JSONObject().put("call", event.getString("call")).put("value", result))
                        }
                        event.has("error") -> throw DeusError(event.getString("error"))
                        event.has("cancelled") -> return@connect null
                        event.has("answer") -> return@connect Answer(event.getString("answer"), event.optBoolean("expects"))
                    }
                }
                throw IOException("the answer ended early")
            }
        } catch (error: IOException) {
            throw DeusError("החיבור למחשב נקטע באמצע התשובה.", error)
        } finally {
            asking = null
        }
    }

    fun cancel() {
        val connection = asking ?: return
        try {
            post("/cancel", JSONObject())
        } catch (_: Exception) {
        }
        connection.disconnect()
    }

    private fun post(path: String, body: JSONObject): JSONObject = connect(path, body, 8_000, ::read)

    /** Throws [Unreachable] only when the request was never sent. */
    private fun <T> connect(path: String, body: JSONObject, patience: Int, use: (HttpURLConnection) -> T): T {
        val link = settings.computer ?: throw Unreachable()
        val connection = try {
            open(link, link.hosts[0], path, body)
        } catch (error: IOException) {
            throw Unreachable(error)
        }
        try {
            connection.readTimeout = patience
            when (connection.responseCode) {
                200 -> return use(connection)
                401 -> {
                    refused = true
                    online = false
                    onChange()
                    throw DeusError("המחשב כבר לא מכיר את הטלפון הזה. חבר אותו מחדש.")
                }
                else -> throw DeusError(message(connection) ?: "המחשב לא הצליח לטפל בבקשה.")
            }
        } finally {
            connection.disconnect()
        }
    }

    private fun message(connection: HttpURLConnection): String? = try {
        connection.errorStream?.use { JSONObject(String(it.readBytes())).optString("error") }
            ?.takeIf { it.any { letter -> letter in 'א'..'ת' } }
    } catch (_: JSONException) {
        null
    }

    private fun read(connection: HttpURLConnection) = try {
        JSONObject(String(connection.inputStream.use { it.readBytes() }))
    } catch (error: JSONException) {
        throw IOException(error)
    }

    private fun open(link: Settings.Link, host: String, path: String, body: JSONObject): HttpURLConnection {
        val data = body.toString().toByteArray()
        val connection = URL("https://$host:${link.port}$path").openConnection() as HttpsURLConnection
        connection.sslSocketFactory = context(link.fingerprint).socketFactory
        // The certificate is known by its fingerprint. Its name is the same on every computer.
        connection.setHostnameVerifier { _, _ -> true }
        connection.requestMethod = "POST"
        connection.connectTimeout = 2_000
        connection.readTimeout = 8_000
        connection.doOutput = true
        connection.useCaches = false
        connection.setRequestProperty("Content-Type", "application/json")
        if (link.key.isNotEmpty()) connection.setRequestProperty("Authorization", "Bearer ${link.key}")
        connection.setFixedLengthStreamingMode(data.size) // Also stops Android from sending a request twice.
        try {
            connection.connect()
        } catch (error: IOException) {
            connection.disconnect()
            throw error
        }
        connection.outputStream.use { it.write(data) }
        return connection
    }

    private fun context(fingerprint: String): SSLContext {
        trusted?.let { if (it.first == fingerprint) return it.second }
        return SSLContext.getInstance("TLS").apply { init(null, arrayOf(OnlyThisComputer(fingerprint)), null) }
            .also { trusted = fingerprint to it }
    }

    @SuppressLint("CustomX509TrustManager")
    private class OnlyThisComputer(private val fingerprint: String) : X509TrustManager {
        override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
            if (!MessageDigest.isEqual(sha256(chain[0].encoded).toByteArray(), fingerprint.toByteArray())) {
                throw CertificateException("another computer")
            }
        }

        override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) = throw CertificateException()

        override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
    }
}

fun sha256(data: ByteArray): String =
    MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }
