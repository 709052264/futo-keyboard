#!/usr/bin/env python3
"""给 FUTO Keyboard 源码加 SenseVoice-Small 离线语音输入（sherpa-onnx）。

用法：在仓库根目录执行一次  python3 add_sensevoice.py
      然后把改动提交进仓库（CI 不需要再跑本脚本）。
任何一处锚点对不上就整体放弃，不会写出半成品。
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
BASE = "java/src/org/futo/inputmethod"
LATIN = BASE + "/latin"
UIX = LATIN + "/uix"
PKG = "org.futo.inputmethod.latin"

buffers = {}
errors = []


def load(rel):
    if rel not in buffers:
        p = ROOT / rel
        if not p.is_file():
            sys.exit(f"找不到文件: {rel}（请在仓库根目录运行）")
        buffers[rel] = p.read_bytes().decode("utf-8")
    return buffers[rel]


def sub(rel, old, new, count=1):
    text = load(rel)
    found = text.count(old)
    if found != count:
        errors.append(f"{rel}: 期望 {count} 处，实际 {found} 处 -> {old.strip()[:70]!r}")
        return
    buffers[rel] = text.replace(old, new)


def add_imports(rel, *names):
    text = load(rel)
    missing = [n for n in names if f"\nimport {n}\n" not in text]
    pos = text.index("\n", text.index("package ")) + 1
    buffers[rel] = text[:pos] + "".join(f"\nimport {n}" for n in missing) + "\n" + text[pos:]


NEW_FILES = {}

# ---------------------------------------------------------------- 模型列表、存储与导入
NEW_FILES[UIX + "/voice/VoiceModelCatalog.kt"] = r'''package org.futo.inputmethod.latin.uix.voice

import org.futo.inputmethod.latin.R

enum class VoiceModelKind { SenseVoice, Paraformer, Whisper, FireRedCtc, Transducer }

/**
 * [id] is both the release archive name and the folder inside it.
 * [files] order: SenseVoice/Paraformer/FireRedCtc: model, tokens;
 * Whisper: encoder, decoder, tokens; Transducer: encoder, decoder, joiner, tokens.
 */
data class VoiceModelSpec(
    val id: String,
    val title: String,
    val description: Int,
    val kind: VoiceModelKind,
    val files: List<String>,
    val recommended: Boolean = false,
) {
    val url: String
        get() = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$id.tar.bz2"
}

private val SINGLE = listOf("model.int8.onnx", "tokens.txt")

private fun whisper(size: String) =
    listOf("$size-encoder.int8.onnx", "$size-decoder.int8.onnx", "$size-tokens.txt")

val VoiceModelCatalog = listOf(
    VoiceModelSpec(
        "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17", "SenseVoice-Small",
        R.string.voice_model_desc_sensevoice, VoiceModelKind.SenseVoice, SINGLE,
        recommended = true
    ),
    VoiceModelSpec(
        "sherpa-onnx-x-asr-zipformer-transducer-zh-en-punct-int8-2026-06-03", "X-ASR Zipformer",
        R.string.voice_model_desc_xasr, VoiceModelKind.Transducer,
        listOf(
            "encoder-epoch-99-avg-1.int8.onnx", "decoder-epoch-99-avg-1.onnx",
            "joiner-epoch-99-avg-1.int8.onnx", "tokens.txt"
        )
    ),
    VoiceModelSpec(
        "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09", "SenseVoice-Small 粤语",
        R.string.voice_model_desc_sensevoice_yue, VoiceModelKind.SenseVoice, SINGLE
    ),
    VoiceModelSpec(
        "sherpa-onnx-paraformer-zh-small-2024-03-09", "Paraformer Small",
        R.string.voice_model_desc_paraformer_small, VoiceModelKind.Paraformer, SINGLE
    ),
    VoiceModelSpec(
        "sherpa-onnx-paraformer-zh-int8-2025-10-07", "Paraformer 川渝",
        R.string.voice_model_desc_paraformer_sichuan, VoiceModelKind.Paraformer, SINGLE
    ),
    VoiceModelSpec(
        "sherpa-onnx-whisper-base", "Whisper Base",
        R.string.voice_model_desc_whisper_base, VoiceModelKind.Whisper, whisper("base")
    ),
    VoiceModelSpec(
        "sherpa-onnx-whisper-small", "Whisper Small",
        R.string.voice_model_desc_whisper_small, VoiceModelKind.Whisper, whisper("small")
    ),
    VoiceModelSpec(
        "sherpa-onnx-fire-red-asr2-ctc-zh_en-int8-2026-02-25", "FireRedASR2 CTC",
        R.string.voice_model_desc_firered, VoiceModelKind.FireRedCtc, SINGLE
    ),
)
'''

NEW_FILES[UIX + "/voice/VoiceModel.kt"] = r'''package org.futo.inputmethod.latin.uix.voice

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
'''

NEW_FILES[UIX + "/voice/VoiceEngine.kt"] = r'''package org.futo.inputmethod.latin.uix.voice

import android.content.Context
import com.k2fsa.sherpa.onnx.OfflineFireRedAsrCtcModelConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineParaformerModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineSenseVoiceModelConfig
import com.k2fsa.sherpa.onnx.OfflineTransducerModelConfig
import com.k2fsa.sherpa.onnx.OfflineWhisperModelConfig
import java.io.File

/** Keeps the recognizer loaded between sessions. All native access is synchronized. */
object VoiceEngine {
    private var recognizer: OfflineRecognizer? = null
    private var loadedKey: String? = null

    @Synchronized
    fun load(context: Context, language: String): OfflineRecognizer {
        val spec = checkNotNull(VoiceModel.installedSpec(context)) { "No voice model" }
        val paths = spec.files.map { File(VoiceModel.dir(context), it) }
        val key = "$language:${spec.id}:${paths.first().lastModified()}"
        recognizer?.let { if (key == loadedKey) return it }
        release()
        val p = paths.map { it.absolutePath }
        val tokens = p.last()
        val model = when (spec.kind) {
            VoiceModelKind.SenseVoice -> OfflineModelConfig(
                senseVoice = OfflineSenseVoiceModelConfig(
                    model = p[0], language = language, useInverseTextNormalization = true
                ),
                tokens = tokens, numThreads = 4,
            )
            VoiceModelKind.Paraformer -> OfflineModelConfig(
                paraformer = OfflineParaformerModelConfig(model = p[0]),
                tokens = tokens, numThreads = 4,
            )
            VoiceModelKind.Whisper -> OfflineModelConfig(
                whisper = OfflineWhisperModelConfig(
                    encoder = p[0], decoder = p[1],
                    // empty means auto detect
                    language = if (language == "auto") "" else language,
                ),
                tokens = tokens, numThreads = 4,
            )
            VoiceModelKind.FireRedCtc -> OfflineModelConfig(
                fireRedAsrCtc = OfflineFireRedAsrCtcModelConfig(model = p[0]),
                tokens = tokens, numThreads = 4,
            )
            VoiceModelKind.Transducer -> OfflineModelConfig(
                transducer = OfflineTransducerModelConfig(
                    encoder = p[0], decoder = p[1], joiner = p[2]
                ),
                tokens = tokens, numThreads = 4,
            )
        }
        val config = OfflineRecognizerConfig(modelConfig = model)
        return OfflineRecognizer(assetManager = null, config = config).also {
            recognizer = it
            loadedKey = key
        }
    }

    @Synchronized
    fun recognize(context: Context, language: String, samples: FloatArray): String {
        val engine = load(context, language)
        val stream = engine.createStream()
        try {
            stream.acceptWaveform(samples, sampleRate = 16000)
            engine.decode(stream)
            return engine.getResult(stream).text.trim()
        } finally {
            stream.release()
        }
    }

    @Synchronized
    fun release() {
        recognizer?.release()
        recognizer = null
        loadedKey = null
    }
}
'''

NEW_FILES[UIX + "/voice/VoiceModelImportScreen.kt"] = r'''package org.futo.inputmethod.latin.uix.voice

import android.net.Uri
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import org.futo.inputmethod.latin.R
import org.futo.inputmethod.latin.uix.settings.NavigationItem
import org.futo.inputmethod.latin.uix.settings.NavigationItemStyle
import org.futo.inputmethod.latin.uix.settings.ScreenTitleWithIcon
import org.futo.inputmethod.latin.uix.settings.ScrollableList

@Composable
fun VoiceModelImportScreen(uri: Uri, onDone: () -> Unit) {
    val context = LocalContext.current
    val state = VoiceModel.importState.value
    LocalView.current.keepScreenOn = state == VoiceImportState.Running

    LaunchedEffect(state) {
        if (state == VoiceImportState.Done) {
            VoiceModel.importState.value = VoiceImportState.Idle
            onDone()
        }
    }

    ScrollableList {
        ScreenTitleWithIcon(
            title = stringResource(
                R.string.resource_importer_import_title,
                stringResource(R.string.file_kind_voice_input_model)
            ),
            painter = painterResource(id = R.drawable.mic_fill)
        )
        if (state == VoiceImportState.Running) {
            Box(Modifier.fillMaxWidth().padding(32.dp)) {
                CircularProgressIndicator(Modifier.align(Alignment.Center))
            }
            Text(stringResource(R.string.voice_model_importing), Modifier.padding(16.dp, 8.dp))
        } else {
            Text(stringResource(R.string.voice_model_import_hint), Modifier.padding(16.dp, 8.dp))
            if (state is VoiceImportState.Failed) {
                Text(
                    stringResource(R.string.voice_model_import_failed, state.message),
                    Modifier.padding(16.dp, 8.dp)
                )
            }
            NavigationItem(
                title = stringResource(R.string.resource_importer_import_button),
                style = NavigationItemStyle.MiscNoArrow,
                navigate = { VoiceModel.startImport(context, uri) }
            )
            NavigationItem(
                title = stringResource(R.string.resource_importer_cancel_button),
                style = NavigationItemStyle.MiscNoArrow,
                navigate = {
                    VoiceModel.importState.value = VoiceImportState.Idle
                    onDone()
                }
            )
        }
    }
}
'''

# ---------------------------------------------------------------- 语音按钮与录音界面
NEW_FILES[UIX + "/actions/VoiceInputAction.kt"] = r'''package org.futo.inputmethod.latin.uix.actions

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.scale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.k2fsa.sherpa.onnx.SileroVadModelConfig
import com.k2fsa.sherpa.onnx.Vad
import com.k2fsa.sherpa.onnx.VadModelConfig
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.futo.inputmethod.latin.MicPermissionActivity
import org.futo.inputmethod.latin.R
import org.futo.inputmethod.latin.uix.AUDIO_FOCUS
import org.futo.inputmethod.latin.uix.Action
import org.futo.inputmethod.latin.uix.ActionInputTransaction
import org.futo.inputmethod.latin.uix.ActionWindow
import org.futo.inputmethod.latin.uix.CloseResult
import org.futo.inputmethod.latin.uix.KeyboardManagerForAction
import org.futo.inputmethod.latin.uix.PersistentActionState
import org.futo.inputmethod.latin.uix.USE_VAD_AUTOSTOP
import org.futo.inputmethod.latin.uix.getSetting
import org.futo.inputmethod.latin.uix.settings.SettingsActivity
import org.futo.inputmethod.latin.uix.settings.pages.VoiceInputMenu
import org.futo.inputmethod.latin.uix.utils.ModelOutputSanitizer
import org.futo.inputmethod.latin.uix.voice.VOICE_INPUT_LANGUAGE
import org.futo.inputmethod.latin.uix.voice.VoiceEngine
import org.futo.inputmethod.latin.uix.voice.VoiceModel
import kotlin.math.sqrt

private const val SAMPLE_RATE = 16000

private enum class Phase { Starting, Listening, Processing, NoModel, NoPermission, Locked, Failed }

private class VoiceInputPersistentState : PersistentActionState {
    override suspend fun cleanUp() = withContext(Dispatchers.Default) { VoiceEngine.release() }
    override fun close() = VoiceEngine.release()
}

private fun joinText(previous: String, next: String): String {
    if (previous.isEmpty()) return next
    if (next.isEmpty()) return previous
    val latin = previous.last().code < 128 && next.first().code < 128
    return if (latin) "$previous $next" else previous + next
}

private class VoiceInputActionWindow(private val manager: KeyboardManagerForAction) : ActionWindow() {
    private val context = manager.getContext()
    private val phase = mutableStateOf(Phase.Starting)
    private val preview = mutableStateOf("")
    private val error = mutableStateOf("")
    private val level = mutableFloatStateOf(0f)

    @Volatile private var stopRequested = false
    @Volatile private var recognized = ""
    private var transaction: ActionInputTransaction? = null
    private var done = false

    // Dispatchers.Main (not immediate): runs after the window has been installed
    private val job: Job = manager.getLifecycleScope().launch(Dispatchers.Main) { run() }

    private suspend fun run() {
        if (manager.isDeviceLocked()) { phase.value = Phase.Locked; return }
        if (!VoiceModel.isInstalled(context)) { phase.value = Phase.NoModel; return }
        if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) { phase.value = Phase.NoPermission; return }

        val language = context.getSetting(VOICE_INPUT_LANGUAGE)
        val autoStop = context.getSetting(USE_VAD_AUTOSTOP)
        val txn = manager.createInputTransaction()
        transaction = txn
        phase.value = Phase.Listening

        try {
            coroutineScope {
                val segments = Channel<FloatArray>(Channel.UNLIMITED)
                // Decode each sentence while recording goes on
                launch(Dispatchers.Default) {
                    VoiceEngine.load(context, language)
                    for (segment in segments) {
                        val text = VoiceEngine.recognize(context, language, segment)
                        recognized = joinText(recognized, text)
                        withContext(Dispatchers.Main) {
                            if (!done && recognized.isNotBlank()) {
                                preview.value = recognized
                                txn.updatePartial(
                                    ModelOutputSanitizer.sanitize(recognized, txn.textContext)
                                )
                            }
                        }
                    }
                }
                withContext(Dispatchers.IO) { record(autoStop, segments) }
                phase.value = Phase.Processing
                segments.close()
            }
            if (!done) {
                endTransaction()
                manager.closeActionWindow()
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Throwable) {
            error.value = e.message ?: e.javaClass.simpleName
            phase.value = Phase.Failed
            endTransaction()
        }
    }

    @SuppressLint("MissingPermission")
    private suspend fun record(autoStop: Boolean, segments: Channel<FloatArray>) = coroutineScope {
        val vad = Vad(
            assetManager = context.assets,
            config = VadModelConfig(
                sileroVadModelConfig = SileroVadModelConfig(
                    model = "silero_vad.onnx",
                    threshold = 0.5f,
                    minSilenceDuration = 0.6f,
                    minSpeechDuration = 0.25f,
                    windowSize = 512,
                    maxSpeechDuration = 20f,
                ),
                sampleRate = SAMPLE_RATE,
                numThreads = 1,
                provider = "cpu",
            )
        )
        val audio = context.getSystemService(AudioManager::class.java)
        var recorder: AudioRecord? = null
        fun drain() {
            while (!vad.empty()) {
                segments.trySend(vad.front().samples)
                vad.pop()
            }
        }
        try {
            if (context.getSetting(AUDIO_FOCUS)) {
                @Suppress("DEPRECATION")
                audio.requestAudioFocus(
                    null, AudioManager.STREAM_MUSIC, AudioManager.AUDIOFOCUS_GAIN_TRANSIENT
                )
            }
            val minBuffer = AudioRecord.getMinBufferSize(
                SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT
            )
            val mic = AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION, SAMPLE_RATE,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBuffer, SAMPLE_RATE * 4)
            )
            recorder = mic
            check(mic.state == AudioRecord.STATE_INITIALIZED) { "Cannot open microphone" }
            mic.startRecording()

            val buffer = ShortArray(512)
            var heardSpeech = false
            var silent = 0
            while (!stopRequested && isActive) {
                val n = mic.read(buffer, 0, buffer.size)
                check(n > 0) { "Microphone read error $n" }
                val samples = FloatArray(n) { buffer[it] / 32768f }
                var sum = 0f
                for (s in samples) sum += s * s
                level.floatValue = (sqrt(sum / n) * 8f).coerceAtMost(1f)

                vad.acceptWaveform(samples)
                drain()
                if (vad.isSpeechDetected()) {
                    heardSpeech = true
                    silent = 0
                } else {
                    silent += n
                }
                if (autoStop && heardSpeech && silent > SAMPLE_RATE * 5 / 2) break
                if (!heardSpeech && silent > SAMPLE_RATE * 10) break
            }
            vad.flush()
            drain()
        } finally {
            recorder?.let { runCatching { it.stop() }; it.release() }
            vad.release()
            @Suppress("DEPRECATION")
            audio.abandonAudioFocus(null)
        }
    }

    private fun endTransaction() {
        if (done) return
        done = true
        val txn = transaction ?: return
        if (recognized.isNotBlank()) {
            txn.commit(ModelOutputSanitizer.sanitize(recognized, txn.textContext))
        } else {
            txn.cancel()
        }
    }

    override fun close(): CloseResult {
        stopRequested = true
        endTransaction()
        job.cancel()
        return CloseResult.Default
    }

    private fun onTap() {
        when (phase.value) {
            Phase.Listening -> stopRequested = true
            Phase.NoModel -> SettingsActivity.openToNavDest(context, "voiceModels")
            Phase.NoPermission -> context.startActivity(
                Intent(context, MicPermissionActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
            Phase.Failed -> manager.closeActionWindow()
            else -> {}
        }
    }

    @Composable
    override fun windowName(): String = stringResource(R.string.action_voice_input_title)

    @Composable
    override fun WindowContents(keyboardShown: Boolean) {
        val scale by animateFloatAsState(1f + level.floatValue * 0.4f, label = "mic")
        val status = when (phase.value) {
            Phase.Starting -> ""
            Phase.Listening -> stringResource(R.string.voice_input_listening)
            Phase.Processing -> stringResource(R.string.voice_input_processing)
            Phase.NoModel -> stringResource(R.string.voice_input_no_model)
            Phase.NoPermission -> stringResource(R.string.voice_input_no_permission)
            Phase.Locked -> stringResource(R.string.voice_input_device_locked)
            Phase.Failed -> stringResource(R.string.voice_input_error, error.value)
        }
        Column(
            modifier = Modifier.fillMaxSize().clickable { onTap() }.padding(16.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Box(
                Modifier.size(80.dp).scale(scale)
                    .background(MaterialTheme.colorScheme.primaryContainer, CircleShape)
            ) {
                Icon(
                    painterResource(R.drawable.mic_fill),
                    contentDescription = null,
                    modifier = Modifier.size(36.dp).align(Alignment.Center),
                    tint = MaterialTheme.colorScheme.onPrimaryContainer,
                )
            }
            Spacer(Modifier.height(24.dp))
            Text(status, color = MaterialTheme.colorScheme.onBackground, textAlign = TextAlign.Center)
            if (preview.value.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                Text(
                    preview.value,
                    color = MaterialTheme.colorScheme.onBackground,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}

val VoiceInputAction = Action(
    icon = R.drawable.mic_fill,
    name = R.string.action_voice_input_title,
    keepScreenAwake = true,
    windowImpl = { manager, _ -> VoiceInputActionWindow(manager) },
    simplePressImpl = null,
    persistentState = { VoiceInputPersistentState() },
    settingsMenu = VoiceInputMenu,
)
'''

# ---------------------------------------------------------------- 语音设置页
NEW_FILES[UIX + "/settings/pages/VoiceInput.kt"] = r'''package org.futo.inputmethod.latin.uix.settings.pages

import androidx.compose.ui.res.stringResource
import org.futo.inputmethod.latin.R
import org.futo.inputmethod.latin.uix.USE_VAD_AUTOSTOP
import org.futo.inputmethod.latin.uix.settings.NavigationItemStyle
import org.futo.inputmethod.latin.uix.settings.SettingRadio
import org.futo.inputmethod.latin.uix.settings.UserSettingsMenu
import org.futo.inputmethod.latin.uix.settings.useDataStore
import org.futo.inputmethod.latin.uix.settings.userSettingDecorationOnly
import org.futo.inputmethod.latin.uix.settings.userSettingNavigationItem
import org.futo.inputmethod.latin.uix.settings.userSettingToggleDataStore
import org.futo.inputmethod.latin.uix.voice.VOICE_INPUT_LANGUAGE

val VoiceInputMenu = UserSettingsMenu(
    title = R.string.voice_input_settings_title,
    navPath = "voiceInput", registerNavPath = true,
    settings = listOf(
        userSettingToggleDataStore(
            title = R.string.voice_input_settings_autostop_vad,
            subtitle = R.string.voice_input_settings_autostop_vad_subtitle,
            setting = USE_VAD_AUTOSTOP
        ),
        userSettingNavigationItem(
            title = R.string.voice_models_title,
            subtitle = R.string.voice_models_subtitle,
            style = NavigationItemStyle.Misc,
            navigateTo = "voiceModels"
        ),
        userSettingDecorationOnly {
            SettingRadio(
                title = stringResource(R.string.voice_input_language),
                options = listOf("zh", "en", "auto"),
                optionNames = listOf(
                    stringResource(R.string.voice_input_language_zh),
                    stringResource(R.string.voice_input_language_en),
                    stringResource(R.string.voice_input_language_auto),
                ),
                setting = useDataStore(VOICE_INPUT_LANGUAGE)
            )
        },
    )
)
'''

NEW_FILES[UIX + "/settings/pages/VoiceModels.kt"] = r'''package org.futo.inputmethod.latin.uix.settings.pages

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import org.futo.inputmethod.latin.R
import org.futo.inputmethod.latin.uix.settings.NavigationItem
import org.futo.inputmethod.latin.uix.settings.NavigationItemStyle
import org.futo.inputmethod.latin.uix.settings.ScreenTitle
import org.futo.inputmethod.latin.uix.settings.UserSettingsMenu
import org.futo.inputmethod.latin.uix.settings.pages.modelmanager.openModelImporter
import org.futo.inputmethod.latin.uix.settings.useDataStoreValue
import org.futo.inputmethod.latin.uix.settings.userSettingDecorationOnly
import org.futo.inputmethod.latin.uix.voice.VOICE_MODEL_STAMP
import org.futo.inputmethod.latin.uix.voice.VoiceModel
import org.futo.inputmethod.latin.uix.voice.VoiceModelCatalog
import org.futo.inputmethod.latin.utils.openURI

@Composable
private fun VoiceModelList() {
    val context = LocalContext.current
    val stamp = useDataStoreValue(VOICE_MODEL_STAMP)
    val installed = remember(stamp) { VoiceModel.installedSpec(context) }
    var confirmDelete by remember { mutableStateOf(false) }

    Column {
        Text(
            if (installed != null) stringResource(R.string.voice_models_current, installed.title)
            else stringResource(R.string.voice_models_none),
            Modifier.padding(16.dp, 8.dp)
        )
        NavigationItem(
            title = stringResource(R.string.voice_models_import),
            style = NavigationItemStyle.Misc,
            navigate = { openModelImporter(context) }
        )
        if (installed != null) {
            NavigationItem(
                title = stringResource(R.string.voice_models_delete),
                style = NavigationItemStyle.MiscNoArrow,
                navigate = { confirmDelete = true }
            )
        }

        ScreenTitle(stringResource(R.string.voice_models_download), showBack = false)
        VoiceModelCatalog.forEach { spec ->
            NavigationItem(
                title = if (spec.recommended)
                    "${spec.title}  ${stringResource(R.string.voice_model_recommended)}"
                else spec.title,
                subtitle = stringResource(spec.description),
                style = NavigationItemStyle.ExternalLink,
                navigate = { context.openURI(spec.url, true) }
            )
        }
        Text(stringResource(R.string.voice_models_hint), Modifier.padding(16.dp, 8.dp))
    }

    if (confirmDelete && installed != null) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            text = { Text(stringResource(R.string.voice_models_delete_confirm, installed.title)) },
            confirmButton = {
                TextButton(onClick = {
                    VoiceModel.delete(context)
                    confirmDelete = false
                }) { Text(stringResource(android.R.string.ok)) }
            },
            dismissButton = {
                TextButton(onClick = { confirmDelete = false }) {
                    Text(stringResource(android.R.string.cancel))
                }
            }
        )
    }
}

val VoiceModelMenu = UserSettingsMenu(
    title = R.string.voice_models_title,
    navPath = "voiceModels", registerNavPath = true,
    settings = listOf(userSettingDecorationOnly { VoiceModelList() })
)
'''

NAV = UIX + "/settings/SettingsNavigator.kt"
sub(NAV, "    PredictiveTextMenu,\n", "    PredictiveTextMenu,\n    VoiceModelMenu,\n")
add_imports(NAV, PKG + ".uix.settings.pages.VoiceModelMenu")

STRINGS = {
    "voice_input_listening": ("Listening… tap to finish", "正在听… 轻点结束"),
    "voice_input_processing": ("Recognizing…", "识别中…"),
    "voice_input_no_model": ("No voice model imported. Tap to import.", "尚未导入语音模型，轻点去导入"),
    "voice_input_no_permission": ("Tap to grant microphone permission", "轻点授予麦克风权限"),
    "voice_input_device_locked": ("Unlock the device to use voice input", "请先解锁设备"),
    "voice_input_error": ("Voice input failed: %s", "语音输入失败：%s"),
    "voice_input_language": ("Recognition language", "识别语言"),
    "voice_input_language_zh": ("Chinese, with English words (recommended)", "中文（可夹英文，推荐）"),
    "voice_input_language_en": ("English", "英语"),
    "voice_input_language_auto": ("Auto detect", "自动检测"),
    "voice_models_title": ('Voice models', '语音模型'),
    "voice_models_subtitle": ('Download, import or delete a model', '下载、导入或删除模型'),
    "voice_models_current": ('Current model: %s', '当前模型：%s'),
    "voice_models_none": ('No model imported yet', '尚未导入模型'),
    "voice_models_import": ('Import model from file', '从文件导入模型'),
    "voice_models_delete": ('Delete current model', '删除当前模型'),
    "voice_models_delete_confirm": ('Delete %s?', '确定删除 %s？'),
    "voice_models_download": ('Download models (opens in browser)', '下载模型（在浏览器中打开）'),
    "voice_models_hint": ('After downloading, come back and choose Import model from file. Importing replaces the current model.', '下载完成后回到这里点“从文件导入模型”，选择下载的 .tar.bz2。导入会替换当前模型。'),
    "voice_model_recommended": ('★ Recommended', '★ 推荐'),
    "voice_model_desc_sensevoice": ('Chinese, English, Japanese, Korean, Cantonese. Punctuation, fast. About 155 MB download', '中英日韩粤，带标点，速度快。下载约 155MB'),
    "voice_model_desc_xasr": ('Chinese and English, punctuation. Newer model, worth trying for mixed speech', '中英双语，带标点。较新，中英混说值得一试'),
    "voice_model_desc_sensevoice_yue": ('Tuned for Cantonese', '偏向粤语的微调版'),
    "voice_model_desc_paraformer_small": ('Chinese and English, small (model about 79 MB). No punctuation', '中英双语，体积小（模型约 79MB）。无标点'),
    "voice_model_desc_paraformer_sichuan": ('Tuned for Sichuan and Chongqing speech. No punctuation', '偏向四川话、重庆话。无标点'),
    "voice_model_desc_whisper_base": ('Multilingual. Weak Chinese, may output Traditional characters', '多语言。中文偏弱，可能输出繁体'),
    "voice_model_desc_whisper_small": ('Multilingual. Better than Base but slow', '多语言。比 Base 准，但慢'),
    "voice_model_desc_firered": ('Chinese and English. Very large (model about 740 MB), may run out of memory. No punctuation', '中英双语。很大（模型约 740MB），可能内存不足。无标点'),
    "voice_model_import_hint": ('Accepts the .tar.bz2 archives from the download list', '支持下载列表里的模型压缩包（.tar.bz2）'),
    "voice_model_importing": ("Unpacking the model, this may take a few minutes…", "正在解压模型，可能需要几分钟…"),
    "voice_model_import_failed": ("Import failed: %s", "导入失败：%s"),
}
for folder, idx in (("values", 0), ("values-zh", 1)):
    body = "".join(f'    <string name="{k}">{v[idx]}</string>\n' for k, v in STRINGS.items())
    NEW_FILES[f"java/res/{folder}/strings-sensevoice.xml"] = (
        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + body + "</resources>\n")

# ---------------------------------------------------------------- Gradle
GRADLE_FETCH = r'''// ---- Voice input: sherpa-onnx + Silero VAD, from the official k2-fsa releases ----
def fetchFile = { String url, File dest, String sha256 ->
    if (!dest.exists()) {
        dest.parentFile.mkdirs()
        def part = new File(dest.path + '.part')
        logger.lifecycle("Downloading $url")
        new URL(url).withInputStream { input -> part.withOutputStream { it << input } }
        if (!part.renameTo(dest)) throw new GradleException("Cannot rename $part")
    }
    if (sha256 != null) {
        def digest = java.security.MessageDigest.getInstance('SHA-256')
        dest.eachByte(65536) { byte[] buf, int n -> digest.update(buf, 0, n) }
        def actual = digest.digest().encodeHex().toString()
        if (actual != sha256) {
            dest.delete()
            throw new GradleException("SHA-256 mismatch for ${dest.name}: $actual")
        }
    }
}
def sherpaVersion = '2.0.3'
def sherpaAar = file("libs/sherpa-onnx-${sherpaVersion}.aar")
def releases = 'https://github.com/k2-fsa/sherpa-onnx/releases/download'
fetchFile("$releases/v${sherpaVersion}/sherpa-onnx-${sherpaVersion}.aar", sherpaAar,
        '4c766e2e74c9d33d595338c21fe3b305c73ba45d47e96a235675c33142a2ec50')
def vadModel = file('java/assets/silero_vad.onnx')
fetchFile("$releases/asr-models/silero_vad.onnx", vadModel, null)
if (vadModel.length() < 200000) {
    vadModel.delete()
    throw new GradleException('silero_vad.onnx download is incomplete')
}

dependencies {
    implementation files(sherpaAar)
    implementation 'org.apache.commons:commons-compress:1.27.1'
'''

sub("build.gradle", "\ndependencies {\n", "\n" + GRADLE_FETCH)
sub("build.gradle", "        noCompress 'dict'\n    }\n",
    "        noCompress 'dict', 'onnx'\n    }\n\n"
    "    packaging {\n        resources {\n"
    "            excludes += ['META-INF/{LICENSE,NOTICE}*', 'META-INF/versions/9/module-info.class']\n"
    "        }\n    }\n")

load("proguard-rules.pro")
buffers["proguard-rules.pro"] += (
    "\n# sherpa-onnx: the native code reads these classes and fields by name\n"
    "-keep class com.k2fsa.sherpa.onnx.** { *; }\n"
    "# optional codecs of commons-compress that are not used\n"
    "-dontwarn org.tukaani.xz.**\n-dontwarn com.github.luben.zstd.**\n"
    "-dontwarn org.brotli.dec.**\n-dontwarn org.objectweb.asm.**\n")

# ---------------------------------------------------------------- 动作注册（官方位置）
REG = UIX + "/actions/Registry.kt"
sub(REG, '    "redo" to RedoAction,\n', '    "redo" to RedoAction,\n    "voice_input" to VoiceInputAction,\n')
sub(REG, "ActionCategory.PinnedKey to listOf(),", "ActionCategory.PinnedKey to listOf(VoiceInputAction),")

# 键盘布局上的语音键
IME = LATIN + "/LatinIME.kt"
sub(IME, "    fun trySwitchToShortcutIMEorInternal() {\n",
    "    fun trySwitchToShortcutIMEorInternal() {\n"
    "        if(VoiceModel.isInstalled(this)) {\n"
    "            lifecycleScope.launch(Dispatchers.Main) { uixManager.onActionActivated(VoiceInputAction) }\n"
    "            return\n"
    "        }\n")
add_imports(IME, PKG + ".uix.actions.VoiceInputAction", PKG + ".uix.voice.VoiceModel")

# 没有任何文字时取消，不能提交空串（会删掉选中的文字）
TXN = BASE + "/engine/general/ActionInputTransactionIME.kt"
sub(TXN, "    override fun cancel() {\n",
    "    override fun cancel() {\n"
    "        if (partialText.isEmpty()) {\n"
    "            if (!isFinished) {\n"
    "                isFinished = true\n"
    "                helper.endInputTransaction(this)\n"
    "            }\n"
    "            return\n"
    "        }\n")

# 中文不加多余空格、识别中文标点
SAN = UIX + "/utils/ModelOutputSanitizer.kt"
sub(SAN, "return this in setOf('.', ',', '!', '?', ':', ';')",
    "return this in setOf('.', ',', '!', '?', ':', ';', '。', '，', '！', '？', '：', '；', '、')")
sub(SAN, 'Regex(".*[.:?!]$")', 'Regex(".*[.:?!。：？！]$")')
sub(SAN, "    private val englishIRegex",
    "    private fun Char.isCjk(): Boolean =\n"
    "        this in '\\u3000'..'\\u303F' || this in '\\u3400'..'\\u9FFF' || this in '\\uFF00'..'\\uFFEF'\n\n"
    "    private val englishIRegex")
sub(SAN, "val needsLeadingSpace = before.isNotEmpty() && !before.endsWithWhitespaceOrNewline() &&\n",
    "val needsLeadingSpace = before.isNotEmpty() && !before.endsWithWhitespaceOrNewline() &&\n"
    "                !(before.last().isCjk() && trimmed.first().isCjk()) &&\n")
sub(SAN, "val needsTrailingSpace = after.isNotEmpty() &&\n",
    "val needsTrailingSpace = after.isNotEmpty() &&\n"
    "                !(trimmed.last().isCjk() && after.first().isCjk()) &&\n")

# ---------------------------------------------------------------- 导入流程
IMP = UIX + "/ImportResourceActivity.kt"
sub(IMP, "    Dictionary,\n    Invalid;\n", "    Dictionary,\n    VoiceInput,\n    Invalid;\n")
sub(IMP, '            Invalid -> "https://keyboard.futo.tech/"\n',
    '            VoiceInput -> "https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models"\n'
    '            Invalid -> "https://keyboard.futo.tech/"\n')
sub(IMP, "        FileKind.Invalid -> R.string.file_kind_invalid_file\n",
    "        FileKind.VoiceInput -> R.string.file_kind_voice_input_model\n"
    "        FileKind.Invalid -> R.string.file_kind_invalid_file\n")
sub(IMP, "        FileKind.Invalid -> R.drawable.close\n",
    "        FileKind.VoiceInput -> R.drawable.mic_fill\n        FileKind.Invalid -> R.drawable.close\n")
sub(IMP, '        FileKind.Invalid -> ""\n',
    '        FileKind.VoiceInput -> ".tar.bz2"\n        FileKind.Invalid -> ""\n')
sub(IMP, "    return when {\n        magic == transformerMagic",
    "    return when {\n"
    '        // "BZh": a bzip2 archive, i.e. the sherpa-onnx voice model download\n'
    "        (magic shr 8) == 0x425A68.toUInt() ->\n"
    "            FileKindAndInfo(FileKind.VoiceInput, \"sherpa-onnx\", null)\n"
    "        magic == transformerMagic")
sub(IMP, "    fun deleteResourceForLanguage(context: Context, kind: FileKind, locale: Locale) {\n",
    "    fun deleteResourceForLanguage(context: Context, kind: FileKind, locale: Locale) {\n"
    "        if(kind == FileKind.VoiceInput) {\n"
    "            VoiceModel.delete(context)\n"
    "            return\n"
    "        }\n\n")
sub(IMP, "        is ItemBeingImported.LanguageResource -> {\n            ImportScreen(\n",
    "        is ItemBeingImported.LanguageResource -> if(item.v.kind == FileKind.VoiceInput) {\n"
    "            VoiceModelImportScreen(uri!!) { finish() }\n"
    "        } else {\n"
    "            ImportScreen(\n")
add_imports(IMP, PKG + ".uix.voice.VoiceModel", PKG + ".uix.voice.VoiceModelImportScreen")

# 文件选择器原来只让选 application/octet-stream，.tar.bz2 会是灰色的
PICK = "fun openModelImporter(context: Context) {\n    val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {\n        addCategory(Intent.CATEGORY_OPENABLE)\n        type = "
sub(UIX + "/settings/pages/modelmanager/Utils.kt", PICK + '"application/octet-stream"', PICK + '"*/*"')

# ---------------------------------------------------------------- 语言与模型页
LANG = UIX + "/settings/pages/Languages.kt"
sub(LANG, "    val transformerModel: String?\n)",
    "    val transformerModel: String?,\n    val voiceModel: String? = null\n)")
sub(LANG, "                ) { onConfigurableSelected(FileKind.Transformer) }\n",
    "                ) { onConfigurableSelected(FileKind.Transformer) }\n"
    "                LanguageConfigurable(\n"
    "                    kind = FileKind.VoiceInput,\n"
    "                    selection = item.options.voiceModel\n"
    "                        ?: stringResource(R.string.language_settings_resource_none)\n"
    "                ) { onConfigurableSelected(FileKind.VoiceInput) }\n")
# 语音模型行进入模型列表页，不走通用对话框（对话框的 when 仍需覆盖新枚举值）
sub(LANG, 'FileKind.Invalid -> ""\n', 'else -> ""\n', count=3)
sub(LANG, "                    if (kind == FileKind.Transformer && transformerName != null) {\n",
    "                    if (kind == FileKind.VoiceInput) {\n"
    "                        navController.navigate(\"voiceModels\")\n"
    "                    } else if (kind == FileKind.Transformer && transformerName != null) {\n")
sub(LANG, "    val multilingualBucket = useDataStore(MultilingualBucketSetting)\n",
    "    val multilingualBucket = useDataStore(MultilingualBucketSetting)\n"
    "    val voiceStamp = useDataStoreValue(VOICE_MODEL_STAMP)\n"
    "    val voiceModelName = remember(voiceStamp) {\n"
    "        VoiceModel.installedSpec(context)?.title\n"
    "    }\n")
sub(LANG, "                transformerModel = transformerName\n",
    "                transformerModel = transformerName,\n                voiceModel = voiceModelName\n")
sub(LANG, "val LanguageSettingsBottom = listOf(\n",
    "val LanguageSettingsBottom = listOf(\n"
    "    userSettingNavigationItem(\n"
    "        title = R.string.voice_models_title,\n"
    "        style = NavigationItemStyle.Misc,\n"
    "        navigateTo = \"voiceModels\",\n"
    "    ),\n")
add_imports(LANG, PKG + ".uix.voice.VoiceModel", PKG + ".uix.voice.VOICE_MODEL_STAMP")

# ---------------------------------------------------------------- 设置首页
PRED = ("            navigateTo = PredictiveTextMenu.navPath,\n"
        "            icon = R.drawable.text_prediction\n        ),\n")
sub(UIX + "/settings/pages/Home.kt", PRED, PRED +
    "\n        userSettingNavigationItem(\n"
    "            title = R.string.voice_input_settings_title,\n"
    "            style = NavigationItemStyle.HomeSecondary,\n"
    "            navigateTo = VoiceInputMenu.navPath,\n"
    "            icon = R.drawable.mic_fill\n"
    "        ),\n")


def main():
    if any((ROOT / rel).exists() for rel in NEW_FILES):
        sys.exit("看起来已经打过补丁（目标新文件已存在），未做任何改动。")
    if errors:
        sys.exit("源码与预期不符，未做任何改动：\n  " + "\n  ".join(errors))
    for rel, text in list(buffers.items()) + list(NEW_FILES.items()):
        path = ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    ignore = ROOT / ".gitignore"
    old = ignore.read_text("utf-8") if ignore.exists() else ""
    ignore.write_text(old + ("" if not old or old.endswith("\n") else "\n")
                      + "libs/sherpa-onnx-*.aar\njava/assets/silero_vad.onnx\n", "utf-8")
    print(f"完成：修改 {len(buffers)} 个文件，新增 {len(NEW_FILES)} 个文件。")


if __name__ == "__main__":
    main()
