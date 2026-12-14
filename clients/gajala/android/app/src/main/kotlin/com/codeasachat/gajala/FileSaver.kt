package com.codeasachat.gajala

import android.content.ContentValues
import android.os.Build
import android.provider.MediaStore
import android.webkit.MimeTypeMap
import androidx.lifecycle.lifecycleScope
import io.flutter.plugin.common.MethodChannel
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Copies a file Gajala already downloaded (into its private storage) to the
 * phone's public Downloads folder, so the Files app and other apps can see it.
 * Uses MediaStore.Downloads: no storage permission is needed, and the file
 * stays on the phone if Gajala is uninstalled. Android 10+ only.
 */
internal object FileSaver {
    fun handle(activity: MainActivity, call: io.flutter.plugin.common.MethodCall,
               result: MethodChannel.Result) {
        if (call.method != "saveToDownloads") return result.notImplemented()
        val path = call.argument<String>("path")
        val name = call.argument<String>("name")?.trim().orEmpty()
        if (path.isNullOrEmpty() || name.isEmpty()) {
            return result.error("bad_args", "A file path and name are required.", null)
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            return result.error("unsupported", "Saving to Downloads needs Android 10 or newer.", null)
        }
        // Only files inside Gajala's own storage may be exported.
        val source = File(path).canonicalFile
        val roots = listOfNotNull(activity.filesDir, activity.cacheDir,
            activity.getExternalFilesDir(null)).map { it.canonicalFile.parentFile ?: it }
        if (!source.isFile || roots.none { source.path.startsWith(it.path + File.separator) }) {
            return result.error("bad_path", "That file is not one Gajala downloaded.", null)
        }
        activity.lifecycleScope.launch {
            try {
                val saved = withContext(Dispatchers.IO) { save(activity, source, name) }
                result.success(saved)
            } catch (e: Exception) {
                result.error("save_failed", e.message ?: "Could not save the file.", null)
            }
        }
    }

    private fun save(activity: MainActivity, source: File, name: String): String {
        val safe = name.replace(Regex("[\\\\/:*?\"<>|\\u0000-\\u001f]"), "_").take(200)
        val ext = safe.substringAfterLast('.', "").lowercase()
        val mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext)
            ?: "application/octet-stream"
        val resolver = activity.contentResolver
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, safe)
            put(MediaStore.MediaColumns.MIME_TYPE, mime)
            put(MediaStore.MediaColumns.RELATIVE_PATH, "Download/Gajala")
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
            ?: throw IllegalStateException("Android refused to create the file in Downloads.")
        try {
            resolver.openOutputStream(uri)?.use { out ->
                source.inputStream().use { it.copyTo(out) }
            } ?: throw IllegalStateException("Could not write to Downloads.")
            resolver.update(uri, ContentValues().apply {
                put(MediaStore.MediaColumns.IS_PENDING, 0)
            }, null, null)
        } catch (e: Exception) {
            resolver.delete(uri, null, null)
            throw e
        }
        // Android may rename on a clash ("report (1).pdf"); report the real name.
        resolver.query(uri, arrayOf(MediaStore.MediaColumns.DISPLAY_NAME), null, null, null)
            ?.use { if (it.moveToFirst()) return "Download/Gajala/${it.getString(0)}" }
        return "Download/Gajala/$safe"
    }
}
