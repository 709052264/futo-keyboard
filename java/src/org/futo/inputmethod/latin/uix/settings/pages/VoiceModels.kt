package org.futo.inputmethod.latin.uix.settings.pages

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
