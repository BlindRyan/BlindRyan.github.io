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

    // What is happening now. TalkBack reads this when the stage changes.
    private val stage = TextView(activity).apply {
        textSize = 20f
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
    }

    // The percentage and time left. Never read out by itself, but TalkBack users
    // can swipe to it.
    private val detail = TextView(activity).apply { textSize = 18f }
    private val bar = ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal).apply {
        max = 100
        // The words below say the same thing, and TalkBack would beep for the bar.
        importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
    }

    private var heading = Work.heading
    private val dialog: AlertDialog = AlertDialog.Builder(activity)
        .setTitle(heading.ifEmpty { "Working" })
        .setView(LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(8), dp(24), dp(8))
            addView(stage)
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
        if (stage.text.toString() != Work.status) stage.text = Work.status
        val percent = Work.percent
        bar.isIndeterminate = percent < 0
        bar.progress = percent.coerceAtLeast(0)
        val text = Work.progressText()
        if (detail.text.toString() != text) detail.text = text
        detail.visibility = if (percent < 0) View.GONE else View.VISIBLE
    }

    fun close() {
        if (dialog.isShowing) dialog.dismiss()
    }
}
