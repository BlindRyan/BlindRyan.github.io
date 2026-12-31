package io.github.blindryan.avutility

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.text.InputType
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.accessibility.AccessibilityNodeInfo
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import java.io.File
import kotlin.concurrent.thread

class MainActivity : Activity() {
    lateinit var searchBox: EditText
    lateinit var status: TextView
    lateinit var resultsHeading: TextView
    lateinit var resultsList: LinearLayout
    private lateinit var progress: ProgressBar
    private lateinit var progressWords: TextView
    private lateinit var cancel: Button
    private lateinit var more: Button

    private var results = listOf<Result>()
    private var query = ""
    private var searching = false
    private var asking = false
    private var opening = false
    private var progressWindow: ProgressWindow? = null
    private var hidden = false // "Keep searching" was chosen

    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val page = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(32))
        }
        fun add(view: View) = page.addView(view, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply {
            bottomMargin = dp(12)
        })

        val label = TextView(this).apply { text = "Search YouTube or paste a link"; textSize = 18f }
        searchBox = EditText(this).apply {
            id = View.generateViewId()
            inputType = InputType.TYPE_CLASS_TEXT
            imeOptions = EditorInfo.IME_ACTION_SEARCH
            minHeight = dp(56)
            textSize = 18f
            setOnEditorActionListener { _, _, _ -> search(); true }
        }
        label.labelFor = searchBox.id
        add(label)
        add(searchBox)
        add(button("Search") { search() })
        status = TextView(this).apply {
            textSize = 18f
            // TalkBack reads this whenever it changes.
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        add(status)
        progress = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 100
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO // the words below say it
            visibility = View.GONE
        }
        add(progress)
        progressWords = TextView(this).apply { textSize = 18f; visibility = View.GONE }
        add(progressWords)
        cancel = button("Cancel download") { Work.cancel() }.apply { visibility = View.GONE }
        add(cancel)
        resultsHeading = TextView(this).apply {
            text = "Search results"
            textSize = 22f
            isAccessibilityHeading = true
            visibility = View.GONE
        }
        add(resultsHeading)
        resultsList = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        add(resultsList)
        more = button("Load more results") { startSearch(results.size + 20) }.apply { visibility = View.GONE }
        add(more)
        setContentView(ScrollView(this).apply { addView(page) })

        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        if (!Work.busy && Work.finishedAudio.isEmpty()) {
            thread { File(cacheDir, "work").deleteRecursively() }
            prepare(false)
        }
        useSharedLink(intent)
    }

    private fun button(name: String, action: () -> Unit) = Button(this).apply {
        text = name
        isAllCaps = false
        textSize = 18f
        minHeight = dp(56)
        setOnClickListener { action() }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        useSharedLink(intent)
    }

    /** Someone chose AV Utility from the Share menu in another app. */
    private fun useSharedLink(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND) return
        val link = Regex("https?://\\S+").find(intent.getStringExtra(Intent.EXTRA_TEXT).orEmpty())?.value ?: return
        intent.action = null
        searchBox.setText(link)
        search()
    }

    override fun onResume() {
        super.onResume()
        Work.listener = ::refresh
        refresh()
    }

    override fun onDestroy() {
        closeProgress()
        super.onDestroy()
    }

    override fun onPause() {
        Work.listener = null
        super.onPause()
    }

    private fun refresh() {
        if (!searching && status.text.toString() != Work.status) status.text = Work.status
        progress.isIndeterminate = Work.percent < 0
        progress.progress = Work.percent.coerceAtLeast(0)
        progress.visibility = if (Work.busy) View.VISIBLE else View.GONE
        cancel.visibility = progress.visibility
        val words = Work.progressText()
        if (progressWords.text.toString() != words) progressWords.text = words
        progressWords.visibility = if (words.isEmpty()) View.GONE else View.VISIBLE
        if (Work.busy) {
            if (progressWindow == null && !hidden) {
                // Only the window in front should speak.
                status.accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_NONE
                progressWindow = ProgressWindow(this) { hidden = true; closeProgress() }
            }
            progressWindow?.update()
            return
        }
        hidden = false
        if (Work.openFolder) {
            progressWindow?.update()
            openFolderSoon()
            return
        }
        closeProgress()
        askAboutMp3()
        if (!asking) showOutcome()
    }

    private fun closeProgress() {
        progressWindow?.close()
        progressWindow = null
        status.accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
    }

    /** Leaves time to hear "MP3 saved" before the Files app comes up. */
    private fun openFolderSoon() {
        if (opening) return
        opening = true
        status.postDelayed({
            opening = false
            // If the screen was left in the meantime, this happens on return.
            if (Work.openFolder && !Work.busy && Work.listener != null) {
                Work.openFolder = false
                closeProgress()
                if (!Engine.openFolder(this)) Work.say("MP3 saved in Download, in the AV Utility folder.")
            }
        }, 2500)
    }

    private fun showOutcome() {
        val outcome = Work.outcome ?: return
        Work.outcome = null
        val box = AlertDialog.Builder(this).setTitle(outcome.heading).setMessage(outcome.message)
            .setPositiveButton("Close", null)
        if (outcome.saved) box.setNeutralButton("Open folder") { _, _ -> Engine.openFolder(this) }
        box.show()
    }

    /** Marks the choice made last time, so it's easy to pick again. */
    private fun withLast(names: List<String>, last: Int) =
        names.mapIndexed { i, name -> if (i == last) "$name (last used)" else name }.toTypedArray()

    private val prefs get() = getSharedPreferences("settings", Context.MODE_PRIVATE)

    // ---------------- yt-dlp ----------------
    private fun prepare(force: Boolean) {
        Work.say("Getting ready. This can take a minute the first time.")
        thread {
            val text = try {
                Engine.updateIfOld(this, force)
                if (force) "yt-dlp is up to date." else "Ready. Type what you want to find."
            } catch (e: Throwable) {
                if (force) "The update didn't work. ${Engine.plainError(e)}" else "Ready. Type what you want to find."
            }
            if (!Work.busy) Work.say(text)
        }
    }

    // ---------------- search ----------------
    private fun search() {
        val text = searchBox.text.toString().trim()
        if (text.isEmpty()) return Work.say("Type something to search for first.").let { }
        query = text
        results = emptyList()
        resultsList.removeAllViews()
        resultsHeading.visibility = View.GONE
        more.visibility = View.GONE
        getSystemService(InputMethodManager::class.java).hideSoftInputFromWindow(searchBox.windowToken, 0)
        startSearch(20)
    }

    private fun startSearch(count: Int) {
        if (searching) return
        searching = true
        val wanted = query
        status.text = if (Engine.isLink(wanted)) "Getting video information" else "Searching for $wanted"
        thread {
            try {
                val found = Engine.search(this, wanted, count)
                runOnUiThread { show(found) }
            } catch (e: Throwable) {
                runOnUiThread {
                    searching = false
                    Work.say("Search failed. ${Engine.plainError(e)}")
                }
            }
        }
    }

    fun show(found: List<Result>) {
        searching = false
        val start = results.size
        val new = found.drop(start)
        results = results + new
        for (r in new) {
            resultsList.addView(TextView(this).apply {
                text = r.label()
                textSize = 18f
                minHeight = dp(56)
                setPadding(0, dp(12), 0, dp(12))
                isClickable = true
                isFocusable = true
                setBackgroundResource(android.R.drawable.list_selector_background)
                setOnClickListener { choose(r) }
            })
        }
        resultsHeading.visibility = if (results.isEmpty()) View.GONE else View.VISIBLE
        more.visibility = if (new.isEmpty() || Engine.isLink(query)) View.GONE else View.VISIBLE
        Work.say(
            when {
                new.isEmpty() -> if (start == 0) "No results found." else "No more results."
                start == 0 -> if (new.size == 1) "1 result." else "${new.size} results."
                else -> "${new.size} more results loaded."
            }
        )
        // Take TalkBack to the first new result.
        resultsList.getChildAt(start)?.let { first ->
            first.postDelayed({
                first.performAccessibilityAction(AccessibilityNodeInfo.ACTION_ACCESSIBILITY_FOCUS, null)
            }, 1200)
        }
    }

    private fun choose(r: Result) {
        if (r.live) {
            Work.say("Live streams can't be downloaded with this app.")
            return
        }
        val names = arrayOf("Download audio", "Download video", "Copy link", "Open in YouTube or browser")
        AlertDialog.Builder(this).setTitle(r.title).setItems(names) { _, which ->
            when (which) {
                0, 1 -> chooseQuality(r, which == 0)
                2 -> {
                    getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("Link", r.url))
                    Work.say("Link copied.")
                }
                else -> startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(r.url)))
            }
        }.setNegativeButton("Close", null).show()
    }

    private fun chooseQuality(r: Result, audio: Boolean) {
        val choices = if (audio) AUDIO_QUALITIES else VIDEO_QUALITIES
        val key = if (audio) "audioQuality" else "videoQuality"
        AlertDialog.Builder(this).setTitle(if (audio) "Audio quality" else "Video quality")
            .setItems(withLast(choices.map { it.name }, prefs.getInt(key, -1))) { _, which ->
                prefs.edit().putInt(key, which).apply()
                Work.add(this, Job.Download(r.title, r.url, audio, choices[which].format))
            }.setNegativeButton("Close", null).show()
    }

    // ---------------- MP3 question ----------------
    private fun askAboutMp3() {
        if (asking || isFinishing) return
        val files = Work.takeFinishedAudio()
        if (files.isEmpty()) return
        asking = true
        val what = if (files.size == 1) "${files[0].title} is saved. Convert it to MP3?"
        else "${files.size} audio files are saved. Convert them all to MP3?"
        fun keep() {
            Work.say("Kept the original audio.")
            thread { files.forEach { it.file.parentFile?.deleteRecursively() } }
        }
        val last = MP3_RATES.indexOf(prefs.getInt("mp3Rate", -1))
        AlertDialog.Builder(this).setTitle(what)
            .setItems(withLast(MP3_RATES.map(::mp3Name), last)) { _, which ->
                prefs.edit().putInt("mp3Rate", MP3_RATES[which]).apply()
                Work.add(this, Job.Convert(files, MP3_RATES[which]))
            }
            .setNegativeButton("No, keep the original only") { _, _ -> keep() }
            .setOnCancelListener { keep() }
            .setOnDismissListener { asking = false }
            .show()
    }

    // ---------------- menu ----------------
    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menu.add(0, 3, 0, "Open downloads folder")
        menu.add(0, 1, 1, "Update yt-dlp")
        menu.add(0, 2, 2, "About and help")
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        when (item.itemId) {
            1 -> if (Work.busy) Work.say("Wait for the download to finish first.") else prepare(true)
            3 -> if (!Engine.openFolder(this)) Work.say("Your files are in Download, in the AV Utility folder.")
            2 -> thread {
                val version = try { Engine.version(this) } catch (e: Throwable) { null }
                runOnUiThread { about(version ?: "not known yet") }
            }
            else -> return super.onOptionsItemSelected(item)
        }
        return true
    }

    private fun about(version: String) {
        AlertDialog.Builder(this).setTitle("AV Utility ${BuildConfig.VERSION_NAME}").setMessage(
            "Search, then double tap a result to download its audio or video. You choose the quality each time.\n\n" +
                "Files are saved in your phone's Download folder, in a folder called AV Utility.\n\n" +
                "After an MP3 is made, that folder opens by itself. You can also open it from the menu.\n\n" +
                "A higher MP3 bit rate makes a bigger file, but it can't sound better than the audio YouTube has.\n\n" +
                "You can also use Share in the YouTube app and choose AV Utility.\n\n" +
                "If downloads stop working, choose Update yt-dlp from the menu.\n\n" +
                "Please only download videos you have the right to save.\n\nyt-dlp version: $version"
        ).setPositiveButton("Close", null).show()
    }
}
