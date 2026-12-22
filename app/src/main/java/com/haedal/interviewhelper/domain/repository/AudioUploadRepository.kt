package com.haedal.interviewhelper.domain.repository

import com.haedal.interviewhelper.data.remote.response.AnalysisResponse
import java.io.File

interface AudioUploadRepository {
    /** 실패하면 사용자에게 보여 줄 메시지를 담은 [AnalysisException]을 던진다. */
    suspend fun analyze(file: File, question: String): AnalysisResponse
}

class AnalysisException(message: String, cause: Throwable? = null) : Exception(message, cause)
