package org.futo.inputmethod.latin.uix.voice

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
