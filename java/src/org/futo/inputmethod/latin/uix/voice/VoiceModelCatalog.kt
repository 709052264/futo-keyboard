package org.futo.inputmethod.latin.uix.voice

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
