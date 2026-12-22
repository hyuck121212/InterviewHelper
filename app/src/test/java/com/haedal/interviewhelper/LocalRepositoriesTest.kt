package com.haedal.interviewhelper

import com.haedal.interviewhelper.data.local.DefaultContents
import com.haedal.interviewhelper.data.local.FeedbackResult
import com.haedal.interviewhelper.data.remote.response.Emotion
import com.haedal.interviewhelper.data.remote.response.ResultItem
import com.haedal.interviewhelper.data.repository.LocalAuthRepository
import com.haedal.interviewhelper.data.repository.LocalRecordRepository
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class LocalRepositoriesTest {

    @get:Rule
    val tmp = TemporaryFolder()

    @Test
    fun signUpLoginLogout() = runBlocking {
        val file = File(tmp.root, "users.json")
        val auth = LocalAuthRepository(file)
        assertFalse(auth.isLoggedIn)

        auth.signUp("User@Example.com", "test-pass", "홍길동")
        assertTrue(auth.isLoggedIn)
        assertEquals("홍길동", LocalAuthRepository(file).userName())  // 앱을 다시 켜도 유지
        assertFalse("비밀번호 원문을 저장하면 안 된다", file.readText().contains("test-pass"))

        auth.signOut()
        assertThrows(IllegalArgumentException::class.java) { runBlocking { auth.login("user@example.com", "wrong-pass") } }
        assertThrows(IllegalArgumentException::class.java) { runBlocking { auth.signUp("user@example.com", "another", "x") } }
        assertFalse(auth.isLoggedIn)
        auth.login("user@example.com", "test-pass")
        assertTrue(auth.isLoggedIn)
    }

    @Test
    fun recordsAreSortedDeletedAndSeparatedByUser() = runBlocking {
        var user: String? = "a@test.dev"
        val records = LocalRecordRepository(tmp.root) { user }
        val item = ResultItem("안녕하세요.", listOf(Emotion("차분함", 0.7f)))
        records.save(FeedbackResult("같은 질문", listOf(item), feedback = "1", timestamp = 1))
        records.save(FeedbackResult("같은 질문", listOf(item), feedback = "2", timestamp = 2))

        assertEquals(listOf("2", "1"), records.recent().map { it.feedback })
        assertEquals(item, records.recent().first().resultList.single())

        // 질문이 같아도 고른 기록만 지운다 (기존에는 질문 문자열로 찾아 첫 기록을 지웠다)
        records.delete(2)
        assertEquals(listOf(1L), records.recent().map { it.timestamp })

        user = "b@test.dev"
        assertTrue(records.recent().isEmpty())
        user = null
        assertThrows(IllegalStateException::class.java) { runBlocking { records.save(FeedbackResult()) } }
        Unit
    }

    @Test
    fun everyContentHasDetail() {
        DefaultContents.contents.forEach { (title, _) -> assertNotNull(title, DefaultContents.detailOf(title)) }
    }
}
