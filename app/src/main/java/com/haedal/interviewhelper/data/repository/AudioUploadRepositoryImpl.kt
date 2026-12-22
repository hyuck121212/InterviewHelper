package com.haedal.interviewhelper.data.repository

import com.google.gson.JsonParser
import com.haedal.interviewhelper.data.remote.ApiService
import com.haedal.interviewhelper.data.remote.response.AnalysisResponse
import com.haedal.interviewhelper.domain.repository.AnalysisException
import com.haedal.interviewhelper.domain.repository.AudioUploadRepository
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.File
import java.io.IOException
import java.net.SocketTimeoutException

class AudioUploadRepositoryImpl(
    private val api: ApiService
) : AudioUploadRepository {

    override suspend fun analyze(file: File, question: String): AnalysisResponse {
        // 한글 파일명은 multipart 헤더에서 깨질 수 있어 고정 이름을 쓴다
        val body = MultipartBody.Part.createFormData(
            "file", "answer.${file.extension}", file.asRequestBody("audio/*".toMediaTypeOrNull())
        )
        val response = try {
            api.uploadAudio(body, question.toRequestBody("text/plain; charset=utf-8".toMediaTypeOrNull()))
        } catch (e: SocketTimeoutException) {
            throw AnalysisException("서버 응답이 너무 오래 걸립니다. 잠시 후 다시 시도해 주세요.", e)
        } catch (e: IOException) {
            throw AnalysisException("분석 서버에 연결할 수 없습니다. 네트워크와 서버 상태를 확인해 주세요.", e)
        }
        if (!response.isSuccessful) {
            throw AnalysisException(serverDetail(response.errorBody()?.string()) ?: "서버 오류 (${response.code()})")
        }
        return response.body() ?: throw AnalysisException("서버 응답이 비어 있습니다.")
    }

    /** FastAPI 오류 응답 {"detail": "..."} 에서 메시지를 꺼낸다. */
    private fun serverDetail(json: String?): String? = runCatching {
        JsonParser.parseString(json).asJsonObject["detail"].asString
    }.getOrNull()
}
