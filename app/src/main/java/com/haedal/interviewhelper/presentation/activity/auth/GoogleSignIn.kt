package com.haedal.interviewhelper.presentation.activity.auth

import android.annotation.SuppressLint
import android.content.Context
import androidx.credentials.CredentialManager
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.NoCredentialException
import com.google.android.libraries.identity.googleid.GetGoogleIdOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import com.haedal.interviewhelper.presentation.viewmodel.UserViewModel

/** 로그인과 회원가입 화면이 함께 쓰는 Google 계정 인증. */
suspend fun signInWithGoogle(context: Context, viewModel: UserViewModel, authorizedOnly: Boolean) {
    val clientId = webClientId(context)
    if (clientId == null) {
        viewModel.onGoogleError("Google 로그인 설정이 없습니다.")
        return
    }
    val option = GetGoogleIdOption.Builder()
        .setServerClientId(clientId)
        .setFilterByAuthorizedAccounts(authorizedOnly)
        .build()
    val request = GetCredentialRequest.Builder().addCredentialOption(option).build()
    try {
        val credential = CredentialManager.create(context).getCredential(context, request).credential
        // Credential Manager 는 GoogleIdTokenCredential 이 아니라 CustomCredential 을 돌려준다
        if (credential is CustomCredential &&
            credential.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL
        ) {
            val google = GoogleIdTokenCredential.createFrom(credential.data)
            viewModel.signInWithGoogle(google.idToken, google.displayName ?: "사용자", google.id)
        } else {
            viewModel.onGoogleError("지원하지 않는 로그인 방식입니다.")
        }
    } catch (_: GetCredentialCancellationException) {
        // 사용자가 직접 닫은 경우
    } catch (_: NoCredentialException) {
        if (authorizedOnly) signInWithGoogle(context, viewModel, authorizedOnly = false)
        else viewModel.onGoogleError("기기에 등록된 Google 계정이 없습니다.")
    } catch (_: GetCredentialException) {
        viewModel.onGoogleError("Google 로그인에 실패했습니다. 잠시 후 다시 시도해 주세요.")
    }
}

/** google-services.json 에서 생성되는 리소스. Firebase 없이 빌드하면 존재하지 않는다. */
@SuppressLint("DiscouragedApi")
private fun webClientId(context: Context): String? =
    context.resources.getIdentifier("default_web_client_id", "string", context.packageName)
        .takeIf { it != 0 }?.let(context::getString)
