package com.haedal.interviewhelper.presentation.viewmodel

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.util.Log
import android.widget.Toast
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.haedal.interviewhelper.data.remote.response.AnalysisResponse
import com.haedal.interviewhelper.domain.helpfunction.FFTUtils
import com.haedal.interviewhelper.domain.repository.AnalysisException
import com.haedal.interviewhelper.domain.repository.AudioRecorderRepository
import com.haedal.interviewhelper.domain.repository.AudioUploadRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import javax.inject.Inject
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.log10
import kotlin.math.sqrt

private const val TAG = "InterviewViewModel"

@HiltViewModel
class InterviewViewModel @Inject constructor(
    private val audioRecorder: AudioRecorderRepository,
    private val audioUploadRepository: AudioUploadRepository
) : ViewModel() {

    // ====== 녹음 상태 ======
    var isRecording by mutableStateOf(false)
        private set

    var elapsedTime by mutableStateOf(0)
        private set

    private var timerJob: Job? = null

    // ====== 주파수 분석 상태 (dB) ======
    var frequencyBins by mutableStateOf<List<Float>>(emptyList())
        private set

    // ====== 최대 녹음 시간(초) ======
    val autoStopSecond = 180

    // ====== 업로드 상태 ======
    private val _uploadState = MutableStateFlow<ResultState>(ResultState.Idle)
    val uploadState: StateFlow<ResultState> = _uploadState

    // 업로드에 실패한 녹음. 다시 말하지 않고 재시도할 수 있게 보관한다
    private var pendingFile: File? = null

    private var analyzerJob: Job? = null

    // ====== 녹음 시작/정지 ======
    fun toggleRecording(context: Context, question: String) {
        if (_uploadState.value is ResultState.Loading) return

        if (isRecording) {
            showToast(context, "녹음을 종료합니다. 분석을 시작합니다...")
            stopRecording(question)
            return
        }

        val hasPermission = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED

        if (!hasPermission) {
            showToast(context, "녹음을 위해 마이크 권한이 필요합니다.")
            return
        }
        startRecording(context, question)
    }

    private fun startRecording(context: Context, question: String) {
        discardPending()
        val timestamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
        try {
            audioRecorder.start("answer_$timestamp")
        } catch (e: Exception) {
            Log.e(TAG, "startRecording", e)
            runCatching { audioRecorder.stop() }
            showToast(context, "녹음을 시작할 수 없습니다. 다른 앱이 마이크를 사용 중인지 확인해 주세요.")
            return
        }
        showToast(context, "녹음을 시작합니다. 최대 ${autoStopSecond / 60}분까지 녹음할 수 있습니다.")
        _uploadState.value = ResultState.Idle
        isRecording = true
        elapsedTime = 0
        startFrequencyAnalysis()

        val appContext = context.applicationContext
        timerJob = viewModelScope.launch {
            while (isRecording) {
                delay(1000)
                elapsedTime += 1

                if (elapsedTime >= autoStopSecond) {
                    showToast(appContext, "${autoStopSecond / 60}분이 지나 녹음을 종료합니다. 분석을 시작합니다...")
                    stopRecording(question)  // 자동 종료
                    break
                }
            }
        }
    }

    private fun stopRecording(question: String) {
        isRecording = false
        timerJob?.cancel()
        stopFrequencyAnalysis()
        val file = audioRecorder.stop()
        if (file == null) {
            _uploadState.value = ResultState.Error("녹음이 너무 짧습니다. 다시 녹음해 주세요.", canRetry = false)
            return
        }
        uploadAudioFile(file, question)
    }

    /** 화면을 벗어나면 분석하지 않고 녹음을 버린다. */
    fun cancelRecording() {
        if (!isRecording) return
        isRecording = false
        timerJob?.cancel()
        stopFrequencyAnalysis()
        audioRecorder.stop()?.delete()
    }

    fun uploadAudioFile(file: File, question: String) {
        if (_uploadState.value is ResultState.Loading) return
        pendingFile = file
        _uploadState.value = ResultState.Loading
        viewModelScope.launch {
            try {
                val response = audioUploadRepository.analyze(file, question)
                discardPending()  // 분석이 끝난 녹음은 기기에 남기지 않는다
                _uploadState.value = ResultState.Success(response)
            } catch (e: CancellationException) {
                throw e
            } catch (e: AnalysisException) {
                _uploadState.value = ResultState.Error(e.message.orEmpty(), canRetry = true)
            } catch (e: Exception) {
                Log.e(TAG, "uploadAudioFile", e)
                _uploadState.value = ResultState.Error("분석 결과를 처리하지 못했습니다.", canRetry = true)
            }
        }
    }

    fun retryUpload(question: String) {
        pendingFile?.takeIf { it.exists() }?.let { uploadAudioFile(it, question) }
    }

    fun dismissError() {
        discardPending()
        _uploadState.value = ResultState.Idle
    }

    private fun discardPending() {
        pendingFile?.delete()
        pendingFile = null
    }

    // ====== 주파수 분석 ======
    @SuppressLint("MissingPermission")  // startRecording 에서 권한을 확인한다
    private fun startFrequencyAnalysis() {
        if (analyzerJob?.isActive == true) return
        analyzerJob = viewModelScope.launch(Dispatchers.Default) {
            val sampleRate = 44100
            val fftSize = 1024
            val minBufferSize = AudioRecord.getMinBufferSize(
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            )
            val record = AudioRecord(
                MediaRecorder.AudioSource.MIC,
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBufferSize, fftSize * 2)
            )
            // 파형 표시는 보조 기능이므로 실패해도 녹음은 계속한다
            if (record.state != AudioRecord.STATE_INITIALIZED) {
                record.release()
                return@launch
            }
            try {
                record.startRecording()
                val buffer = ShortArray(fftSize)
                val window = hannWindow(fftSize)
                while (isActive) {
                    val read = record.read(buffer, 0, fftSize)
                    if (read < 0) break
                    frequencyBins = magnitudesDb(buffer, read, window)
                    delay(33) // 30fps
                }
            } catch (e: IllegalStateException) {
                Log.w(TAG, "frequency analysis stopped: ${e.message}")
            } finally {
                runCatching { record.stop() }
                record.release()
            }
        }
    }

    private fun stopFrequencyAnalysis() {
        analyzerJob?.cancel()
        analyzerJob = null
    }

    override fun onCleared() {
        cancelRecording()
        stopFrequencyAnalysis()
        discardPending()
    }

    private fun showToast(context: Context, text: String){
        Toast.makeText(context, text, Toast.LENGTH_SHORT).show()
    }
}

internal fun hannWindow(size: Int): FloatArray =
    FloatArray(size) { i -> (0.5 - 0.5 * cos(2 * PI * i / size)).toFloat() }

internal fun magnitudesDb(buffer: ShortArray, read: Int, window: FloatArray, bars: Int = 32): List<Float> {
    val real = FloatArray(window.size) { i -> if (i < read) buffer[i] / 32768f * window[i] else 0f }
    val imag = FloatArray(window.size)
    FFTUtils.fft(real, imag)
    return List(bars) { i -> 20 * log10(sqrt(real[i] * real[i] + imag[i] * imag[i]) + 1e-6f) }
}

sealed class ResultState {
    object Idle : ResultState()
    object Loading : ResultState()
    data class Success(val response: AnalysisResponse) : ResultState()
    data class Error(val message: String, val canRetry: Boolean) : ResultState()
}
