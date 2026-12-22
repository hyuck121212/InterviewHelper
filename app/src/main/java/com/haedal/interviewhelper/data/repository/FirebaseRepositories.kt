package com.haedal.interviewhelper.data.repository

import com.google.firebase.FirebaseNetworkException
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.auth.FirebaseAuthInvalidCredentialsException
import com.google.firebase.auth.FirebaseAuthInvalidUserException
import com.google.firebase.auth.FirebaseAuthUserCollisionException
import com.google.firebase.auth.FirebaseAuthWeakPasswordException
import com.google.firebase.auth.GoogleAuthProvider
import com.google.firebase.database.FirebaseDatabase
import com.haedal.interviewhelper.data.local.FeedbackResult
import com.haedal.interviewhelper.domain.model.UserData
import com.haedal.interviewhelper.domain.repository.AuthRepository
import com.haedal.interviewhelper.domain.repository.ContentRepository
import com.haedal.interviewhelper.domain.repository.RecordRepository
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withTimeoutOrNull

class FirebaseAuthRepository(
    private val auth: FirebaseAuth,
    private val db: FirebaseDatabase
) : AuthRepository {

    override val isLoggedIn: Boolean get() = auth.currentUser != null
    override val supportsGoogle = true

    override suspend fun login(email: String, password: String) = readable {
        auth.signInWithEmailAndPassword(email.trim(), password).await()
        Unit
    }

    override suspend fun signUp(email: String, password: String, name: String) = readable {
        val uid = auth.createUserWithEmailAndPassword(email.trim(), password).await().user!!.uid
        saveProfile(uid, email.trim(), name.trim())
    }

    override suspend fun signInWithGoogle(idToken: String, name: String, email: String) = readable {
        val result = auth.signInWithCredential(GoogleAuthProvider.getCredential(idToken, null)).await()
        // 기존 기록을 지우지 않도록 처음 가입할 때만 프로필을 쓴다
        if (result.additionalUserInfo?.isNewUser == true) saveProfile(result.user!!.uid, email, name)
    }

    private suspend fun saveProfile(uid: String, email: String, name: String) {
        db.getReference("users").child(uid).setValue(UserData(email = email, name = name)).await()
    }

    override suspend fun userName(): String {
        val user = auth.currentUser ?: return "사용자"
        val saved = runCatching {
            db.getReference("users").child(user.uid).child("name").get().await().getValue(String::class.java)
        }.getOrNull()
        return saved ?: user.displayName ?: "사용자"
    }

    override fun signOut() = auth.signOut()

    private suspend fun readable(block: suspend () -> Unit) = try {
        block()
    } catch (e: FirebaseAuthWeakPasswordException) {
        throw IllegalArgumentException("비밀번호는 6자 이상이어야 합니다.", e)
    } catch (e: FirebaseAuthUserCollisionException) {
        throw IllegalArgumentException("이미 가입된 이메일입니다.", e)
    } catch (e: FirebaseAuthInvalidUserException) {
        throw IllegalArgumentException("이메일 또는 비밀번호가 올바르지 않습니다.", e)
    } catch (e: FirebaseAuthInvalidCredentialsException) {
        throw IllegalArgumentException("이메일 또는 비밀번호가 올바르지 않습니다.", e)
    } catch (e: FirebaseNetworkException) {
        throw IllegalStateException("네트워크 연결을 확인해 주세요.", e)
    }
}

class FirebaseRecordRepository(
    private val auth: FirebaseAuth,
    private val db: FirebaseDatabase
) : RecordRepository {

    private fun results() = auth.currentUser?.uid?.let { db.getReference("users").child(it).child("results") }
        ?: throw IllegalStateException("로그인이 필요합니다.")

    override suspend fun save(result: FeedbackResult) {
        results().child(result.timestamp.toString()).setValue(result).await()
    }

    override suspend fun recent(): List<FeedbackResult> =
        results().get().await().children
            .mapNotNull { it.getValue(FeedbackResult::class.java) }
            .sortedByDescending { it.timestamp }

    override suspend fun delete(timestamp: Long) {
        results().child(timestamp.toString()).removeValue().await()
    }
}

/** DB에 등록된 콘텐츠를 읽고, 없거나 연결이 안 되면 내장 콘텐츠를 쓴다. 클라이언트에서 공용 데이터를 쓰지 않는다. */
class FirebaseContentRepository(
    private val db: FirebaseDatabase,
    private val fallback: ContentRepository = LocalContentRepository()
) : ContentRepository {

    override suspend fun dailyQuestion(): String =
        read { db.getReference("dailyQuestion").child("text").get().await().getValue(String::class.java) }
            ?: fallback.dailyQuestion()

    override suspend fun popularQuestions() = pairs("popularQuestions") ?: fallback.popularQuestions()
    override suspend fun contents() = pairs("contents") ?: fallback.contents()

    private suspend fun pairs(path: String): List<Pair<String, String>>? = read {
        db.getReference(path).get().await().children.mapNotNull {
            val title = it.child("title").getValue(String::class.java)
            val desc = it.child("description").getValue(String::class.java)
            if (title != null && desc != null) title to desc else null
        }.ifEmpty { null }
    }

    private suspend fun <T> read(block: suspend () -> T?): T? =
        withTimeoutOrNull(5_000) { runCatching { block() }.getOrNull() }
}
