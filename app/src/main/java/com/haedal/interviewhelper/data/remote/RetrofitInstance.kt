package com.haedal.interviewhelper.data.remote

import com.haedal.interviewhelper.BuildConfig
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.concurrent.TimeUnit

object RetrofitInstance {

    private val okHttpClient = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS) // 서버 연결까지 대기 시간
        .readTimeout(180, TimeUnit.SECONDS)    // 서버 응답까지 대기 시간 (← 이게 중요!)
        .writeTimeout(60, TimeUnit.SECONDS)   // 데이터 전송 시간
        .build()

    // 서버 주소는 local.properties 의 interviewhelper.serverUrl 로 설정한다
    val api: ApiService by lazy { create(BuildConfig.SERVER_URL) }

    fun create(baseUrl: String): ApiService =
        Retrofit.Builder()
            .baseUrl(baseUrl)
            .client(okHttpClient)
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(ApiService::class.java)
}
