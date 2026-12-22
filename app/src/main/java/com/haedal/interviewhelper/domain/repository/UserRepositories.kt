package com.haedal.interviewhelper.domain.repository

import com.haedal.interviewhelper.data.local.FeedbackResult

/** 로그인과 사용자 정보. 실패하면 사용자에게 보여 줄 메시지를 담은 예외를 던진다. */
interface AuthRepository {
    val isLoggedIn: Boolean
    val supportsGoogle: Boolean
    suspend fun login(email: String, password: String)
    suspend fun signUp(email: String, password: String, name: String)
    suspend fun signInWithGoogle(idToken: String, name: String, email: String)
    suspend fun userName(): String
    fun signOut()
}

/** 면접 연습 기록. timestamp 를 기록의 id 로 사용한다. */
interface RecordRepository {
    suspend fun save(result: FeedbackResult)
    suspend fun recent(): List<FeedbackResult>   // 최신순
    suspend fun delete(timestamp: Long)
}

/** 홈 화면에 보여 줄 질문과 콘텐츠. */
interface ContentRepository {
    suspend fun dailyQuestion(): String
    suspend fun popularQuestions(): List<Pair<String, String>>
    suspend fun contents(): List<Pair<String, String>>
}
