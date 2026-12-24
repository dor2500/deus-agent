package io.github.dor2500.deus

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** The settings of the app. The key of the computer is encrypted with a key that never leaves the phone's hardware. */
class Settings(context: Context) {
    data class Link(val hosts: List<String>, val port: Int, val fingerprint: String, val key: String, val name: String)

    private val store = context.getSharedPreferences("deus", Context.MODE_PRIVATE)

    var terms: String
        get() = store.getString("terms", "")!!
        set(value) = store.edit().putString("terms", value).apply()

    val muted get() = store.getBoolean("muted", false)
    val metallic get() = store.getBoolean("metallic", false)
    val continuous get() = store.getBoolean("continuous", false)
    val rate get() = store.getInt("rate", 0)
    val keepDays get() = store.getInt("keep_days", 0)

    /** "computer" is the voice of DEUS while the computer is there, "phone" is always the phone's voice. */
    val speaker: String get() = store.getString("speaker", "computer")!!

    /** The app that gets questions while the computer is away: a package name, "none", or "auto". */
    val handoff: String get() = store.getString("handoff", "auto")!!

    @get:Synchronized @set:Synchronized
    var computer: Link? = read()
        set(value) {
            field = value
            val text = value?.let {
                JSONObject().put("hosts", JSONArray(it.hosts)).put("port", it.port).put("fingerprint", it.fingerprint)
                    .put("key", Safe.lock(it.key)).put("name", it.name).toString()
            }
            store.edit().putString("computer", text).apply()
        }

    private fun read(): Link? = try {
        store.getString("computer", null)?.let(::JSONObject)?.run {
            val hosts = getJSONArray("hosts")
            Link(List(hosts.length(), hosts::getString), getInt("port"), getString("fingerprint"), Safe.open(getString("key")), getString("name"))
        }
    } catch (_: GeneralSecurityException) {
        null // The phone lost its key, for example after a repair. It has to be paired again.
    }

    /** Take the known settings from the page, and only with fitting values. */
    fun update(changes: JSONObject) {
        val edit = store.edit()
        for (name in listOf("muted", "metallic", "continuous")) (changes.opt(name) as? Boolean)?.let { edit.putBoolean(name, it) }
        (changes.opt("rate") as? Number)?.let { edit.putInt("rate", it.toInt().coerceIn(-30, 30)) }
        (changes.opt("keep_days") as? Number)?.toInt()?.takeIf { it in listOf(0, 1, 7, 30) }?.let { edit.putInt("keep_days", it) }
        (changes.opt("speaker") as? String)?.takeIf { it in listOf("computer", "phone") }?.let { edit.putString("speaker", it) }
        (changes.opt("handoff") as? String)?.let { edit.putString("handoff", it) }
        edit.apply()
    }

    fun toJson(): JSONObject = JSONObject().put("muted", muted).put("metallic", metallic).put("continuous", continuous)
        .put("rate", rate).put("keep_days", keepDays).put("speaker", speaker).put("handoff", handoff)

    fun erase() {
        computer = null
        store.edit().clear().commit()
        Safe.erase()
    }
}

private object Safe {
    private const val NAME = "deus"
    private const val WAY = "AES/GCM/NoPadding"
    private val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun key(): SecretKey = keys.getKey(NAME, null) as SecretKey? ?: KeyGenerator
        .getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(
                KeyGenParameterSpec.Builder(NAME, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build(),
            )
            generateKey()
        }

    fun lock(text: String): String {
        val cipher = Cipher.getInstance(WAY).apply { init(Cipher.ENCRYPT_MODE, key()) }
        return Base64.encodeToString(cipher.iv + cipher.doFinal(text.toByteArray()), Base64.NO_WRAP)
    }

    fun open(text: String): String {
        val data = Base64.decode(text, Base64.NO_WRAP)
        val cipher = Cipher.getInstance(WAY).apply { init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, data, 0, 12)) }
        return String(cipher.doFinal(data, 12, data.size - 12))
    }

    fun erase() = keys.deleteEntry(NAME)
}
