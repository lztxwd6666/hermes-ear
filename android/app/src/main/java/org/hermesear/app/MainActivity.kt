package org.hermesear.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlin.math.*

private val Ink=Color(0xFF0B1316)
private val Tile=Color(0xFF152226)
private val Sea=Color(0xFF98EADF)
private val Dim=Color(0xFFA3B8BC)
private val Warm=Color(0xFFFFC588)
private val White=Color(0xFFF2F7F6)
private val routes=listOf("耳机收听","环境收听","手机收听")
private val actions=mapOf("running" to "进行中","stopping" to "正在停止","stopped" to "已停止",
    "done" to "已完成","failed" to "未完成","unknown" to "需核实")
private val clock=DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.systemDefault())

class MainActivity: ComponentActivity() {
    override fun onCreate(state:Bundle?) {
        super.onCreate(state)
        enableEdgeToEdge()
        Wire.init(this)
        setContent {
            MaterialTheme(colorScheme=darkColorScheme(primary=Sea,onPrimary=Ink,
                background=Ink,onBackground=White,surface=Tile,onSurface=White,
                onSurfaceVariant=Dim,outline=Dim.copy(alpha=.35f))) { EarApp() }
        }
    }
}

@Composable private fun EarApp() {
    var page by rememberSaveable { mutableIntStateOf(0) }
    var pairing by rememberSaveable { mutableStateOf(false) }
    if (pairing) {
        PairScreen { pairing=false }
        return
    }
    val tasks=Wire.jobs.values.count { it.optInt("unread")==1 } + Wire.prompts.size + Wire.proposals.size
    val tabs=listOf("收听","今天","任务","设置")
    Scaffold(containerColor=Ink, bottomBar={
        Surface(color=Ink,modifier=Modifier.navigationBarsPadding()) {
            Row(Modifier.fillMaxWidth().padding(vertical=8.dp,horizontal=12.dp)) {
                tabs.forEachIndexed { index,title ->
                    val active=index==page
                    Column(Modifier.weight(1f).clip(RoundedCornerShape(22.dp))
                        .clickable { page=index }.padding(vertical=6.dp),horizontalAlignment=Alignment.CenterHorizontally) {
                        Box {
                            TabMark(index,if(active)Sea else Dim)
                            if(index==2 && tasks>0) Box(Modifier.align(Alignment.TopEnd).size(7.dp).background(Warm,CircleShape))
                        }
                        Text(title,color=if(active)Sea else Dim,fontSize=12.sp,fontWeight=FontWeight.Medium)
                    }
                }
            }
        }
    }) { insets ->
        Column(Modifier.padding(insets).fillMaxSize().imePadding().padding(horizontal=22.dp)) {
            Row(Modifier.fillMaxWidth().height(66.dp),verticalAlignment=Alignment.CenterVertically) {
                Text(if(page==0)"Hermes Ear" else tabs[page],fontSize=25.sp,maxLines=1,fontWeight=FontWeight.SemiBold,
                    letterSpacing=(-.6).sp,modifier=Modifier.weight(1f))
                Row(horizontalArrangement=Arrangement.spacedBy(7.dp),verticalAlignment=Alignment.CenterVertically,
                    modifier=Modifier.clip(CircleShape).background(Tile).clickable { if(Wire.paired) page=3 else pairing=true }
                        .padding(horizontal=12.dp,vertical=8.dp)) {
                    Box(Modifier.size(7.dp).background(if(Wire.gateway)Sea else Warm,CircleShape))
                    Text(when { Wire.gateway -> "Hermes 在线"; Wire.connected -> "语音已连接"
                        Wire.paired -> "等待重连"; else -> "未配对" },fontSize=12.sp,color=White)
                }
            }
            if(Wire.problem.isNotBlank()) {
                Text(Wire.problem,color=Warm,fontSize=14.sp,modifier=Modifier.fillMaxWidth()
                    .clickable { Wire.problem="" }.padding(vertical=8.dp))
            }
            when(page) {
                0 -> Home({ pairing=true },{page=it})
                1 -> Timeline()
                2 -> Tasks()
                else -> Settings { pairing=true }
            }
        }
    }
}

@Composable private fun TabMark(index:Int,ink:Color) {
    Canvas(Modifier.padding(bottom=5.dp).size(25.dp)) {
        val s=size.width/24
        fun line(x:Float,y:Float,x2:Float,y2:Float) =
            drawLine(ink,Offset(x*s,y*s),Offset(x2*s,y2*s),1.7f*s,StrokeCap.Round)
        when(index) {
            0 -> listOf(3f,7f,10f,6f,3f).forEachIndexed { i,h->line(3f+i*4.5f,12-h,3f+i*4.5f,12+h) }
            1 -> {
                drawCircle(ink,9*s,style=androidx.compose.ui.graphics.drawscope.Stroke(1.7f*s))
                line(12f,7f,12f,12f); line(12f,12f,16f,14f)
            }
            2 -> for(y in listOf(6f,12f,18f)) {
                line(10f,y,21f,y);line(3f,y,4.5f,y+1.5f);line(4.5f,y+1.5f,7f,y-1.5f)
            }
            3 -> for(i in 0..2) {
                val y=5f+7*i
                line(3f,y,21f,y)
                drawCircle(ink,2.6f*s,Offset((if(i==1)16 else 8)*s,y*s))
            }
        }
    }
}

@Composable private fun Halo(active:Boolean) {
    val energy by animateFloatAsState(if(active)Wire.level else 0f,tween(130),label="声音")
    val spin=if(active) rememberInfiniteTransition(label="呼吸").animateFloat(0f,2*PI.toFloat(),
        infiniteRepeatable(tween(4700,easing=LinearEasing)),label="呼吸").value else 0f
    Canvas(Modifier.size(238.dp).semantics { contentDescription="收听音量" }) {
        val r=size.minDimension/2
        val color=if(active)Sea else Color(0xFF70B7B5)
        drawCircle(Brush.radialGradient(listOf(color.copy(alpha=.16f+energy*.15f),Color.Transparent),radius=r))
        for(i in 0 until 120) {
            val a=i*PI/60
            val amp=(.5f+.5f*sin(4*a+spin)).toFloat()
            val len=(.026f+amp*.05f+energy*.12f)*r
            val dir=Offset(cos(a).toFloat(),sin(a).toFloat())
            drawLine(color.copy(alpha=.21f+amp*.52f),center+dir*(.84f*r),center+dir*(.84f*r+len),1.4.dp.toPx(),StrokeCap.Round)
        }
        repeat(3) { k->
            val path=Path()
            for(x in -90..90) {
                val u=x/90f
                val y=sin(u*(5+k)+spin+k*1.9f)*(1-u*u)*(.18f+energy*.25f)*r
                if(x == -90) path.moveTo(center.x+u*r*.63f,center.y+y)
                else path.lineTo(center.x+u*r*.63f,center.y+y)
            }
            drawPath(path,if(k==1)White else color.copy(alpha=.7f),style=androidx.compose.ui.graphics.drawscope.Stroke((2-k*.3f).dp.toPx()))
        }
    }
}

@Composable private fun Home(pair:()->Unit, change:(Int)->Unit) {
    val context=LocalContext.current
    fun start() {
        context.startForegroundService(Intent(context,ListenService::class.java))
    }
    val permissions=rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        if(context.checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED &&
            (Wire.route!=0 || context.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT)==PackageManager.PERMISSION_GRANTED))
            start() else Wire.problem="请允许麦克风和附近设备访问"
    }
    var explain by remember { mutableStateOf(false) }
    fun activate() {
        val perms=mutableListOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.BLUETOOTH_CONNECT)
        if(Build.VERSION.SDK_INT>=33) perms.add(Manifest.permission.POST_NOTIFICATIONS)
        permissions.launch(perms.toTypedArray())
    }
    if(explain) AlertDialog(onDismissRequest={explain=false},title={Text("开启持续收听")},
        text={ Text("语音片段会发送到配对的服务器转写，文字保留至当天结束。唤醒后的对话、10 秒内的接话判断和主动回顾会使用 Hermes 选定的模型，可能是云端服务。开启环境分析还会定期发送环境文字。请先征得在场者同意。随时可从通知栏暂停。") },
        confirmButton={TextButton(onClick={
            Wire.consent=true
            Wire.send(event("consent","enabled" to true))
            explain=false
            activate()
        }) { Text("收听并分析") }},
        dismissButton={TextButton(onClick={
            Wire.consent=false;Wire.send(event("consent","enabled" to false));explain=false;activate()
        }) {Text("只转写环境音")}})
    val job=Wire.jobs.values.firstOrNull { it.optInt("unread")==1 }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()),horizontalAlignment=Alignment.CenterHorizontally) {
        if(!Wire.paired) Spacer(Modifier.height(58.dp))
        Halo(Wire.listening && Wire.connected)
        Text(when { Wire.speaking -> "正在播报"; Wire.listening && !Wire.connected -> "等待连接"
            Wire.listening->"正在听"; Wire.paired->"准备就绪"; else->"和你的助手连接" },
            fontSize=26.sp,fontWeight=FontWeight.SemiBold)
        Spacer(Modifier.height(8.dp))
        Text(when { !Wire.paired->"扫描自托管服务生成的配对码"; Wire.speaking->"开口说话即可打断"
            Wire.listening->"说「贾维斯」唤醒，或直接接着聊"; else->routes[Wire.route]+"  ·  中文" },
            fontSize=14.sp,color=Dim)
        Spacer(Modifier.height(22.dp))
        Button(onClick={
            when {
                Wire.listening -> context.stopService(Intent(context,ListenService::class.java))
                !Wire.paired -> pair()
                !Wire.connected -> Wire.connect()
                else -> explain=true
            }
        },modifier=Modifier.fillMaxWidth().height(55.dp),
            colors=ButtonDefaults.buttonColors(containerColor=if(Wire.listening)Tile else Sea,contentColor=if(Wire.listening)White else Ink)) {
            Text(when {Wire.listening->"暂停收听"; !Wire.paired->"配对服务器"; !Wire.connected->"重新连接"; else->"开始收听"},fontSize=17.sp)
        }
        if(Wire.speaking) TextButton(onClick=Wire::interrupt) {Text("停止播报")}
        Spacer(Modifier.height(14.dp))
        if(!Wire.paired) Text("配对后，需手动开启麦克风",fontSize=13.sp,color=Dim)
        if(Wire.prompts.isNotEmpty() || job!=null || Wire.proposals.isNotEmpty()) Block {
            Text(when { Wire.prompts.isNotEmpty()->"有操作需要你确认";job!=null->"有新的任务结果"
                else->"谈话中有新的线索" },color=Warm)
            Row { TextButton(onClick={change(2)}) {Text("查看任务")}
                if(job!=null) TextButton(onClick={Wire.send(event("read","job" to job.getString("id")))}) {Text("听结果")} }
        }
        if(Wire.listening || Wire.lines.isNotEmpty()) Block {
            Text("最近听到",fontSize=13.sp,color=Sea)
            Text(Wire.partial.ifBlank { Wire.lines.lastOrNull()?.optString("text") ?: "等待声音…" },
                modifier=Modifier.padding(top=8.dp),maxLines=4)
            TextButton(onClick={change(1)}) {Text("回顾今天 →")}
        }
        if(Wire.paired) TextButton(onClick={change(3)}) { Text("收音设备与隐私",color=Dim) }
    }
}

@Composable private fun Block(content:@Composable ColumnScope.()->Unit) {
    Column(Modifier.fillMaxWidth().padding(bottom=12.dp).background(Tile,RoundedCornerShape(20.dp))
        .padding(18.dp),verticalArrangement=Arrangement.spacedBy(6.dp),content=content)
}

@Composable private fun PairScreen(close:()->Unit) {
    BackHandler(onBack=close)
    val context=LocalContext.current
    var value by remember {mutableStateOf("")}
    var failed by remember {mutableStateOf(false)}
    fun pair(raw:String) {
        runCatching { Wire.pair(context,raw.trim()) }.onSuccess { close() }.onFailure { failed=true }
    }
    val scan=rememberLauncherForActivityResult(ScanContract()) { result->result.contents?.let { pair(it) } }
    Surface(color=Ink, contentColor=White, modifier=Modifier.fillMaxSize()) {
        Column(Modifier.safeDrawingPadding().imePadding().verticalScroll(rememberScrollState())
            .padding(horizontal=24.dp,vertical=16.dp),verticalArrangement=Arrangement.spacedBy(16.dp)) {
            TextButton(onClick=close, modifier=Modifier.align(Alignment.End)) {Text("取消")}
            Text("连接你的 Hermes",fontSize=30.sp,fontWeight=FontWeight.SemiBold)
            Text("打开服务器上的 runtime/pair.svg，用手机扫描配对码。请确保手机能访问这台服务器。",color=Dim,lineHeight=24.sp)
            Button(onClick={scan.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                .setBeepEnabled(false).setPrompt("扫描 Hermes Ear 配对码"))},
                modifier=Modifier.fillMaxWidth().height(56.dp)) {Text("扫描二维码",fontSize=17.sp)}
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(value,{value=it;failed=false},label={Text("或粘贴配对信息")},maxLines=3,
                shape=RoundedCornerShape(18.dp),modifier=Modifier.fillMaxWidth(),
                visualTransformation=androidx.compose.ui.text.input.PasswordVisualTransformation())
            if(failed) Text("二维码或配对信息无效",color=Warm)
            OutlinedButton(onClick={pair(value)},enabled=value.isNotBlank(),
                modifier=Modifier.fillMaxWidth().height(52.dp)) {Text("连接")}
            Text("配对码包含设备密钥，请勿分享。手机上的配对信息加密保存。",color=Dim,fontSize=14.sp,lineHeight=21.sp)
        }
    }
}

@Composable private fun Timeline() {
    var value by rememberSaveable { mutableStateOf("") }
    var mode by rememberSaveable { mutableStateOf(0) }
    val modes=listOf("自动","对话","新任务","回顾")
    var filter by rememberSaveable { mutableStateOf(false) }
    val rows=Wire.lines.filter { !filter || it.optString("kind")!="ambient" }.reversed()
    Column(Modifier.fillMaxSize()) {
        Row(verticalAlignment=Alignment.CenterVertically) {
            Text("当日转写",color=Dim,modifier=Modifier.weight(1f))
            FilterChip(selected=filter,onClick={filter=!filter},label={Text("仅对话")})
        }
        LazyColumn(Modifier.weight(1f),reverseLayout=true) {
            items(rows, key={it.getLong("seq")}) { row ->
                val kind=row.getString("kind")
                val user=kind=="user"
                val tag=when(kind) {"assistant"->"Hermes";"user"->"我";"suggestion"->"可提醒";else->"环境"}
                Column(Modifier.fillMaxWidth().padding(vertical=9.dp),horizontalAlignment=if(user)Alignment.End else Alignment.Start) {
                    Text(tag+"   "+clock.format(Instant.ofEpochSecond(row.getLong("ts"))),
                        color=if(kind=="assistant")Sea else Dim,fontSize=12.sp)
                    Text(row.getString("text"),color=if(kind=="ambient")Dim else White,
                        modifier=Modifier.padding(top=5.dp).clip(RoundedCornerShape(16.dp))
                            .background(if(user)Color(0xFF22443F) else Tile)
                            .clickable(enabled=kind=="assistant") { Wire.speak(row.getString("text")) }
                            .padding(13.dp),lineHeight=24.sp)
                }
            }
            if(Wire.hasOlder && Wire.lines.isNotEmpty()) item {
                TextButton(onClick={Wire.send(event("history","before" to Wire.lines.first().getLong("seq")))}) {Text("加载更早的内容")}
            }
            if(rows.isEmpty()) item { Text("今天还没有记录",color=Dim,modifier=Modifier.padding(vertical=24.dp)) }
        }
        Row(Modifier.horizontalScroll(rememberScrollState()),horizontalArrangement=Arrangement.spacedBy(7.dp)) {
            modes.forEachIndexed { i,s->FilterChip(selected=mode==i,onClick={mode=i},label={Text(s)}) }
        }
        OutlinedTextField(value,{value=it},placeholder={Text("写给 Hermes…")},shape=RoundedCornerShape(20.dp),
            maxLines=4,modifier=Modifier.fillMaxWidth().padding(bottom=10.dp),trailingIcon={
                TextButton(onClick={Wire.turn(value,listOf("auto","chat","new","recall")[mode]);value=""},
                    enabled=value.isNotBlank()&&Wire.gateway) {Text("发送")}
            })
    }
}

@Composable private fun Tasks() {
    var edit by remember { mutableStateOf<JSONObject?>(null) }
    var proposal by remember { mutableStateOf<String?>(null) }
    var more by rememberSaveable { mutableStateOf("") }
    val sorted=Wire.jobs.values.sortedByDescending { it.getLong("updated") }
    LazyColumn {
        items(Wire.prompts.values.toList()) { req->
            Block {
                Text("需要你确认",color=Warm)
                Text(req.getString("text"))
                Row { for(allow in listOf(false,true)) {
                    TextButton(onClick={
                        Wire.send(event("approval","id" to req.getString("id"),"allow" to allow))
                    },enabled=Wire.gateway) { Text(if(allow)"仅允许这一次" else "拒绝") }
                } }
            }
        }
        items(Wire.proposals.keys.toList()) { id ->
            Block {
                Text("谈话中的线索",color=Sea)
                Text(Wire.proposals[id].orEmpty())
                Row(Modifier.horizontalScroll(rememberScrollState())) { for (accept in listOf(false,true)) {
                    TextButton(onClick={
                        Wire.send(event("proposal","id" to id,"accept" to accept))
                    },enabled=Wire.connected && (!accept || Wire.gateway)) {Text(if(accept)"交给 Hermes" else "忽略")}
                }
                    if(sorted.isNotEmpty()) TextButton(onClick={proposal=id},enabled=Wire.gateway) {Text("追加到任务")}
                }
            }
        }
        if(sorted.isEmpty() && Wire.proposals.isEmpty() && Wire.prompts.isEmpty()) item {
            Block {
                Text("没有待办的事情",color=White,fontWeight=FontWeight.SemiBold)
                Text("试着说「贾维斯，帮我规划一个周末行程」。完成后会有一声轻提示。",color=Dim)
            }
        }
        items(sorted,key={it.getString("id")}) { job ->
            val status=job.getString("status")
            val id=job.getString("id")
            Block {
                Text((actions[status] ?: "待核实")+ (if(job.optInt("unread")==1)"  ·  待收听" else "")+
                    "    "+clock.format(Instant.ofEpochSecond(job.getLong("updated"))),
                    fontSize=13.sp,color=if(status=="unknown" || status=="failed")Warm else Sea)
                Text(job.getString("title"),fontSize=18.sp,fontWeight=FontWeight.SemiBold)
                if(job.optString("pending").isNotBlank()) Text("待处理补充  "+job.getString("pending"),color=Warm)
                if(job.optString("result").isNotBlank()) Text(job.getString("result"),lineHeight=23.sp,color=Dim)
                Row(Modifier.horizontalScroll(rememberScrollState())) {
                    if(job.optString("result").isNotBlank())
                        TextButton(onClick={Wire.send(event("read","job" to id))},enabled=Wire.connected) {Text("听结果")}
                    TextButton(onClick={edit=job;more=""},enabled=Wire.gateway && status!="stopping" && status!="unknown") {Text("补充")}
                    if(status=="running" || status=="unknown") {
                        TextButton(onClick={Wire.turn("停止此任务","stop",id)},enabled=Wire.gateway) {Text("停止",color=Warm)}
                    }
                    if(status!="running" && status!="stopping") {
                        TextButton(onClick={Wire.turn("核实进度并继续","continue",id)},enabled=Wire.gateway) {Text("继续")}
                    }
                }
            }
        }
    }
    proposal?.let { key ->
        AlertDialog(onDismissRequest={proposal=null},title={Text("追加到哪项任务？")},
            text={ LazyColumn {
                items(sorted) { job ->
                    TextButton(enabled=Wire.gateway && job.getString("status") !in listOf("unknown","stopping") && Wire.proposals.containsKey(key),
                        onClick={
                            Wire.send(event("proposal","id" to key,"accept" to true,"job" to job.getString("id")))
                            proposal=null
                        }) {Text(job.getString("title"))}
                }
            } },confirmButton={TextButton(onClick={proposal=null}) {Text("取消")}})
    }
    edit?.let { job->
        AlertDialog(onDismissRequest={edit=null},title={Text("补充要求")},
            text={ Column { Text(job.getString("title"),maxLines=3); Spacer(Modifier.height(12.dp))
                OutlinedTextField(more,{more=it},label={Text("追加到这项任务")}) }},
            confirmButton={TextButton(enabled=more.isNotBlank()&&Wire.gateway,onClick={
                Wire.turn(more,"append",job.getString("id"));edit=null
            }) { Text("补充") }},
            dismissButton={TextButton(onClick={edit=null}) {Text("取消")}})
    }
}

@Composable private fun Settings(pair:()->Unit) {
    val context=LocalContext.current
    var clearing by remember {mutableStateOf(false)}
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        Block {
            Text("自托管服务器",color=Sea)
            Text(Wire.address.ifBlank { "未配对" })
            Row {
                TextButton(onClick=pair,enabled=!Wire.listening) {Text("扫码配对")}
                if(Wire.paired) TextButton(enabled=!Wire.listening,onClick={
                    context.getSharedPreferences("ear",0).edit().remove("pair").apply()
                    Wire.disconnect()
                }) {Text("解除配对",color=Warm)}
            }
        }
        Block {
            Text("声音设备",color=Sea)
            routes.forEachIndexed { index,name ->
                Row(verticalAlignment=Alignment.CenterVertically,modifier=Modifier.fillMaxWidth()
                    .clickable(enabled=!Wire.listening) {
                        Wire.interrupt()
                        Wire.route=index
                        context.getSharedPreferences("ear",0).edit().putInt("route",index).apply()
                    }.padding(vertical=9.dp)) {
                    Column(Modifier.weight(1f)) {
                        Text(name)
                        Text(listOf("耳机麦克风 · 耳机播放","手机麦克风 · 耳机播放","手机麦克风 · 扬声器播放")[index],fontSize=13.sp,color=Dim)
                    }
                    RadioButton(Wire.route==index,null,enabled=!Wire.listening)
                }
            }
            if(Wire.listening) Text("暂停收听后可切换设备",color=Warm,fontSize=13.sp)
        }
        Block {
            Text("声纹辅助",color=Sea)
            Text(if(Wire.enrolled)"已开启，使用本人声音唤醒" else "开始收听后点录入，再自然说 3 到 8 秒。声纹只用于辅助判断说话人。",color=Dim)
            if(Wire.notice.isNotEmpty()) Text(Wire.notice,color=Warm)
            TextButton(onClick={
                if(Wire.enrolled) Wire.send(event("forget")) else {
                    Wire.send(event("enroll")); Wire.notice="请开始说话…"
                }
            },enabled=Wire.connected && (Wire.enrolled || Wire.listening)) {Text(if(Wire.enrolled)"删除声纹" else "录入我的声音")}
        }
        Block {
            Row(verticalAlignment=Alignment.CenterVertically) {
                Text("环境分析",color=Sea,modifier=Modifier.weight(1f))
                Switch(checked=Wire.consent,onCheckedChange={
                    Wire.consent=it;Wire.send(event("consent","enabled" to it))
                },enabled=Wire.connected)
            }
            Text("开启时，环境文字会发送给 Hermes 选用的模型，可能包含云端服务。关闭后仍会在自己的服务器保留当天转写。",color=Dim)
            TextButton(onClick={clearing=true},enabled=Wire.connected) { Text("清空今天的记录",color=Warm) }
        }
    }
    if(clearing) AlertDialog(onDismissRequest={clearing=false},title={Text("清空今天的记录？")},
        text={Text("仅清理语音服务器上的转写、对话和待确认线索。任务、Hermes 记录及模型服务商的数据另行管理。")},
        confirmButton={TextButton(onClick={Wire.send(event("clear"));clearing=false}) {Text("清空")}},
        dismissButton={TextButton(onClick={clearing=false}) {Text("取消")}})
}
