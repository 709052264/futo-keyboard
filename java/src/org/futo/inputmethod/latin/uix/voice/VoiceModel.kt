package org.futo.inputmethod.latin.uix.voice

import android.content.Context
import android.net.Uri
import androidx.compose.runtime.mutableStateOf
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream
import org.apache.commons.compress.compressors.bzip2.BZip2CompressorInputStream
import org.futo.inputmethod.latin.uix.SettingsKey
import org.futo.inputmethod.latin.uix.actions.ActionCategory
import org.futo.inputmethod.latin.uix.actions.ActionsSettings
import org.futo.inputmethod.latin.uix.actions.VoiceInputAction
import org.futo.inputmethod.latin.uix.actions.ensureWellFormed
import org.futo.inputmethod.latin.uix.actions.toActionEditorItems
import org.futo.inputmethod.latin.uix.actions.toActionMap
import org.futo.inputmethod.latin.uix.actions.updateSettingsWithNewActions
import org.futo.inputmethod.latin.uix.getSetting
import org.futo.inputmethod.latin.uix.setSettingBlocking
import java.io.BufferedInputStream
import java.io.File
import java.io.InputStream

val VOICE_INPUT_LANGUAGE = SettingsKey(stringPreferencesKey("voice_input_language"), "zh")

// Changes whenever the model is imported or removed, so that settings screens recompose
val VOICE_MODEL_STAMP = SettingsKey(longPreferencesKey("voice_model_stamp"), 0L)

sealed class VoiceImportState {
    object Idle : VoiceImportState()
    object Running : VoiceImportState()
    object Done : VoiceImportState()
    data class Failed(val message: String) : VoiceImportState()
}

object VoiceModel {
    private const val ID_FILE = "id.txt"

    // Global state: the import activity may rebuild its content while unpacking
    val importState = mutableStateOf<VoiceImportState>(VoiceImportState.Idle)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    fun dir(context: Context) = File(context.noBackupFilesDir, "voiceinput")

    fun installedSpec(context: Context): VoiceModelSpec? {
        val dir = dir(context)
        val id = File(dir, ID_FILE).takeIf { it.isFile }?.readText() ?: return null
        val spec = VoiceModelCatalog.firstOrNull { it.id == id } ?: return null
        return spec.takeIf { it.files.all { name -> File(dir, name).isFile } }
    }

    fun isInstalled(context: Context): Boolean = installedSpec(context) != null

    fun startImport(context: Context, uri: Uri) {
        if (importState.value == VoiceImportState.Running) return
        importState.value = VoiceImportState.Running
        val app = context.applicationContext
        scope.launch {
            importState.value = try {
                app.contentResolver.openInputStream(uri)!!.use { unpack(app, it) }
                pinButton(app)
                app.setSettingBlocking(VOICE_MODEL_STAMP.key, System.currentTimeMillis())
                VoiceImportState.Done
            } catch (e: Throwable) {
                VoiceImportState.Failed(e.message ?: e.javaClass.simpleName)
            }
        }
    }

    // Accepts the official sherpa-onnx *.tar.bz2 release archives listed in the catalog.
    // Anything else is refused: loading an unknown model can crash the native library.
    private fun unpack(context: Context, input: InputStream) {
        val tmp = File(context.noBackupFilesDir, "voiceinput.tmp")
        tmp.deleteRecursively()
        check(tmp.mkdirs()) { "Cannot create directory" }
        try {
            var spec: VoiceModelSpec? = null
            var firstFolder = ""
            val wanted = mutableSetOf<String>()
            TarArchiveInputStream(
                BZip2CompressorInputStream(BufferedInputStream(input, 1 shl 16))
            ).use { tar ->
                while (spec == null || wanted.isNotEmpty()) {
                    val entry = tar.nextEntry ?: break
                    val parts = entry.name.removePrefix("./").split('/')
                    // macOS resource fork entries
                    if (parts.any { it.startsWith("._") }) continue
                    if (firstFolder.isEmpty()) firstFolder = parts.first()
                    if (spec == null) {
                        spec = VoiceModelCatalog.firstOrNull { it.id == parts.first() }
                        spec?.let { wanted.addAll(it.files) }
                    }
                    if (!entry.isFile || parts.size != 2 || parts[1] !in wanted) continue
                    File(tmp, parts[1]).outputStream().use { tar.copyTo(it, 1 shl 16) }
                    wanted.remove(parts[1])
                }
            }
            val found = checkNotNull(spec) { "Unsupported model: $firstFolder" }
            check(wanted.isEmpty()) { "Missing in archive: ${wanted.joinToString()}" }
            File(tmp, ID_FILE).writeText(found.id)

            VoiceEngine.release()
            dir(context).deleteRecursively()
            check(tmp.renameTo(dir(context))) { "Cannot move model into place" }
        } finally {
            tmp.deleteRecursively()
        }
    }

    fun delete(context: Context) {
        VoiceEngine.release()
        dir(context).deleteRecursively()
        context.setSettingBlocking(VOICE_MODEL_STAMP.key, System.currentTimeMillis())
    }

    // Existing installs have saved action settings without the mic: pin it (official position)
    private fun pinButton(context: Context) {
        val map = context.getSetting(ActionsSettings)
            .toActionEditorItems().ensureWellFormed().toActionMap().toMutableMap()
        if (map[ActionCategory.PinnedKey]?.contains(VoiceInputAction) == true) return
        map.keys.toList().forEach { key -> map[key] = map[key]!!.filter { it != VoiceInputAction } }
        map[ActionCategory.PinnedKey] =
            (map[ActionCategory.PinnedKey] ?: listOf()) + VoiceInputAction
        context.updateSettingsWithNewActions(map)
    }
}
