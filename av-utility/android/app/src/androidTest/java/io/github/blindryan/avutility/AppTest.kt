package io.github.blindryan.avutility

import android.graphics.Bitmap
import android.util.Log
import android.view.View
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
        assertTrue(mp3.length() > 40_000)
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
            val file = Engine.download(context, found[0].url, true, File(context.cacheDir, "d")) { }
            note("downloaded ${file.name} ${file.length()}")
        } catch (e: Throwable) {
            note("online: ${e.message}")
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
