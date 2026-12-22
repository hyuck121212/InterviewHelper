package com.haedal.interviewhelper.presentation.viewmodel

import android.util.Log
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.haedal.interviewhelper.data.local.FeedbackResult
import com.haedal.interviewhelper.domain.repository.AuthRepository
import com.haedal.interviewhelper.domain.repository.ContentRepository
import com.haedal.interviewhelper.domain.repository.RecordRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import javax.inject.Inject

private const val TAG = "UserViewModel"

@HiltViewModel
class UserViewModel @Inject constructor(
    private val auth: AuthRepository,
    private val records: RecordRepository,
    private val contents: ContentRepository
) : ViewModel() {

    var loginResult by mutableStateOf<Result<Unit>?>(null)
        private set
    var signUpResult by mutableStateOf<Result<Unit>?>(null)
        private set
    var isBusy by mutableStateOf(false)
        private set

    val supportsGoogle: Boolean get() = auth.supportsGoogle
    val isLoggedIn: Boolean get() = auth.isLoggedIn

    fun login(email: String, password: String) {
        val error = validate(email, password)
        if (error != null) {
            loginResult = Result.failure(IllegalArgumentException(error))
            return
        }
        submit({ loginResult = it }) { auth.login(email, password) }
    }

    fun signUp(email: String, password: String, confirm: String, name: String) {
        val error = when {
            name.isBlank() -> "이름을 입력해 주세요."
            else -> validate(email, password)
                ?: "비밀번호가 일치하지 않습니다.".takeIf { password != confirm }
        }
        if (error != null) {
            signUpResult = Result.failure(IllegalArgumentException(error))
            return
        }
        submit({ signUpResult = it }) { auth.signUp(email, password, name) }
    }

    fun signInWithGoogle(idToken: String, name: String, email: String) =
        submit({ loginResult = it; signUpResult = it }) { auth.signInWithGoogle(idToken, name, email) }

    fun onGoogleError(message: String) {
        val failure = Result.failure<Unit>(IllegalStateException(message))
        loginResult = failure
        signUpResult = failure
    }

    private fun submit(publish: (Result<Unit>) -> Unit, action: suspend () -> Unit) {
        if (isBusy) return
        isBusy = true
        viewModelScope.launch {
            try {
                action()
                publish(Result.success(Unit))
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                publish(Result.failure(e))
            } finally {
                isBusy = false
            }
        }
    }

    private fun validate(email: String, password: String): String? = when {
        !EMAIL.matches(email.trim()) -> "올바른 이메일을 입력해 주세요."
        password.length < 6 -> "비밀번호는 6자 이상이어야 합니다."
        else -> null
    }

    fun clearResults() {
        loginResult = null
        signUpResult = null
    }

    fun signOut() = auth.signOut()

    suspend fun loadUserName(): String = auth.userName()
    suspend fun loadDailyQuestion(): String = contents.dailyQuestion()
    suspend fun loadPopularQuestions(): List<Pair<String, String>> = contents.popularQuestions()
    suspend fun loadContents(): List<Pair<String, String>> = contents.contents()

    // ====== 연습 기록 ======
    private val _recentResults = mutableStateOf<List<FeedbackResult>>(emptyList())
    val recentResults: State<List<FeedbackResult>> = _recentResults

    // 결과 저장 시 또는 초기 로드 시 호출
    suspend fun loadRecentResults() {
        attempt("loadRecentResults") { _recentResults.value = records.recent() }
    }

    suspend fun saveResult(result: FeedbackResult): Boolean = attempt("saveResult") { records.save(result) }

    suspend fun deleteResult(timestamp: Long): Boolean {
        val ok = attempt("deleteResult") { records.delete(timestamp) }
        if (ok) loadRecentResults()
        return ok
    }

    private suspend fun attempt(name: String, block: suspend () -> Unit): Boolean = try {
        block()
        true
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.e(TAG, "$name: ${e.message}")
        false
    }

    private companion object {
        val EMAIL = Regex("[^@\\s]+@[^@\\s]+\\.[^@\\s]+")
    }
}
