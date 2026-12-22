package com.haedal.interviewhelper.presentation.activity.result

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.lifecycle.lifecycleScope
import com.google.gson.Gson
import com.haedal.interviewhelper.data.local.FeedbackResult
import com.haedal.interviewhelper.presentation.theme.InterviewHelperTheme
import com.haedal.interviewhelper.presentation.viewmodel.UserViewModel
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.launch

@AndroidEntryPoint
class ResultActivity : ComponentActivity() {
    private val userViewModel: UserViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        val result = runCatching {
            Gson().fromJson(intent.getStringExtra(EXTRA_RESULT), FeedbackResult::class.java)
        }.getOrNull()
        if (result == null) {
            finish()
            return
        }

        // 화면 회전 등으로 다시 만들어질 때 중복 저장하지 않는다
        if (intent.getBooleanExtra(EXTRA_SAVE, false) && savedInstanceState == null) {
            lifecycleScope.launch {
                val isSuccess = userViewModel.saveResult(result)
                Toast.makeText(
                    this@ResultActivity,
                    if (isSuccess) "결과 저장 완료!" else "결과 저장 실패",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }

        setContent {
            InterviewHelperTheme {
                ResultScreen(
                    question = result.question,
                    resultList = result.resultList,
                    serverMessage = result.serverMessage,
                    feedback = result.feedback,
                    feedbackSource = result.feedbackSource
                )
            }
        }
    }

    companion object {
        private const val EXTRA_RESULT = "result_json"
        private const val EXTRA_SAVE = "save"

        fun intent(context: Context, result: FeedbackResult, save: Boolean): Intent =
            Intent(context, ResultActivity::class.java)
                .putExtra(EXTRA_RESULT, Gson().toJson(result))
                .putExtra(EXTRA_SAVE, save)
    }
}
