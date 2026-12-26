package org.futo.inputmethod.latin.uix.voice

import android.content.Context
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineSenseVoiceModelConfig

/** Keeps the recognizer loaded between sessions. All native access is synchronized. */
object VoiceEngine {
    private var recognizer: OfflineRecognizer? = null
    private var loadedKey: String? = null

    @Synchronized
    fun load(context: Context, language: String): OfflineRecognizer {
        val model = VoiceModel.modelFile(context)
        val key = "$language:${model.lastModified()}:${model.length()}"
        recognizer?.let { if (key == loadedKey) return it }
        release()
        val config = OfflineRecognizerConfig(
            modelConfig = OfflineModelConfig(
                senseVoice = OfflineSenseVoiceModelConfig(
                    model = model.absolutePath,
                    language = language,
                    useInverseTextNormalization = true,
                ),
                tokens = VoiceModel.tokensFile(context).absolutePath,
                numThreads = 4,
            )
        )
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
