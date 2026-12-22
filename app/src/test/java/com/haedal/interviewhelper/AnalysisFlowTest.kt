package com.haedal.interviewhelper

import com.haedal.interviewhelper.data.remote.RetrofitInstance
import com.haedal.interviewhelper.data.repository.AudioUploadRepositoryImpl
import com.haedal.interviewhelper.domain.repository.AnalysisException
import com.haedal.interviewhelper.domain.repository.AudioRecorderRepository
import com.haedal.interviewhelper.presentation.viewmodel.InterviewViewModel
import com.haedal.interviewhelper.presentation.viewmodel.ResultState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/** 서버 계약(server/interview_server/schemas.py)과 업로드 상태 전이를 확인한다. */
@OptIn(ExperimentalCoroutinesApi::class)
class AnalysisFlowTest {

    @get:Rule
    val tmp = TemporaryFolder()
    private val server = MockWebServer()
    private lateinit var repository: AudioUploadRepositoryImpl
    private lateinit var audio: File

    private val ok = """{"message":"분석이 완료되었습니다!","results":[{"sentence":"안녕하세요.",
        "emotions":[{"label":"차분함","score":0.71},{"label":"중립","score":0.2}],"start":0.0,"end":1.2}],
        "feedback":"총평:\n- 좋습니다.","feedback_source":"rule"}"""

    @Before
    fun setUp() {
        Dispatchers.setMain(Dispatchers.Unconfined)
        server.start()
        repository = AudioUploadRepositoryImpl(RetrofitInstance.create(server.url("/").toString()))
        audio = tmp.newFile("answer.m4a").apply { writeBytes(ByteArray(64)) }
    }

    @After
    fun tearDown() {
        server.shutdown()
        Dispatchers.resetMain()
    }

    private fun viewModel() = InterviewViewModel(
        object : AudioRecorderRepository {
            override fun start(fileName: String) = audio
            override fun stop() = audio
        },
        repository
    )

    private suspend fun InterviewViewModel.finished() =
        withTimeout(10_000) { uploadState.first { it is ResultState.Success || it is ResultState.Error } }

    @Test
    fun sendsQuestionAndParsesResponse() = runBlocking {
        server.enqueue(MockResponse().setBody(ok))
        val res = repository.analyze(audio, "지원 동기를 말해주세요.")
        val request = server.takeRequest()
        val body = request.body.readUtf8()
        assertEquals("/analyze", request.path)
        assertTrue(body.contains("name=\"file\"; filename=\"answer.m4a\""))
        assertTrue(body.contains("name=\"question\"") && body.contains("지원 동기를 말해주세요."))
        assertEquals("rule", res.feedbackSource)
        assertEquals(0.71f, res.results.single().emotions.first().score, 1e-6f)
    }

    @Test
    fun showsServerDetailAndConnectionError() {
        server.enqueue(MockResponse().setResponseCode(422).setBody("""{"detail":"녹음에서 음성을 찾지 못했습니다."}"""))
        val e = assertThrows(AnalysisException::class.java) { runBlocking { repository.analyze(audio, "") } }
        assertEquals("녹음에서 음성을 찾지 못했습니다.", e.message)

        server.shutdown()
        val offline = assertThrows(AnalysisException::class.java) { runBlocking { repository.analyze(audio, "") } }
        assertTrue(offline.message!!.contains("연결할 수 없습니다"))
    }

    @Test
    fun failedUploadCanBeRetriedAndRecordingIsDeletedAfterSuccess() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(500))
        server.enqueue(MockResponse().setBody(ok))
        val vm = viewModel()
        vm.uploadAudioFile(audio, "q")
        assertTrue((vm.finished() as ResultState.Error).canRetry)
        assertTrue("재시도할 수 있게 녹음을 남겨 둔다", audio.exists())

        vm.retryUpload("q")
        withTimeout(10_000) { vm.uploadState.first { it is ResultState.Success } }
        assertFalse(audio.exists())
    }
}
