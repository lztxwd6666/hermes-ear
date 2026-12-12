package org.hermesear.app

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.compose.runtime.*
import okhttp3.*
import okio.ByteString.Companion.toByteString
import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.net.ssl.*

fun event(type: String, vararg args: Pair<String,Any>): JSONObject =
    JSONObject().put("type",type).also { json -> args.forEach { json.put(it.first,it.second) } }

private fun JSONArray.items() = List(length()) { getJSONObject(it) }
private fun key(): SecretKey {
    val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    (ks.getKey("ear", null) as? SecretKey)?.let { return it }
    return KeyGenerator.getInstance("AES","AndroidKeyStore").run {
        init(KeyGenParameterSpec.Builder("ear", KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes("GCM").setEncryptionPaddings("NoPadding").build())
        generateKey()
    }
}

private fun crypt(data: ByteArray, encrypt: Boolean): ByteArray {
    val c = Cipher.getInstance("AES/GCM/NoPadding")
    return if (encrypt) {
        c.init(Cipher.ENCRYPT_MODE, key())
        c.iv + c.doFinal(data)
    } else {
        c.init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,data,0,12))
        c.doFinal(data,12,data.size-12)
    }
}

private fun transport(pin: String): OkHttpClient {
    val builder = OkHttpClient.Builder().pingInterval(20,TimeUnit.SECONDS)
        .followRedirects(false).followSslRedirects(false)
    if (pin.isNotBlank()) {
        val expected = Base64.decode(pin,Base64.NO_WRAP)
        require(expected.size==32)
        // Only the exact paired certificate is trusted; keep OkHttp hostname checks.
        val trust = object: X509TrustManager {
            override fun checkServerTrusted(chain: Array<X509Certificate>,auth: String) {
                val cert=chain.firstOrNull() ?: throw CertificateException("Missing certificate")
                cert.checkValidity()
                if (!MessageDigest.isEqual(expected,MessageDigest.getInstance("SHA-256").digest(cert.encoded)))
                    throw CertificateException("Unpaired certificate")
            }
            override fun checkClientTrusted(chain: Array<X509Certificate>,auth: String) {
                throw CertificateException("Client trust not supported")
            }
            override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
        }
        val tls = SSLContext.getInstance("TLS").apply { init(null,arrayOf(trust),null) }
        builder.sslSocketFactory(tls.socketFactory,trust)
    }
    return builder.build()
}

object Wire {
    val ui=Handler(Looper.getMainLooper())
    var connected by mutableStateOf(false)
    var gateway by mutableStateOf(false)
    var paired by mutableStateOf(false)
    var address by mutableStateOf("")
    var listening by mutableStateOf(false)
    var route by mutableStateOf(0)
    var level by mutableFloatStateOf(0f)
    var partial by mutableStateOf("")
    var problem by mutableStateOf("")
    var consent by mutableStateOf(false)
    var enrolled by mutableStateOf(false)
    var notice by mutableStateOf("")
    var speaking by mutableStateOf(false)
    val lines=mutableStateListOf<JSONObject>()
    val jobs=mutableStateMapOf<String,JSONObject>()
    val prompts=mutableStateMapOf<String,JSONObject>()
    val proposals=mutableStateMapOf<String,String>()
    private var saved: String?=null
    @Volatile private var socket: WebSocket?=null
    private val outbox = linkedMapOf<String,JSONObject>()
    private var player: Player?=null
    private var pendingReading: JSONObject?=null
    private var nonce=""
    private var retries=0
    private var lastAudioId=""
    private var pendingCue=false
    private var continueAfterSpeech=false
    private var retry: Runnable?=null
    var hasOlder by mutableStateOf(false)

    fun init(context: Context) {
        if (player!=null) return
        player=Player(context.applicationContext)
        val settings=context.getSharedPreferences("ear",0)
        route=settings.getInt("route",0)
        settings.getString("pair",null)?.let {
            runCatching { pair(context,String(crypt(Base64.decode(it,Base64.NO_WRAP),false)),false) }
                .onFailure { problem="请重新扫描服务器二维码" }
        }
    }

    fun pair(context: Context, value: String, persist: Boolean=true) {
        val cfg=JSONObject(value)
        val url=URI(cfg.getString("url"))
        require(url.scheme=="wss" && url.host!=null && url.path=="/ear" && url.userInfo==null)
        require(cfg.getString("key").length>=32)
        require(cfg.optString("pin").isBlank() || Base64.decode(cfg.getString("pin"), Base64.NO_WRAP).size==32)
        if (persist) {
            val encoded=Base64.encodeToString(crypt(value.toByteArray(),true),Base64.NO_WRAP)
            context.getSharedPreferences("ear",0).edit().putString("pair",encoded).apply()
        }
        disconnect()
        saved=value
        address=url.host.orEmpty()
        paired=true
        connect()
    }

    fun disconnect() {
        retry?.let { ui.removeCallbacks(it) }
        saved=null
        paired=false
        val old=socket
        socket=null
        old?.cancel()
        connected=false
        gateway=false
        interrupt()
        lines.clear()
        jobs.clear()
        prompts.clear()
        proposals.clear()
        outbox.clear()
        pendingCue=false
        partial=""
        consent=false
        enrolled=false
        notice=""
        address=""
    }

    fun connect() {
        val value=saved ?: return
        val cfg=JSONObject(value)
        retry?.let { ui.removeCallbacks(it) }
        socket?.cancel()
        val req=Request.Builder().url(cfg.getString("url"))
            .header("Authorization","Bearer "+cfg.getString("key")).build()
        socket=transport(cfg.optString("pin")).newWebSocket(req,object: WebSocketListener() {
            override fun onMessage(webSocket: WebSocket,text: String) {
                ui.post {
                    if (socket===webSocket) runCatching { receive(JSONObject(text)) }
                        .onFailure { problem="消息格式不兼容，请检查插件版本" }
                }
            }
            override fun onClosing(webSocket: WebSocket,code: Int,reason: String) {
                webSocket.close(1000,null)
                lost(webSocket,code==4001)
            }
            override fun onFailure(webSocket: WebSocket,t: Throwable,response: Response?) {
                lost(webSocket,response?.code==403)
            }
        })
    }

    private fun lost(ws: WebSocket,terminal: Boolean)=ui.post {
        if (socket!==ws) return@post
        socket=null
        connected=false
        gateway=false
        partial=""
        interrupt()
        problem=if (terminal) "配对已失效或另一台设备已连接" else "网络中断，正在重连。断线期间的语音不会上传。"
        if (!terminal) {
            val later=Runnable { if (socket==null) connect() }
            retry=later
            ui.postDelayed(later, (1000L shl (retries++).coerceAtMost(4)))
        }
    }

    fun send(msg: JSONObject): Boolean = socket?.send(msg.toString())==true
    fun sendAudio(data: ByteArray): Boolean {
        val target=socket ?: return false
        return target.queueSize()<65536 && target.send(data.toByteString())
    }
    fun turn(text: String,mode: String="auto",job: String="") {
        if (text.isBlank()) return
        if (!connected || !gateway) { problem="请先连接 Hermes"; return }
        val id=UUID.randomUUID().toString()
        val msg=event("turn","id" to id,"text" to text,"mode" to mode,"job" to job)
        outbox[id]=msg
        send(msg)
    }
    fun interrupt() {
        if (speaking) send(event("interrupt"))
        player?.stop()
        pendingReading=null
        nonce=""
        speaking=false
        if (pendingCue) {
            pendingCue=false
            ui.postDelayed({cue()},250)
        }
    }
    fun speak(text: String, followup: Boolean=false) {
        if (text.isBlank() || !connected) return
        interrupt()
        if (!player!!.available(route)) {
            problem="请先连接耳机，或在设置中选择手机播放"
            return
        }
        nonce=UUID.randomUUID().toString()
        continueAfterSpeech=followup
        speaking=true
        if(!send(event("speak","id" to nonce,"text" to text))) speaking=false
    }
    private fun cue() {
        if (!connected || !listening) return
        if (speaking) pendingCue=true else if(player?.available(route)==true) player?.cue(route)
    }
    private fun receive(m: JSONObject) {
        val id=m.optString("id")
        when(m.getString("type")) {
            "hello" -> {
                require(m.getInt("version")==1)
                connected=true
                retries=0
                problem=""
                gateway=m.getBoolean("online")
                consent=m.getBoolean("ambient")
                enrolled=m.getBoolean("voiceprint")
                lines.clear()
                lines.addAll(m.getJSONArray("history").items())
                hasOlder=lines.size==80
                jobs.clear()
                m.getJSONArray("jobs").items().forEach { jobs[it.getString("id")]=it }
                prompts.clear()
                m.getJSONArray("approvals").items().forEach { prompts[it.getString("id")]=it }
                proposals.clear()
                val pending=m.getJSONObject("proposals")
                pending.keys().forEach { proposals[it]=pending.getString(it) }
                if (jobs.values.any { it.optInt("unread")==1 } || prompts.isNotEmpty()) cue()
                outbox.values.forEach { send(it) }
            }
            "gateway" -> gateway=m.getBoolean("online")
            "ack" -> outbox.remove(id)
            "partial" -> partial=m.optString("text")
            "reset" -> { lines.clear(); proposals.clear(); partial=""; hasOlder=false }
            "history" -> {
                val history=m.getJSONArray("history")
                val first=lines.firstOrNull()?.optLong("seq") ?: Long.MAX_VALUE
                val page=history.items().filter { it.getLong("seq")<first }
                hasOlder=history.length()==80
                if (page.isNotEmpty()) lines.addAll(0,page)
            }
            "line" -> {
                lines.add(m)
                if(m.has("proposal")) proposals[m.getString("proposal")]=m.getString("text")
                if(m.optBoolean("speak") && (listening || m.optBoolean("manual"))) {
                    speak(m.getString("text"),followup=true)
                    if(speaking) pendingReading=m.optJSONObject("reading")
                }
            }
            "task" -> {
                val job=m.getJSONObject("job")
                jobs[job.getString("id")]=job
                if(m.optBoolean("cue")) cue()
            }
            "approval" -> {prompts[id]=m; cue()}
            "closed" -> prompts.remove(id)
            "resolved" -> proposals.remove(id)
            "consent" -> consent=m.getBoolean("enabled")
            "hint" -> if(listening && !speaking && consent && route!=2) speak(m.getString("text"))
            "voiceprint" -> { enrolled=m.getBoolean("enabled"); notice=if(enrolled)"声纹已启用" else "声纹已删除" }
            "audio" -> if(id==nonce) {
                lastAudioId=id
                player?.enqueue(m.getInt("rate"),m.getString("pcm"),route)
            }
            "audio_end" -> if(id==nonce) {
                player?.finish { ok -> ui.post {
                    if(id==nonce) {
                        speaking=false
                        if(ok && lastAudioId==id && m.optBoolean("ok")) {
                            if(listening && continueAfterSpeech) send(event("played"))
                            pendingReading?.let {
                                send(event("heard","job" to it.getString("id"),"rev" to it.getInt("rev")))
                            }
                        } else problem="播报中断，结果仍在任务里"
                        pendingReading=null
                        if(pendingCue) {pendingCue=false;cue()}
                    }
                } }
            }
            "error" -> problem=m.getString("text")
        }
    }
}
