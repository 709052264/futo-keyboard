package org.futo.inputmethod.latin.uix.voice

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
