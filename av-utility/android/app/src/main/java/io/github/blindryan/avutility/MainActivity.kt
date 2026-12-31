package io.github.blindryan.avutility

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.ClipData
import android.content.ClipboardManager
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
import com.yausername.youtubedl_android.YoutubeDL
import java.io.File
import kotlin.concurrent.thread

class MainActivity : Activity() {
    lateinit var searchBox: EditText
    lateinit var status: TextView
    lateinit var resultsHeading: TextView
    lateinit var resultsList: LinearLayout
    private lateinit var progress: ProgressBar
    private lateinit var cancel: Button
    private lateinit var more: Button

    private var results = listOf<Result>()
    private var query = ""
    private var searching = false
    private var asking = false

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
            contentDescription = "Download progress"
            visibility = View.GONE
        }
        add(progress)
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

    override fun onPause() {
        Work.listener = null
        super.onPause()
    }

    private fun refresh() {
        if (!searching && status.text.toString() != Work.status) status.text = Work.status
        progress.progress = Work.percent
        progress.visibility = if (Work.busy) View.VISIBLE else View.GONE
        cancel.visibility = progress.visibility
        askAboutMp3()
    }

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
                0, 1 -> Work.add(this, Job.Download(r.title, r.url, which == 0))
                2 -> {
                    getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("Link", r.url))
                    Work.say("Link copied.")
                }
                else -> startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(r.url)))
            }
        }.setNegativeButton("Close", null).show()
    }

    // ---------------- MP3 question ----------------
    private fun askAboutMp3() {
        if (asking || isFinishing) return
        val files = Work.takeFinishedAudio()
        if (files.isEmpty()) return
        asking = true
        val what = if (files.size == 1) "${files[0].title} was saved as an MPEG-4 audio file. Do you want to convert it to MP3?"
        else "${files.size} audio files were saved as MPEG-4. Do you want to convert them all to MP3?"
        fun keep() {
            Work.say("Kept as MPEG-4 audio.")
            thread { files.forEach { it.file.parentFile?.deleteRecursively() } }
        }
        AlertDialog.Builder(this).setTitle("Convert to MP3?")
            .setMessage("$what The original file is kept either way.")
            .setPositiveButton("Yes") { _, _ -> Work.add(this, Job.Convert(files)) }
            .setNegativeButton("No") { _, _ -> keep() }
            .setOnCancelListener { keep() }
            .setOnDismissListener { asking = false }
            .show()
    }

    // ---------------- menu ----------------
    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menu.add(0, 1, 0, "Update yt-dlp")
        menu.add(0, 2, 1, "About and help")
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        when (item.itemId) {
            1 -> if (Work.busy) Work.say("Wait for the download to finish first.") else prepare(true)
            2 -> thread {
                val version = try { YoutubeDL.getInstance().versionName(this) } catch (e: Throwable) { null }
                runOnUiThread { about(version ?: "not known yet") }
            }
            else -> return super.onOptionsItemSelected(item)
        }
        return true
    }

    private fun about(version: String) {
        AlertDialog.Builder(this).setTitle("AV Utility ${BuildConfig.VERSION_NAME}").setMessage(
            "Search, then double tap a result to download its audio or video.\n\n" +
                "Files are saved in your phone's Download folder, in a folder called AV Utility.\n\n" +
                "You can also use Share in the YouTube app and choose AV Utility.\n\n" +
                "If downloads stop working, choose Update yt-dlp from the menu.\n\n" +
                "Please only download videos you have the right to save.\n\nyt-dlp version: $version"
        ).setPositiveButton("Close", null).show()
    }
}
