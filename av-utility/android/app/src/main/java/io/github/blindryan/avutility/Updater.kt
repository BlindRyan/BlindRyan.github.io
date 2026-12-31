package io.github.blindryan.avutility

import android.content.Context
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

/**
 * Gets the newest yt-dlp, and its matching YouTube helper scripts, from PyPI.
 * Both are plain Python, so they are joined into one file that Python can run.
 */
object Updater {
    private fun get(url: String): ByteArray {
        val connection = URL(url).openConnection() as HttpURLConnection
        connection.connectTimeout = 20_000
        connection.readTimeout = 60_000
        try {
            return connection.inputStream.use { it.readBytes() }
        } finally {
            connection.disconnect()
        }
    }

    private fun info(path: String) = JSONObject(String(get("https://pypi.org/pypi/$path/json")))

    private fun wheel(info: JSONObject): ByteArray {
        val files = info.getJSONArray("urls")
        val file = (0 until files.length()).map { files.getJSONObject(it) }
            .first { it.getString("filename").endsWith("-none-any.whl") }
        val data = get(file.getString("url"))
        val sum = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }
        check(sum == file.getJSONObject("digests").getString("sha256")) { "The download was damaged." }
        return data
    }

    fun update(context: Context) {
        val latest = info("yt-dlp")
        val details = latest.getJSONObject("info")
        if (Engine.version(context) == details.getString("version")) return
        val needs = details.optJSONArray("requires_dist")
        val helper = (0 until (needs?.length() ?: 0)).firstNotNullOfOrNull {
            Regex("yt-dlp-ejs\\s*==\\s*([\\w.]+)").find(needs!!.getString(it))?.groupValues?.get(1)
        }
        val wheels = listOfNotNull(wheel(latest), helper?.let { wheel(info("yt-dlp-ejs/$it")) })

        val current = File(context.noBackupFilesDir, "youtubedl-android/yt-dlp/yt-dlp")
        val new = File(context.cacheDir, "yt-dlp.new")
        val old = File(context.cacheDir, "yt-dlp.old")
        ZipOutputStream(new.outputStream()).use { zip ->
            zip.putNextEntry(ZipEntry("__main__.py"))
            zip.write("import yt_dlp\nyt_dlp.main()\n".toByteArray())
            zip.closeEntry()
            for (data in wheels) ZipInputStream(data.inputStream()).use { source ->
                generateSequence { source.nextEntry }.forEach { entry ->
                    if (!entry.isDirectory && entry.name.substringBefore("/") in listOf("yt_dlp", "yt_dlp_ejs")) {
                        zip.putNextEntry(ZipEntry(entry.name))
                        source.copyTo(zip)
                        zip.closeEntry()
                    }
                }
            }
        }
        current.copyTo(old, overwrite = true)
        try {
            new.copyTo(current, overwrite = true)
            Engine.version(context) // fails if the new one can't run here
        } catch (e: Throwable) {
            old.copyTo(current, overwrite = true)
            throw Exception("The new yt-dlp needs a newer AV Utility.")
        } finally {
            new.delete()
            old.delete()
        }
    }
}
