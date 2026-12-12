package org.hermesear.app

import android.annotation.SuppressLint
import android.content.Context
import android.media.*
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.util.Base64
import com.k2fsa.sherpa.onnx.*
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicLong
import kotlin.math.*

internal fun AudioDeviceInfo.headset() = type==AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
    type==AudioDeviceInfo.TYPE_BLE_HEADSET || type==AudioDeviceInfo.TYPE_BLUETOOTH_A2DP ||
    type==AudioDeviceInfo.TYPE_WIRED_HEADSET || type==AudioDeviceInfo.TYPE_WIRED_HEADPHONES ||
    type==AudioDeviceInfo.TYPE_USB_HEADSET

private fun AudioManager.output(route: Int): AudioDeviceInfo? {
    val devices=getDevices(AudioManager.GET_DEVICES_OUTPUTS)
    if (route==2) return devices.firstOrNull { it.type==AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
    return communicationDevice?.takeIf { route==0 && it.headset() }
        ?: devices.firstOrNull { it.headset() && (route==0 || it.type!=AudioDeviceInfo.TYPE_BLUETOOTH_SCO) }
}

class Player(context: Context) {
    private val audio=context.getSystemService(AudioManager::class.java)
    private val executor=Executors.newSingleThreadExecutor()
    private val epoch=AtomicLong()
    @Volatile private var current: AudioTrack?=null
    private var failed=false

    fun available(route:Int)=audio.output(route)!=null && audio.mode!=AudioManager.MODE_IN_CALL
    fun stop() {
        epoch.incrementAndGet()
        runCatching { current?.pause(); current?.flush() }
        executor.execute { failed=false }
    }
    fun finish(callback:(Boolean)->Unit) {
        val turn=epoch.get()
        executor.execute { callback(epoch.get()==turn && !failed) }
    }
    fun cue(route:Int) {
        val bytes=ByteBuffer.allocate(4800).order(ByteOrder.LITTLE_ENDIAN)
        repeat(2400) {
            val t=it/16000.0
            bytes.putShort((2800*sin(2*PI*880*t)*sin(PI*it/2400.0)).toInt().toShort())
        }
        enqueue(16000,Base64.encodeToString(bytes.array(),Base64.NO_WRAP),route)
    }
    fun enqueue(rate:Int,content:String,route:Int) {
        val turn=epoch.get()
        executor.execute {
            if(epoch.get()!=turn) return@execute
            runCatching {
                val target=audio.output(route) ?: error("output removed")
                val bytes=Base64.decode(content,Base64.NO_WRAP)
                val track=AudioTrack.Builder()
                    .setAudioAttributes(AudioAttributes.Builder().setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .setUsage(if(route==0) AudioAttributes.USAGE_VOICE_COMMUNICATION else AudioAttributes.USAGE_MEDIA).build())
                    .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setSampleRate(rate).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                    .setBufferSizeInBytes(max(rate/4, AudioTrack.getMinBufferSize(rate,AudioFormat.CHANNEL_OUT_MONO,AudioFormat.ENCODING_PCM_16BIT)))
                    .build()
                try {
                    current=track
                    check(track.setPreferredDevice(target))
                    check(available(route) && epoch.get()==turn)
                    track.play()
                    var position=0
                    while (position<bytes.size && epoch.get()==turn) {
                        check(available(route))
                        if (route!=2 && track.routedDevice?.headset()==false) error("route changed")
                        val n=track.write(bytes,position,min(2048,bytes.size-position))
                        if (n<=0) error("audio stalled")
                        position+=n
                    }
                    val until=android.os.SystemClock.elapsedRealtime()+1500
                    while(epoch.get()==turn && track.playbackHeadPosition*2<position) {
                        check(android.os.SystemClock.elapsedRealtime()<until)
                        Thread.sleep(10)
                    }
                } finally { current=null; track.release() }
            }.onFailure { failed=true }
        }
    }
}

/** Use the Android Opus encoder, falling back to signed PCM on devices without one. */
private class Uplink {
    private var encoder: MediaCodec?=null
    private var frame=0L
    private val info=MediaCodec.BufferInfo()
    init {
        runCatching {
            encoder=MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_OPUS)
            val format=MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_OPUS,16000,1)
            format.setInteger(MediaFormat.KEY_BIT_RATE,24000)
            encoder!!.configure(format,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE)
            encoder!!.start()
        }.onFailure { close() }
    }
    fun close() { runCatching { encoder?.release() }; encoder=null }
    fun start() { Wire.send(event("begin","codec" to if(encoder==null)"pcm" else "opus")) }
    fun write(data:ShortArray) {
        val codec=encoder
        if(codec==null) {
            val buffer=ByteBuffer.allocate(640).order(ByteOrder.LITTLE_ENDIAN)
            buffer.asShortBuffer().put(data)
            check(Wire.sendAudio(buffer.array()))
            return
        }
        val ix=codec.dequeueInputBuffer(20000)
        check(ix>=0)
        codec.getInputBuffer(ix)!!.apply { clear(); order(ByteOrder.LITTLE_ENDIAN); asShortBuffer().put(data) }
        codec.queueInputBuffer(ix,0,640,frame++*20000,0)
        drain(0)
    }
    fun drain(wait:Long) {
        val codec=encoder ?: return
        while(true) {
            val index=codec.dequeueOutputBuffer(info,wait)
            if(index==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) continue
            if(index<0) break
            try {
                if(info.size>0 && (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0) {
                    val data=ByteArray(info.size)
                    codec.getOutputBuffer(index)!!.get(data)
                    check(Wire.sendAudio(data))
                }
            } finally { codec.releaseOutputBuffer(index,false) }
        }
    }
}

private fun wakeDetector(context:Context): KeywordSpotter {
    val model=OnlineModelConfig().apply {
        tokens="kws/tokens.txt"; numThreads=1; modelType="zipformer2"
        transducer=OnlineTransducerModelConfig().apply {
            encoder="kws/encoder.onnx"; decoder="kws/decoder.onnx"; joiner="kws/joiner.onnx"
        }
    }
    return KeywordSpotter(context.assets, KeywordSpotterConfig().apply {
        modelConfig=model
        keywordsFile="wake.txt"
        keywordsThreshold=0.25f
    })
}

internal class VoiceGate {
    private var floor=130f
    private var voiced=0
    private var gap=0
    private var count=0
    var active=false
        private set
    enum class Step { OPEN, TALK, CLOSE, QUIET }

    fun next(energy:Float):Step {
        val loud=energy>max(310f, floor*2.9f)
        if (!active && !loud) floor=floor*0.975f+energy*0.025f
        voiced=if(loud) voiced+1 else 0
        if (!active && voiced>=3) {
            active=true; count=0; gap=0
            return Step.OPEN
        }
        if(!active) return Step.QUIET
        gap=if(loud) 0 else gap+1
        if (++count>=1450 || gap>=28) {
            active=false; voiced=0
            return Step.CLOSE
        }
        return Step.TALK
    }
}

@SuppressLint("MissingPermission")
internal fun record(context: Context,route:Int,alive:()->Boolean) {
    val audio=context.getSystemService(AudioManager::class.java)
    val input=audio.getDevices(AudioManager.GET_DEVICES_INPUTS).firstOrNull {
        if(route==0) it.headset() else it.type==AudioDeviceInfo.TYPE_BUILTIN_MIC
    } ?: error("未找到指定的麦克风")
    val recorder=AudioRecord.Builder()
        .setAudioSource(if(route==0) MediaRecorder.AudioSource.VOICE_COMMUNICATION else MediaRecorder.AudioSource.VOICE_RECOGNITION)
        .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT)
            .setSampleRate(16000).setChannelMask(AudioFormat.CHANNEL_IN_MONO).build())
        .setBufferSizeInBytes(max(12800,AudioRecord.getMinBufferSize(16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT)))
        .build()
    val echo=runCatching { AcousticEchoCanceler.create(recorder.audioSessionId)?.apply { enabled=true } }.getOrNull()
    val noise=runCatching { NoiseSuppressor.create(recorder.audioSessionId)?.apply { enabled=true } }.getOrNull()
    val kws=runCatching { wakeDetector(context) }.getOrNull()
    if(kws==null) Wire.ui.post { Wire.problem="本机唤醒不可用，将使用服务器转写匹配唤醒词" }
    var stream:OnlineStream?=null
    var detected=false
    val packets=Uplink()
    fun forward(data:ShortArray) {
        packets.write(data)
        val segment=stream ?: return
        if(kws!=null && !detected) {
            segment.acceptWaveform(FloatArray(320) { data[it]/32768f },16000)
            while(kws.isReady(segment)) {
                kws.decode(segment)
                val result=kws.getResult(segment)
                if(result.keyword.isNotEmpty()) {
                    detected=true
                    val lastToken=(result.timestamps.lastOrNull() ?: 0f)*1000
                    Wire.send(event("wake","lastTokenMs" to lastToken.toInt()))
                    break
                }
            }
        }
    }
    try {
        check(recorder.setPreferredDevice(input)) { "无法切换到选择的麦克风" }
        recorder.startRecording()
        val pre=ArrayDeque<ShortArray>()
        val gate=VoiceGate()
        var frames=0
        var forwarding=false
        while(alive()) {
            val data=ShortArray(320)
            check(recorder.read(data,0,320)==320) { "录音已中断" }
            if (!alive()) break
            if (frames++%5==0) {
                check(recorder.activeRecordingConfiguration?.isClientSilenced!=true) { "麦克风正由其他应用使用" }
                if (frames>30 && route==0) check(recorder.routedDevice?.headset()==true) { "耳机麦克风不可用" }
            }
            val energy=sqrt(data.sumOf { it.toDouble()*it }/320).toFloat()
            if(frames%4==0) Wire.ui.post { Wire.level=(energy/5200).coerceIn(0f,1f) }
            if(!Wire.connected) { forwarding=false; pre.clear(); continue }
            val step=gate.next(energy)
            if(step==VoiceGate.Step.QUIET) {
                if(pre.size>=15) pre.removeFirst()
                pre.addLast(data)
                continue
            }
            if(step==VoiceGate.Step.OPEN) {
                Wire.ui.post { Wire.interrupt() }
                packets.start()
                forwarding=true
                stream?.release()
                stream=kws?.createStream()
                detected=false
                pre.forEach { forward(it) }
                pre.clear()
            }
            if(!forwarding) continue
            forward(data)
            if(step==VoiceGate.Step.CLOSE) {
                packets.drain(8000)
                Wire.send(event("end"))
                forwarding=false
            }
        }
    } finally {
        packets.close()
        stream?.release(); kws?.release()
        echo?.release(); noise?.release()
        recorder.release()
    }
}
