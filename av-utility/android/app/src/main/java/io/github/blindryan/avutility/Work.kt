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
    data class Download(val title: String, val url: String, val audio: Boolean, val format: String) : Job()
    data class Convert(val files: List<Finished>, val rate: Int) : Job()
}

/** How the last job ended, for the message at the end. */
data class Outcome(val heading: String, val message: String, val saved: Boolean)

/** Audio that was saved and can still be made into an MP3. */
data class Finished(val title: String, val file: File)

/** The list of things to do. The screen reads it; the service works through it. */
object Work {
    private val main = Handler(Looper.getMainLooper())
    private val jobs = ArrayDeque<Job>()
    val finishedAudio = mutableListOf<Finished>()

    @Volatile var busy = false
    @Volatile var percent = -1 // -1 means not known yet
    @Volatile var secondsLeft = -1L
    @Volatile var heading = ""
    @Volatile var outcome: Outcome? = null // shown once everything is done
    @Volatile var openFolder = false // an MP3 was just made
    @Volatile var cancelled = false
    @Volatile var status = "Ready."
    var listener: (() -> Unit)? = null // the open screen, if any

    /** The exact progress in words, or nothing when it isn't known. */
    fun progressText(): String {
        val percent = percent
        val left = secondsLeft
        return when {
            !busy || percent < 0 -> ""
            percent >= 100 || left <= 0 -> "$percent percent"
            else -> "$percent percent, about ${spokenLength(left.toInt())} left"
        }
    }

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
            Work.percent = -1
            Work.secondsLeft = -1
            Work.outcome = null
            Work.openFolder = false
            try {
                when (job) {
                    is Job.Download -> download(job)
                    is Job.Convert -> convert(job)
                }
            } catch (e: Throwable) {
                val text = if (Work.cancelled) "Cancelled." else "That didn't work. ${Engine.plainError(e)}"
                if (!Work.cancelled) Work.outcome = Outcome("Download failed", Engine.plainError(e), false)
                Work.say(text)
            }
        }
        Handler(Looper.getMainLooper()).post {
            worker = null
            Work.changed()
            if (Work.listener == null) {
                val more = if (Work.finishedAudio.isEmpty()) "" else " Tap to choose whether to make an MP3."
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
        Work.heading = "Downloading $kind: ${job.title}"
        Work.say("Contacting YouTube. This can take a few seconds.")
        val folder = File(cacheDir, "work/" + UUID.randomUUID())
        try {
            val steps = Steps("Downloading", job.title)
            val file = Engine.download(this, job.url, job.audio, job.format, folder, steps::show)
            if (Work.cancelled) throw Exception("cancelled")
            Work.percent = -1
            Work.say("Download finished. Saving the file.")
            Engine.publish(this, file)
            if (job.audio && file.extension != "mp3") {
                Work.audioIsReady(Finished(job.title, file))
            } else {
                folder.deleteRecursively()
            }
            if (!job.audio) Work.outcome = Outcome("Download complete", "${job.title} is saved in the AV Utility folder.", true)
            Work.say("Download complete: ${job.title}")
        } catch (e: Throwable) {
            folder.deleteRecursively()
            throw e
        }
    }

    private fun convert(job: Job.Convert) {
        Work.heading = "Converting to MP3, ${job.rate} kilobits"
        Work.say("Converting to MP3")
        var made = 0
        try {
            for ((index, item) in job.files.withIndex()) {
                val steps = Steps("Converting", item.title)
                val mp3 = Engine.convert(this, item.file, job.rate) { percent ->
                    steps.show((index * 100 + percent) / job.files.size, -1)
                }
                if (Work.cancelled) throw Exception("cancelled")
                Engine.publish(this, mp3)
                made++
            }
        } catch (e: Throwable) {
            if (!Work.cancelled) {
                Work.outcome = Outcome("MP3 conversion failed", "${Engine.plainError(e)} The original audio is still saved.", true)
            }
            Work.say("MP3 conversion ${if (Work.cancelled) "cancelled" else "failed"}. The original audio is still saved.")
            return
        } finally {
            job.files.forEach { it.file.parentFile?.deleteRecursively() }
        }
        Work.percent = 100
        Work.openFolder = true
        Work.say((if (made == 1) "MP3 saved." else "$made MP3 files saved.") + " Opening the folder.")
    }

    /** Shows progress on the screen and in the notification. It isn't spoken. */
    private inner class Steps(private val doing: String, private val title: String) {
        private var noted = 0

        fun show(percent: Int, secondsLeft: Long) {
            Work.percent = percent
            Work.secondsLeft = secondsLeft
            Work.status = doing
            Work.changed()
            val step = percent / 10 * 10
            if (step > noted && step < 100) {
                noted = step
                getSystemService(NotificationManager::class.java)
                    .notify(1, notification("$doing, $step percent: $title", true))
            }
        }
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
            .apply { if (ongoing) setProgress(100, Work.percent.coerceAtLeast(0), Work.percent < 0) }
            .setOnlyAlertOnce(true).setContentIntent(open).setOngoing(ongoing).setAutoCancel(!ongoing).build()
    }
}
