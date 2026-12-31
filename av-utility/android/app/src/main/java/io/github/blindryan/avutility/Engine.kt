package io.github.blindryan.avutility

import android.content.ContentValues
import android.content.Context
import android.os.Environment
import android.provider.MediaStore
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import org.json.JSONObject
import java.io.File
import java.util.Locale
import java.util.concurrent.TimeUnit

data class Result(
    val title: String, val channel: String, val seconds: Int, val views: Long,
    val live: Boolean, val url: String,
) {
    /** One line that reads well with TalkBack. */
    fun label(): String = listOf(
        title, "by $channel", if (live) "live stream" else spokenLength(seconds), spokenViews(views),
    ).filter { it.isNotEmpty() }.joinToString(", ")
}

fun spokenLength(total: Int): String {
    if (total <= 0) return "length unknown"
    fun part(n: Int, name: String) = if (n == 0) "" else if (n == 1) "1 $name" else "$n ${name}s"
    val h = total / 3600
    return listOf(
        part(h, "hour"), part(total % 3600 / 60, "minute"),
        if (h == 0) part(total % 60, "second") else "",
    ).filter { it.isNotEmpty() }.joinToString(" ")
}

fun spokenViews(n: Long): String = when {
    n <= 0 -> ""
    n >= 1_000_000_000 -> String.format(Locale.US, "%.1f billion views", n / 1e9)
    n >= 1_000_000 -> String.format(Locale.US, "%.1f million views", n / 1e6)
    n >= 1_000 -> "${n / 1000} thousand views"
    else -> "$n views"
}

/** Runs yt-dlp and FFmpeg. Everything here is slow, so call it off the main thread. */
object Engine {
    private var ready = false
    private const val PROCESS = "download"

    @Volatile private var converting: Process? = null

    @Synchronized
    fun start(context: Context) {
        if (ready) return
        YoutubeDL.getInstance().init(context.applicationContext)
        FFmpeg.getInstance().init(context.applicationContext)
        ready = true
    }

    /** YouTube changes often, so get a new yt-dlp on first use and then weekly. */
    fun updateIfOld(context: Context, force: Boolean = false): Boolean {
        start(context)
        val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)
        val week = TimeUnit.DAYS.toMillis(7)
        if (!force && System.currentTimeMillis() - prefs.getLong("updated", 0) < week) return false
        Updater.update(context)
        prefs.edit().putLong("updated", System.currentTimeMillis()).apply()
        return true
    }

    fun version(context: Context): String {
        start(context)
        val request = YoutubeDLRequest(emptyList<String>())
        request.addOption("--version")
        return YoutubeDL.getInstance().execute(request).out.trim()
    }

    fun isLink(text: String) =
        Regex("^(https?://|www\\.|youtu\\.be/|(m\\.)?youtube\\.com/)", RegexOption.IGNORE_CASE).containsMatchIn(text.trim())

    fun search(context: Context, query: String, count: Int): List<Result> {
        start(context)
        val target = when {
            !isLink(query) -> "ytsearch$count:$query"
            query.startsWith("http", ignoreCase = true) -> query
            else -> "https://$query"
        }
        val request = YoutubeDLRequest(target)
        request.addOption("--flat-playlist")
        request.addOption("--no-warnings")
        request.addOption("-J")
        val out = YoutubeDL.getInstance().execute(request).out
        return parse(JSONObject(out.substring(out.indexOf('{'))))
    }

    fun parse(info: JSONObject): List<Result> {
        val list = info.optJSONArray("entries")
        val entries = if (list == null) listOf(info) else (0 until list.length()).mapNotNull { list.optJSONObject(it) }
        return entries.map { e ->
            fun text(key: String) = if (e.isNull(key)) "" else e.optString(key)
            val url = text("webpage_url").ifEmpty { text("url") }
            Result(
                text("title").ifEmpty { "Untitled" },
                text("channel").ifEmpty { text("uploader") }.ifEmpty { "unknown channel" },
                e.optDouble("duration", 0.0).let { if (it.isNaN()) 0 else it.toInt() },
                e.optLong("view_count", 0),
                text("live_status") in listOf("is_live", "is_upcoming"),
                if (url.startsWith("http")) url else "https://www.youtube.com/watch?v=" + text("id"),
            )
        }
    }

    fun download(context: Context, url: String, audio: Boolean, folder: File, progress: (Int) -> Unit): File {
        start(context)
        folder.deleteRecursively()
        folder.mkdirs()
        val request = YoutubeDLRequest(url)
        request.addOption("--no-playlist")
        request.addOption("--no-mtime")
        request.addOption("--windows-filenames")
        request.addOption("-o", File(folder, "%(title).120B.%(ext)s").path)
        if (audio) {
            request.addOption("-f", "bestaudio[ext=m4a]/bestaudio")
        } else {
            request.addOption("-f", "bv*[vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b")
            request.addOption("--merge-output-format", "mp4")
        }
        YoutubeDL.getInstance().execute(request, PROCESS) { percent, _, _ -> progress(percent.toInt()) }
        return folder.listFiles()?.maxByOrNull { it.length() } ?: throw Exception("No file was saved.")
    }

    fun ffmpeg(context: Context, vararg args: String) {
        start(context)
        val program = File(context.applicationInfo.nativeLibraryDir, "libffmpeg.so").path
        val packages = File(context.noBackupFilesDir, "youtubedl-android/packages")
        val builder = ProcessBuilder(listOf(program, "-hide_banner", "-loglevel", "error", "-nostdin", "-y") + args)
        builder.environment()["LD_LIBRARY_PATH"] =
            listOf("python", "ffmpeg").joinToString(":") { File(packages, "$it/usr/lib").path }
        val process = builder.redirectErrorStream(true).start()
        converting = process
        try {
            val message = process.inputStream.bufferedReader().readText()
            if (process.waitFor() != 0) throw Exception(message.trim().lines().last().take(200))
        } finally {
            converting = null
        }
    }

    fun convert(context: Context, source: File): File {
        val target = File(source.parentFile, source.nameWithoutExtension + ".mp3")
        ffmpeg(context, "-i", source.path, "-vn", "-c:a", "libmp3lame", "-b:a", "192k", target.path)
        return target
    }

    fun stop() {
        YoutubeDL.getInstance().destroyProcessById(PROCESS)
        converting?.destroy()
    }

    /** Copies a finished file to the phone's Download folder, in "AV Utility". */
    fun publish(context: Context, file: File) {
        val type = when (file.extension) {
            "mp3" -> "audio/mpeg"
            "m4a" -> "audio/mp4"
            "mp4" -> "video/mp4"
            else -> "application/octet-stream"
        }
        val resolver = context.contentResolver
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, file.name)
            put(MediaStore.Downloads.MIME_TYPE, type)
            put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/AV Utility")
            put(MediaStore.Downloads.IS_PENDING, 1)
        }) ?: throw Exception("The phone would not save the file.")
        try {
            resolver.openOutputStream(uri)!!.use { out -> file.inputStream().use { it.copyTo(out) } }
            resolver.update(uri, ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }, null, null)
        } catch (e: Exception) {
            resolver.delete(uri, null, null)
            throw e
        }
    }

    fun plainError(e: Throwable): String {
        val text = e.message.orEmpty()
        return when {
            "confirm you" in text -> "YouTube is asking to confirm you're not a bot. Try again later."
            "Private video" in text -> "This video is private."
            "unavailable" in text -> "This video is not available."
            "resolve host" in text || "Failed to resolve" in text || "address associated" in text ->
                "Could not reach YouTube. Check your internet connection."
            else -> text.lines().firstOrNull { "ERROR" in it }?.substringAfter("ERROR: ")?.take(200)
                ?: text.lines().first().take(200).ifEmpty { "Something went wrong." }
        }
    }
}
