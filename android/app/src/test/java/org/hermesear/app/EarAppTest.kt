package org.hermesear.app

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.time.LocalDateTime
import java.time.ZoneId

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk=[34], qualifiers="zh-rCN-w390dp-h844dp")
class EarAppTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    private fun capture(name:String) {
        val folder=System.getenv("EAR_SCREENSHOTS") ?: return
        compose.runOnIdle {
            val view=compose.activity.window.decorView
            val bitmap=Bitmap.createBitmap(view.width,view.height,Bitmap.Config.ARGB_8888)
            view.draw(Canvas(bitmap))
            File(folder,name+".png").outputStream().use {
                bitmap.compress(Bitmap.CompressFormat.PNG,100,it)
            }
            bitmap.recycle()
        }
    }

    @Test fun privateFirstLaunch() {
        with(compose) {
            onNodeWithText("配对服务器").assertIsDisplayed()
            capture("home")
            onNodeWithText("配对服务器").performClick()
            onNodeWithText("扫描二维码").assertIsDisplayed()
            capture("pair")
            onNodeWithText("或粘贴配对信息").performTextInput("invalid")
            onNodeWithText("连接").performClick()
            onNodeWithText("二维码或配对信息无效").assertIsDisplayed()
            onNodeWithText("取消").performClick()
            onNodeWithText("今天").performClick()
            onNodeWithText("发送").assertIsNotEnabled()
            onNodeWithText("任务").performClick()
            onNodeWithText("没有待办的事情").assertIsDisplayed()
            onNodeWithText("设置").performClick()
            onNodeWithText("耳机收听").assertIsDisplayed()
            capture("settings")
            onNodeWithText("录入我的声音").assertIsNotEnabled()
            onNodeWithText("收听").performClick()
            onNodeWithText("未配对").assertIsDisplayed()
        }
    }

    @Test fun talkWhileTasksRun() {
        // Entirely synthetic UI state. No microphone, real endpoint or transcript is used.
        val start=LocalDateTime.of(2025,1,1,9,40).atZone(ZoneId.systemDefault()).toEpochSecond()
        val dialogue=listOf(
            "user" to "帮我规划周六的西湖骑行路线。",
            "user" to "再帮我列一份骑行装备清单。",
            "assistant" to "已经交给后台处理。",
            "user" to "给骑行路线补充一个要求，避开车多的路段。",
            "assistant" to "已记下补充，当前步骤结束后会继续处理。"
        )
        with(compose) {
            runOnIdle {
                Wire.paired=true
                Wire.connected=true
                Wire.gateway=true
                Wire.listening=true
                Wire.level=.56f
                Wire.partial="沿途有适合停下来拍照的地方吗？"
                dialogue.forEachIndexed { index,(kind,words) ->
                    Wire.lines.add(event("line","seq" to index+1,"ts" to start+index*35,
                        "kind" to kind,"text" to words))
                }
                Wire.jobs["route"]=event("task","id" to "route","status" to "running",
                    "title" to "周六的西湖骑行路线","updated" to start+140,
                    "pending" to "避开车多的路段")
                Wire.jobs["list"]=event("task","id" to "list","status" to "done",
                    "title" to "骑行装备清单","updated" to start+120,"unread" to 1,
                    "result" to "头盔、车灯、水壶、补胎工具。出发前记得检查胎压和刹车。")
            }
            try {
                onNodeWithText("正在听").assertIsDisplayed()
                capture("listening")
                onNodeWithText("今天").performClick()
                onNodeWithText(dialogue.last().second).assertIsDisplayed()
                capture("conversation")
                onNodeWithText("任务").performClick()
                onNodeWithText("周六的西湖骑行路线").assertIsDisplayed()
                onNodeWithText("骑行装备清单").assertIsDisplayed()
                capture("tasks")
            } finally {
                runOnIdle {
                    Wire.listening=false
                    Wire.level=0f
                    Wire.disconnect()
                }
            }
        }
    }
}
