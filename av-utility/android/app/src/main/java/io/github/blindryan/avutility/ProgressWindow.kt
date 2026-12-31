package io.github.blindryan.avutility

import android.app.Activity
import android.app.AlertDialog
import android.view.View
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView

/** A window that stays in front while something downloads or converts. */
class ProgressWindow(activity: Activity, onHide: () -> Unit) {
    private val density = activity.resources.displayMetrics.density
    private fun dp(n: Int) = (n * density).toInt()

    // TalkBack speaks this when it changes: every 10 percent.
    private val spoken = TextView(activity).apply {
        textSize = 20f
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
    }

    // Always up to date, for sighted people and for anyone who swipes to it.
    private val detail = TextView(activity).apply { textSize = 18f }
    private val bar = ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal).apply {
        max = 100
        contentDescription = "Progress"
    }

    private var heading = Work.heading
    private val dialog: AlertDialog = AlertDialog.Builder(activity)
        .setTitle(heading.ifEmpty { "Working" })
        .setView(LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(8), dp(24), dp(8))
            addView(spoken)
            addView(bar, LinearLayout.LayoutParams.MATCH_PARENT, dp(40))
            addView(detail)
        })
        .setNegativeButton("Cancel") { _, _ -> Work.cancel(); onHide() }
        .setPositiveButton("Keep searching") { _, _ -> onHide() }
        .setOnCancelListener { onHide() }
        .create()

    init {
        dialog.setCanceledOnTouchOutside(false)
        update()
        dialog.show()
    }

    fun update() {
        if (Work.heading != heading) {
            heading = Work.heading
            dialog.setTitle(heading)
        }
        if (spoken.text.toString() != Work.status) spoken.text = Work.status
        val percent = Work.percent
        bar.isIndeterminate = percent < 0
        bar.progress = percent.coerceAtLeast(0)
        val left = Work.secondsLeft
        detail.text = when {
            percent < 0 -> ""
            percent >= 100 || left <= 0 -> "$percent percent"
            else -> "$percent percent, about ${spokenLength(left.toInt())} left"
        }
        detail.visibility = if (percent < 0) View.GONE else View.VISIBLE
    }

    fun close() {
        if (dialog.isShowing) dialog.dismiss()
    }
}
