package com.codeasachat.gajala

import android.media.AudioAttributes
import android.media.MediaDataSource
import android.media.MediaPlayer
import android.os.Handler
import android.os.Looper
import io.flutter.plugin.common.MethodChannel

/** Keep generated audio in memory. Only a pre-playback failure may retry offline. */
internal class ReplyPlayer {
    private var player: MediaPlayer? = null
    private var pending: MethodChannel.Result? = null
    private val handler = Handler(Looper.getMainLooper())
    private var started = false
    private val timeout = Runnable { stop(started) }

    fun stop(handled: Boolean = true) {
        handler.removeCallbacks(timeout)
        val old = player
        player = null
        old?.release()
        pending?.success(handled)
        pending = null
    }

    fun play(data: ByteArray, result: MethodChannel.Result) {
        stop()
        pending = result
        started = false
        try {
            val current = MediaPlayer()
            player = current
            current.setAudioAttributes(AudioAttributes.Builder()
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .setUsage(AudioAttributes.USAGE_ASSISTANT).build())
            current.setDataSource(object : MediaDataSource() {
                override fun getSize() = data.size.toLong()
                override fun close() = Unit
                override fun readAt(position: Long, buffer: ByteArray, offset: Int, size: Int): Int {
                    if (position < 0 || position >= data.size) return -1
                    val index = position.toInt()
                    val count = minOf(size, data.size - index)
                    data.copyInto(buffer, offset, index, index + count)
                    return count
                }
            })
            current.setOnErrorListener { p, _, _ ->
                if (player === p) stop(started)
                true
            }
            current.setOnCompletionListener { if (player === it) stop() }
            current.setOnPreparedListener { p ->
                if (player === p) {
                    try {
                        p.start()
                        started = true
                        handler.removeCallbacks(timeout)
                        handler.postDelayed(timeout, 60000L)
                    } catch (_: Exception) { stop(false) }
                }
            }
            handler.postDelayed(timeout, 2500L)
            current.prepareAsync()
        } catch (_: Exception) { stop(false) }
    }
}
