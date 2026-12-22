package com.haedal.interviewhelper.data.remote

import com.haedal.interviewhelper.data.remote.response.AnalysisResponse
import okhttp3.MultipartBody
import okhttp3.RequestBody
import retrofit2.Response
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part


interface ApiService {

    @Multipart
    @POST("analyze")
    suspend fun uploadAudio(
        @Part file: MultipartBody.Part,
        @Part("question") question: RequestBody
    ): Response<AnalysisResponse>

}
