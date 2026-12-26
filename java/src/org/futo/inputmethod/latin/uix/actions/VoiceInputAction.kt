package org.futo.inputmethod.latin.uix.actions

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
