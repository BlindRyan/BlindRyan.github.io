package io.github.blindryan.avutility

import android.accessibilityservice.AccessibilityService
import android.graphics.Bitmap
import android.util.Log
import android.view.View
import android.view.accessibility.AccessibilityNodeInfo
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import kotlin.concurrent.thread

@RunWith(AndroidJUnit4::class)
class AppTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext

    private fun note(text: String) = Log.i("AVU", text)

    @Test fun convertsAndSaves() {
        val folder = File(context.cacheDir, "t").apply { deleteRecursively(); mkdirs() }
        val sample = File(folder, "sample.m4a")
        Engine.ffmpeg(context, "-f", "lavfi", "-i", "sine=440", "-t", "3", "-c:a", "aac", sample.path)
        val mp3 = Engine.convert(context, sample)
        note("mp3 size ${mp3.length()}")
        assertTrue(mp3.length() in 60_000..90_000)
        val big = Engine.convert(context, sample, 320).length()
        note("mp3 size at 320: $big")
        assertTrue(big in 110_000..140_000)
        val webm = File(folder, "o.webm")
        Engine.ffmpeg(context, "-i", sample.path, "-c:a", "libopus", webm.path)
        assertTrue(Engine.opusFile(context, webm).length() > 1000)
        Engine.convert(context, sample)
        Engine.publish(context, mp3)
    }

    @Test fun updatesYtDlp() {
        note("yt-dlp in the app: ${Engine.version(context)}")
        Engine.updateIfOld(context, force = true)
        val version = Engine.version(context)
        note("yt-dlp after update: $version")
        assertTrue(version, version >= "2026.12")
        // The verbose header lists the YouTube helper parts that were found.
        val header = try {
            val request = YoutubeDLRequest("ytsearch1:big buck bunny").apply { addOption("-v"); addOption("--skip-download") }
            YoutubeDL.getInstance().execute(request).let { it.out + it.err }
        } catch (e: Throwable) { e.message.orEmpty() }
        header.lines().filter { "Python" in it || "JS runtimes" in it || "libraries" in it || "ERROR" in it || "ejs" in it }
            .forEach { note(it.take(300)) }
        assertTrue("helper scripts", "yt_dlp_ejs" in header)
        assertTrue("QuickJS", Regex("JS runtimes: .*quickjs").containsMatchIn(header))
        // YouTube may turn away GitHub's computers, so this part is only noted.
        try {
            val found = Engine.search(context, "big buck bunny", 3)
            note("search: " + found.joinToString(" | ") { it.label() })
            val file = Engine.download(context, found[0].url, true, AUDIO_QUALITIES[0].format, File(context.cacheDir, "d")) { _, _ -> }
            note("downloaded ${file.name} ${file.length()}")
        } catch (e: Throwable) {
            note("online: ${e.message}")
        }
    }

    private val ui get() = InstrumentationRegistry.getInstrumentation().uiAutomation

    /** Everything written in the window that is in front, as TalkBack would find it. */
    private fun screenText(): String {
        val out = StringBuilder()
        fun walk(n: AccessibilityNodeInfo?) {
            if (n == null) return
            listOf(n.text, n.contentDescription).filterNotNull().forEach { out.append(it).append(" | ") }
            for (i in 0 until n.childCount) walk(n.getChild(i))
        }
        val root = ui.rootInActiveWindow
        out.append("[${root?.packageName}] ")
        walk(root)
        return out.toString()
    }

    private fun waitFor(what: String, seconds: Int, seen: (String) -> Boolean): String {
        var text = ""
        repeat(seconds * 5) {
            text = screenText()
            if (seen(text)) { note("$what: $text"); return text }
            Thread.sleep(200)
        }
        throw AssertionError("Never saw $what. Last screen: $text")
    }

    private fun press(text: String) {
        var node = ui.rootInActiveWindow.findAccessibilityNodeInfosByText(text).first()
        while (!node.isClickable) node = node.parent
        assertTrue(node.performAction(AccessibilityNodeInfo.ACTION_CLICK))
    }

    /** A small, deliberately slow web server standing in for YouTube. */
    private fun serve(file: File): String {
        val server = java.net.ServerSocket(0)
        thread(isDaemon = true) {
            while (true) {
                val socket = server.accept()
                thread(isDaemon = true) { try { socket.use { answer(it, file) } } catch (e: java.io.IOException) { } }
            }
        }
        return "http://127.0.0.1:${server.localPort}/clip.mp4"
    }

    private fun answer(socket: java.net.Socket, file: File) {
        val input = socket.getInputStream().bufferedReader()
        val first = input.readLine() ?: return
        while (!input.readLine().isNullOrEmpty()) { }
        val out = socket.getOutputStream()
        out.write(("HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: ${file.length()}\r\n" +
            "Connection: close\r\n\r\n").toByteArray())
        if (first.startsWith("HEAD")) return
        file.inputStream().use { source ->
            val buffer = ByteArray((file.length() / 60).toInt())
            while (true) {
                val n = source.read(buffer)
                if (n < 0) break
                out.write(buffer, 0, n)
                out.flush()
                Thread.sleep(250)
            }
        }
    }

    @Test fun showsDownloadProgress() {
        val folder = File(context.cacheDir, "p").apply { deleteRecursively(); mkdirs() }
        val clip = File(folder, "clip.mp4")
        Engine.ffmpeg(context, "-f", "lavfi", "-i", "testsrc=s=640x360:d=20", "-f", "lavfi", "-i", "sine=440:d=20",
            "-c:v", "mpeg4", "-b:v", "1500k", "-c:a", "aac", clip.path)
        val url = serve(clip)
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            waitFor("ready", 90) { "Ready." in it }
            scenario.onActivity { it.show(listOf(Result("Test clip", "Me", 20, 5, false, url))) }
            waitFor("results", 10) { "Test clip, by Me" in it }
            press("Test clip, by Me")
            waitFor("choices", 10) { "Download video" in it }
            press("Download video")
            waitFor("quality", 10) { "Video quality" in it }
            press("Up to 720p")
            waitFor("start", 15) { "Downloading video: Test clip" in it && "Contacting YouTube" in it }
            val middle = waitFor("progress", 60) { Regex("Downloading \\| [2-6]\\d percent, about").containsMatchIn(it) }
            assertTrue(middle, "Keep searching" in middle && "Cancel" in middle)
            val end = waitFor("complete", 60) { "Download complete" in it && "Open folder" in it }
            assertTrue(end, "Test clip" in end)
        }
    }

    @Test fun opensFolderAfterMp3() {
        val folder = File(context.cacheDir, "m").apply { deleteRecursively(); mkdirs() }
        val name = "Folder test ${System.currentTimeMillis()}"
        val song = File(folder, "$name.m4a")
        Engine.ffmpeg(context, "-f", "lavfi", "-i", "sine=440", "-t", "2400", "-c:a", "aac", song.path)
        ActivityScenario.launch(MainActivity::class.java).use {
            waitFor("ready", 90) { "Ready." in it }
            Work.audioIsReady(Finished(name, song))
            Work.changed()
            waitFor("question", 30) { "Convert it to MP3?" in it && "320" in it }
            press("256 kilobits")
            waitFor("converting", 60) { "256" in it && Regex("Converting \\| [1-9]\\d percent").containsMatchIn(it) }
            waitFor("saved", 120) { "MP3 saved. Opening the folder." in it }
            waitFor("folder", 30) { "documentsui" in it.substringBefore("]") && "$name.mp3" in it }
            ui.performGlobalAction(AccessibilityService.GLOBAL_ACTION_BACK)
        }
    }

    @Test fun showsResults() {
        val found = Engine.parse(JSONObject("""{"entries":[
            {"id":"a","title":"One","channel":"Me","duration":187.0,"view_count":1200000,"url":"https://www.youtube.com/watch?v=a"},
            {"id":"b","title":"Two","uploader":"You","duration":null,"view_count":null,"live_status":"is_live"}]}"""))
        assertEquals("One, by Me, 3 minutes 7 seconds, 1.2 million views", found[0].label())
        assertEquals("Two, by You, live stream", found[1].label())
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            Thread.sleep(3000)
            scenario.onActivity { it.show(found) }
            Thread.sleep(2500)
            scenario.onActivity { a ->
                assertEquals(2, a.resultsList.childCount)
                assertTrue(a.resultsList.getChildAt(0).isClickable)
                assertEquals(View.ACCESSIBILITY_LIVE_REGION_POLITE, a.status.accessibilityLiveRegion)
            }
            val picture = InstrumentationRegistry.getInstrumentation().uiAutomation.takeScreenshot()
            File(context.getExternalFilesDir(null), "screen.png").outputStream().use {
                picture.compress(Bitmap.CompressFormat.PNG, 90, it)
            }
        }
    }
}
