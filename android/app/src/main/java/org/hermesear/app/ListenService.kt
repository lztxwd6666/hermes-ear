package org.hermesear.app

import android.app.*
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.*
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import java.util.concurrent.Executors

class ListenService: Service() {
    private val audio by lazy { getSystemService(AudioManager::class.java) }
    private val worker=Executors.newSingleThreadExecutor()
    @Volatile private var running=false
    private var lock: PowerManager.WakeLock?=null
    private var route=0
    private var startedAt=0L
    private var ownsAudioMode=false
    private val callback=object: AudioDeviceCallback(){
        override fun onAudioDevicesRemoved(removedDevices:Array<out AudioDeviceInfo>) {
            if(running && route!=2 && removedDevices.any { it.headset() }) pause("耳机断开，已暂停收听")
        }
    }
    private val modeListener=AudioManager.OnModeChangedListener { mode ->
        if (running && (mode==AudioManager.MODE_IN_CALL || mode==AudioManager.MODE_RINGTONE ||
            (mode==AudioManager.MODE_IN_COMMUNICATION && route!=0))) pause("通话占用音频，已暂停收听")
    }
    private fun pause(message:String) {
        Wire.problem=message
        running=false
        Wire.interrupt()
        stopSelf()
    }
    override fun onBind(intent: Intent?): IBinder?=null
    override fun onStartCommand(intent: Intent?,flags:Int,startId:Int):Int {
        if(intent?.action=="stop") { stopSelf(); return START_NOT_STICKY }
        if(running) return START_NOT_STICKY
        val manager=getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("ear","声音感知",NotificationManager.IMPORTANCE_LOW))
        val open=PendingIntent.getActivity(this,1,Intent(this,MainActivity::class.java),PendingIntent.FLAG_IMMUTABLE)
        val stop=PendingIntent.getService(this,2,Intent(this,ListenService::class.java).setAction("stop"),PendingIntent.FLAG_IMMUTABLE)
        val notification=Notification.Builder(this,"ear").setSmallIcon(R.drawable.ic_ear)
            .setContentTitle("Hermes Ear 正在收听")
            .setContentText("语音片段发送至自托管服务器 · 点击管理")
            .setContentIntent(open).setOngoing(true)
            .addAction(Notification.Action.Builder(null,"暂停收听",stop).build()).build()
        startForeground(101,notification,ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE or
            ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
        route=Wire.route
        if(!Wire.connected) {pause("请先连接服务器"); return START_NOT_STICKY}
        if(audio.mode!=AudioManager.MODE_NORMAL) {pause("通话结束后请再试"); return START_NOT_STICKY}
        if(route!=2 && audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS).none { it.headset() }) {
            pause("请连接耳机，或主动选择手机模式")
            return START_NOT_STICKY
        }
        if(route==0) {
            val device=audio.availableCommunicationDevices.firstOrNull { it.headset() }
            if(device==null) {pause("找不到耳机通话设备，请尝试环境模式");return START_NOT_STICKY}
            audio.mode=AudioManager.MODE_IN_COMMUNICATION
            ownsAudioMode=true
            if(!audio.setCommunicationDevice(device)) {pause("耳机路由切换失败");return START_NOT_STICKY}
        }
        running=true
        Wire.problem=""
        Wire.listening=true
        startedAt=SystemClock.elapsedRealtime()
        audio.registerAudioDeviceCallback(callback,Wire.ui)
        audio.addOnModeChangedListener(mainExecutor,modeListener)
        lock=getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"HermesEar:record").apply {
            acquire(9*3600*1000L)
        }
        worker.execute {
            try {
                if(route==0) {
                    while (running && audio.communicationDevice?.headset()!=true &&
                        SystemClock.elapsedRealtime()-startedAt<5000) Thread.sleep(50)
                    check(audio.communicationDevice?.headset()==true) { "等待耳机超时" }
                }
                if(running) record(this,route) { running }
            } catch (e:Exception) {
                if(running) Wire.ui.post { pause("收音暂停 · "+(e.message ?: "请重新选择设备")) }
            }
        }
        return START_NOT_STICKY
    }
    override fun onDestroy() {
        running=false
        Wire.listening=false
        Wire.level=0f
        Wire.partial=""
        Wire.notice=""
        Wire.interrupt()
        Wire.send(event("discard"))
        worker.shutdown()
        runCatching { audio.unregisterAudioDeviceCallback(callback) }
        runCatching { audio.removeOnModeChangedListener(modeListener) }
        if(ownsAudioMode) {
            audio.clearCommunicationDevice()
            audio.mode=AudioManager.MODE_NORMAL
        }
        lock?.let { if(it.isHeld) it.release() }
        super.onDestroy()
    }
}
