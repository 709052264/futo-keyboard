package icu.astronot233.rime

import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import java.util.concurrent.Executors

enum class DeployStage { Unknown, Startup, Success }
enum class SyncStage { Unknown, Startup, Success }
data class RimeSchema(val id: String, val name: String)
data class RimeCandidate(val text: String, val comment: String)

sealed class RimeMessage {
    data class Deploy(val value: DeployStage) : RimeMessage()
    data class Sync(val value: SyncStage) : RimeMessage()
    data class Commit(val value: String) : RimeMessage()
    data class Passby(val value: Pair<Int, Int>) : RimeMessage()
    data class Unknown(val value: String) : RimeMessage()
}

object X11Keys {
    const val XK_BackSpace = 0xff08
    const val XK_Tab = 0xff09
    const val XK_Linefeed = 0xff0a
    const val XK_Return = 0xff0d
}

class Rime(private val shared: String, private val user: String, private val app: String) {
    private val messages = MutableSharedFlow<RimeMessage>(extraBufferCapacity = 64)
    private val preedit = MutableStateFlow("")
    private val candidates = MutableStateFlow<List<RimeCandidate>>(emptyList())
    val messageFlow = messages.asSharedFlow()
    val preeditFlow = preedit.asStateFlow()
    val candidatesFlow = candidates.asStateFlow()

    // librime 调用全部串行在同一个线程上；部署大词库时不阻塞界面
    fun startup(fullCheck: Boolean): Boolean {
        CoroutineScope(dispatcher).launch { start(fullCheck) }
        return true
    }

    fun shutdown() = runBlocking(dispatcher) {
        nativeStop()
        preedit.value = ""
        candidates.value = emptyList()
    }

    suspend fun deploy() = io {
        nativeStop()
        start(false)
    }

    suspend fun getSchemata(): List<RimeSchema> = io {
        nativeSchemata().map { it.decodeToString() }.chunked(2).map { RimeSchema(it[0], it[1]) }
    }

    suspend fun selectSchema(id: String) = io { nativeSelectSchema(id) }
    suspend fun setOption(name: String, value: Boolean) = io { nativeSetOption(name, value) }

    suspend fun processX11Code(code: Int, mask: Int = 0) = io {
        val handled = nativeKey(code, mask)
        refresh()
        if (!handled) messages.emit(RimeMessage.Passby(code to mask))
    }

    suspend fun commitComposition() = io { nativeCommit(); refresh() }
    suspend fun clearComposition() = io { nativeClear(); refresh() }
    suspend fun simulateKeySequence(keys: String) = io {
        if (keys.isNotEmpty()) nativeSimulate(keys)
        refresh()
    }
    suspend fun selectCandidate(index: Int) = io { nativeSelect(index).also { refresh() } }
    suspend fun getPreedit() = io { preedit.value }

    private suspend fun <T> io(block: suspend () -> T): T = withContext(dispatcher) { block() }

    private suspend fun start(fullCheck: Boolean) {
        messages.emit(RimeMessage.Deploy(DeployStage.Startup))
        nativeStart(shared, user, app, fullCheck)
        messages.emit(RimeMessage.Deploy(DeployStage.Success))
    }

    private suspend fun refresh() {
        val state = nativeState().map { it.decodeToString() }
        if (state[0].isNotEmpty()) messages.emit(RimeMessage.Commit(state[0]))
        preedit.value = state[1]
        candidates.value = state.drop(2).chunked(2).map { RimeCandidate(it[0], it[1]) }
    }

    private external fun nativeStart(shared: String, user: String, app: String, full: Boolean)
    private external fun nativeStop()
    private external fun nativeKey(code: Int, mask: Int): Boolean
    private external fun nativeCommit()
    private external fun nativeClear()
    private external fun nativeSimulate(keys: String)
    private external fun nativeSelect(index: Int): Boolean
    private external fun nativeSelectSchema(id: String): Boolean
    private external fun nativeSetOption(name: String, value: Boolean)
    private external fun nativeSchemata(): Array<ByteArray>
    private external fun nativeState(): Array<ByteArray>

    companion object {
        private val dispatcher = Executors.newSingleThreadExecutor().asCoroutineDispatcher()

        init { System.loadLibrary("rime_jni") }
    }
}
