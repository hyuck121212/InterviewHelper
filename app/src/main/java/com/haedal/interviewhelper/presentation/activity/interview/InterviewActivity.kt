package com.haedal.interviewhelper.presentation.activity.interview

import android.Manifest
import android.app.ActivityOptions
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.core.app.ActivityCompat
import androidx.lifecycle.lifecycleScope
import com.haedal.interviewhelper.presentation.activity.result.ResultActivity
import com.haedal.interviewhelper.presentation.theme.InterviewHelperTheme
import com.haedal.interviewhelper.presentation.viewmodel.InterviewViewModel
import com.haedal.interviewhelper.presentation.viewmodel.ResultState
import com.haedal.interviewhelper.data.local.FeedbackResult
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch
import com.haedal.interviewhelper.domain.helpfunction.moveActivity
import com.haedal.interviewhelper.presentation.activity.home.HomeActivity


/*
액티비티: UI 설정 및 뷰모델, 상태 관찰
스크린콘테이너: 뷰모델의 상태를 수집해서 인터뷰스크린에 넘김
인터뷰스크린: 딱 받아서 UI 만 표현
 */

@Suppress("UNCHECKED_CAST")
@AndroidEntryPoint
class InterviewActivity : ComponentActivity() {

    private val context: Context = this@InterviewActivity
    private val viewModel: InterviewViewModel by viewModels()
    private val RECORD_AUDIO_REQUEST_CODE = 1001
    var question: String = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        question = intent.getStringExtra("question") ?: ""
        if (question == "") {
            showToast("질문이 전달되지 않았습니다. 홈 화면으로 돌아갑니다.")
            finish()
            return
        }

        // 권한 체크 및 요청
        if (ActivityCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(
                this,
                arrayOf(Manifest.permission.RECORD_AUDIO),
                RECORD_AUDIO_REQUEST_CODE
            )
        }

        setContent {
            InterviewHelperTheme {
                val uploadState by viewModel.uploadState.collectAsState()
                BackHandler {
                    if (uploadState is ResultState.Loading) {
                        Toast.makeText(this, "분석 중입니다. 잠시만 기다려주세요.", Toast.LENGTH_SHORT).show()
                    } else {
                        // 녹음 중이면 버리고 홈 화면으로 이동
                        viewModel.cancelRecording()
                        moveActivity<HomeActivity>(context = context, finishFlag = true)
                    }
                }

                InterviewScreenContainer(
                    context = this@InterviewActivity,
                    question = question,
                    viewModel = viewModel,
                    uploadState = uploadState
                )
            }
        }

        observeUploadState()
    }

    private fun showToast(msg: String) {
        Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
    }

    //업로드 상태를 관찰하고, 성공하면 결과 화면으로 이동
    private fun observeUploadState() {
        lifecycleScope.launch {
            viewModel.uploadState.collectLatest { state ->
                when (state) {
                    is ResultState.Success -> {
                        showToast("수신 완료. 결과 화면으로 이동합니다.")

                        //1초 기다리기
                        delay(1000)

                        val result = FeedbackResult(
                            question = question,
                            resultList = state.response.results,
                            serverMessage = state.response.message,
                            feedback = state.response.feedback,
                            feedbackSource = state.response.feedbackSource
                        )
                        val intent = ResultActivity.intent(this@InterviewActivity, result, save = true)
                        val options = ActivityOptions.makeCustomAnimation(
                            this@InterviewActivity,
                            android.R.anim.fade_in,
                            android.R.anim.fade_out
                        )
                        startActivity(intent, options.toBundle())
                        finish()
                    }
                    is ResultState.Error -> {}  // 화면에서 안내한다
                    is ResultState.Loading -> showToast("업로드 중입니다...")
                    ResultState.Idle -> {}
                }
            }
        }
    }

}



@Composable
fun InterviewScreenContainer(
    context: Context,
    question: String,
    viewModel: InterviewViewModel,
    uploadState: ResultState
) {
    val isRecording by remember { derivedStateOf { viewModel.isRecording } }
    val elapsed by remember { derivedStateOf { viewModel.elapsedTime } }
    val frequencies by remember { derivedStateOf { viewModel.frequencyBins } }

    InterviewScreen(
        question = question,
        isRecording = isRecording,
        elapsed = elapsed,
        frequencies = frequencies,
        uploadState = uploadState,         // ✅ 전달
        onToggleRecording = { viewModel.toggleRecording(context = context, question = question) }
    )

    if (uploadState is ResultState.Error) {
        AlertDialog(
            onDismissRequest = { viewModel.dismissError() },
            title = { Text("분석하지 못했습니다") },
            text = { Text(uploadState.message) },
            confirmButton = {
                if (uploadState.canRetry) {
                    TextButton(onClick = { viewModel.retryUpload(question) }) { Text("다시 시도") }
                }
            },
            dismissButton = {
                TextButton(onClick = { viewModel.dismissError() }) { Text("다시 녹음") }
            }
        )
    }
}
