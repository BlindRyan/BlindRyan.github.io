package io.github.blindryan.avutility

/** One choice in a quality list. */
data class Quality(val name: String, val format: String)

val AUDIO_QUALITIES = listOf(
    Quality("Standard, MPEG-4, about 128 kilobits", "bestaudio[ext=m4a][abr<=140]/bestaudio[ext=m4a]/bestaudio"),
    Quality("Highest bit rate YouTube has, usually Opus, up to about 160 kilobits", "bestaudio"),
    Quality("Smallest file, MPEG-4, about 48 kilobits", "bestaudio[ext=m4a][abr<80]/bestaudio[ext=m4a]/bestaudio"),
)

private fun video(height: Int) =
    "bv*[vcodec^=avc1][height<=$height]+ba[ext=m4a]/b[ext=mp4][height<=$height]/bv*[height<=$height]+ba/b[height<=$height]/b"

val VIDEO_QUALITIES = listOf(
    Quality("Up to 1080p, full HD", video(1080)),
    Quality("Up to 720p, HD", video(720)),
    Quality("Up to 480p, smaller file", video(480)),
    Quality("Up to 360p, smallest file", video(360)),
)

val MP3_RATES = listOf(128, 192, 256, 320)
fun mp3Name(rate: Int) = "Yes, $rate kilobits" + when (rate) {
    128 -> ", smallest file"
    192 -> ", good for most music"
    320 -> ", largest file"
    else -> ""
}
