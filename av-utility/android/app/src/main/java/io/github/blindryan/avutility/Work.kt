package io.github.blindryan.avutility

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import java.io.File
import java.util.UUID

sealed class Job {
    data class Download(val title: String, val url: String, val audio: Boolean) : Job()
    data class Convert(val files: List<Finished>) : Job()
}

/** Audio that was saved and can still be made into an MP3. */
data class Finished(val title: String, val file: File)

/** The list of things to do. The screen reads it; the service works through it. */
object Work {
    private val main = Handler(Looper.getMainLooper())
    private val jobs = ArrayDeque<Job>()
    val finishedAudio = mutableListOf<Finished>()

    @Volatile var busy = false
    @Volatile var percent = 0
    @Volatile var cancelled = false
    @Volatile var status = "Ready."
    var listener: (() -> Unit)? = null // the open screen, if any

    fun say(text: String) {
        status = text
        changed()
    }

    fun changed() = main.post { listener?.invoke() }

    fun add(context: Context, job: Job) {
        synchronized(jobs) {
            jobs.add(job)
            if (busy && job is Job.Download) say("Added to the queue: ${job.title}. ${jobs.size} waiting.")
        }
        context.startForegroundService(Intent(context, WorkService::class.java))
    }

    fun next(): Job? = synchronized(jobs) {
        val job = jobs.removeFirstOrNull()
        busy = job != null
        job
    }

    fun hasMore() = synchronized(jobs) { jobs.isNotEmpty() }

    fun audioIsReady(item: Finished) = synchronized(jobs) { finishedAudio.add(item) }

    fun cancel() {
        cancelled = true
        Thread { Engine.stop() }.start()
    }

    /** The audio files to ask about, once nothing is left to do. */
    fun takeFinishedAudio(): List<Finished> = synchronized(jobs) {
        if (busy || jobs.isNotEmpty()) emptyList()
        else finishedAudio.toList().also { finishedAudio.clear() }
    }
}

/** Keeps downloads going when the screen is off or another app is open. */
class WorkService : Service() {
    private var worker: Thread? = null
    private var lastStart = 0

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        lastStart = startId
        startForeground(1, notification("Working", true), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        if (worker == null) worker = Thread(::run).also { it.start() }
        return START_NOT_STICKY
    }

    private fun run() {
        while (true) {
            val job = Work.next() ?: break
            Work.cancelled = false
            Work.percent = 0
            try {
                when (job) {
                    is Job.Download -> download(job)
                    is Job.Convert -> convert(job)
                }
            } catch (e: Throwable) {
                Work.say(if (Work.cancelled) "Cancelled." else "That didn't work. ${Engine.plainError(e)}")
            }
        }
        Handler(Looper.getMainLooper()).post {
            worker = null
            Work.changed()
            if (Work.listener == null) {
                val more = if (Work.finishedAudio.isEmpty()) "" else " Open AV Utility to choose whether to make an MP3."
                getSystemService(NotificationManager::class.java).notify(2, notification(Work.status + more, false))
            }
            if (Work.hasMore()) {
                worker = Thread(::run).also { it.start() }
            } else {
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf(lastStart)
            }
        }
    }

    private fun download(job: Job.Download) {
        val kind = if (job.audio) "audio" else "video"
        Work.say("Downloading $kind: ${job.title}")
        val folder = File(cacheDir, "work/" + UUID.randomUUID())
        try {
            var spoken = 0
            val file = Engine.download(this, job.url, job.audio, folder) { percent ->
                Work.percent = percent.coerceIn(0, 100)
                val step = Work.percent / 25 * 25
                if (step in (spoken + 1)..99) {
                    spoken = step
                    Work.say("$step percent")
                    getSystemService(NotificationManager::class.java)
                        .notify(1, notification("$step percent: ${job.title}", true))
                } else {
                    Work.changed()
                }
            }
            if (Work.cancelled) throw Exception("cancelled")
            Work.say("Saving the file")
            Engine.publish(this, file)
            if (job.audio && file.extension != "mp3") {
                Work.audioIsReady(Finished(job.title, file))
            } else {
                folder.deleteRecursively()
            }
            Work.say("Download complete: ${job.title}")
        } catch (e: Throwable) {
            folder.deleteRecursively()
            throw e
        }
    }

    private fun convert(job: Job.Convert) {
        Work.say("Converting to MP3")
        var made = 0
        try {
            for ((index, item) in job.files.withIndex()) {
                val mp3 = Engine.convert(this, item.file)
                if (Work.cancelled) throw Exception("cancelled")
                Engine.publish(this, mp3)
                made++
                Work.percent = (index + 1) * 100 / job.files.size
                Work.changed()
            }
        } catch (e: Throwable) {
            Work.say(
                if (Work.cancelled) "MP3 conversion cancelled. The MPEG-4 audio is still saved."
                else "MP3 conversion failed. ${Engine.plainError(e)} The MPEG-4 audio is still saved."
            )
            return
        } finally {
            job.files.forEach { it.file.parentFile?.deleteRecursively() }
        }
        Work.say(if (made == 1) "MP3 saved: ${job.files[0].title}" else "$made MP3 files saved.")
    }

    private fun notification(text: String, ongoing: Boolean): Notification {
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel("work", "Downloads", NotificationManager.IMPORTANCE_LOW)
        )
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        return Notification.Builder(this, "work")
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle("AV Utility").setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setContentIntent(open).setOngoing(ongoing).setAutoCancel(!ongoing).build()
    }
}
